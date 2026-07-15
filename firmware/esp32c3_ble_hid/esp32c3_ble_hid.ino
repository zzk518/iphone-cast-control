/*
 * iPhone Control C3 - 自包含 BLE HID 桥接固件
 *
 * Windows --USB 串口--> ESP32-C3 --BLE HID--> iPhone
 *
 * 开发板: AirM2M CORE ESP32C3 经典版 (CH343)
 * 唯一外部依赖: NimBLE-Arduino 2.x
 * 串口: 115200 baud
 *
 * 二进制帧:
 *   0xAB + 类型 + 载荷 + XOR校验
 *   0x01: int8 dx, int8 dy
 *   0x02: uint8 buttons, uint8 pressed
 *   0x03: int8 wheel
 *   0x04: uint8 modifiers, uint8 ArduinoKey, uint8 pressed
 *   0x05: 无载荷; 回复 "OK 0/1\n"
 */

#include <Arduino.h>
#include <NimBLEDevice.h>
#include <NimBLEHIDDevice.h>

static constexpr char DEVICE_NAME[] = "iPhone Control C3";
static constexpr uint8_t FRAME_HEAD = 0xAB;
static constexpr uint8_t LED_RUN = 12;
static constexpr uint8_t LED_LINK = 13;
static constexpr uint8_t KEYBOARD_REPORT_ID = 1;
static constexpr uint8_t MOUSE_REPORT_ID = 2;

static NimBLEHIDDevice *hid = nullptr;
static NimBLECharacteristic *inputKeyboard = nullptr;
static NimBLECharacteristic *inputMouse = nullptr;
static volatile bool connected = false;
static uint8_t mouseButtons = 0;

// 标准 Boot-style 键盘 + 三键相对鼠标/滚轮。
static const uint8_t REPORT_MAP[] = {
  // Keyboard, Report ID 1
  0x05, 0x01,        // Usage Page (Generic Desktop)
  0x09, 0x06,        // Usage (Keyboard)
  0xA1, 0x01,        // Collection (Application)
  0x85, KEYBOARD_REPORT_ID,
  0x05, 0x07,        // Usage Page (Keyboard)
  0x19, 0xE0,
  0x29, 0xE7,
  0x15, 0x00,
  0x25, 0x01,
  0x75, 0x01,
  0x95, 0x08,
  0x81, 0x02,        // Modifier bits
  0x95, 0x01,
  0x75, 0x08,
  0x81, 0x01,        // Reserved
  0x95, 0x06,
  0x75, 0x08,
  0x15, 0x00,
  0x25, 0x65,
  0x05, 0x07,
  0x19, 0x00,
  0x29, 0x65,
  0x81, 0x00,        // Six key usages
  0x95, 0x05,
  0x75, 0x01,
  0x05, 0x08,        // LED output usages
  0x19, 0x01,
  0x29, 0x05,
  0x91, 0x02,
  0x95, 0x01,
  0x75, 0x03,
  0x91, 0x01,
  0xC0,

  // Mouse, Report ID 2
  0x05, 0x01,
  0x09, 0x02,
  0xA1, 0x01,
  0x85, MOUSE_REPORT_ID,
  0x09, 0x01,
  0xA1, 0x00,
  0x05, 0x09,
  0x19, 0x01,
  0x29, 0x03,
  0x15, 0x00,
  0x25, 0x01,
  0x95, 0x03,
  0x75, 0x01,
  0x81, 0x02,
  0x95, 0x01,
  0x75, 0x05,
  0x81, 0x01,
  0x05, 0x01,
  0x09, 0x30,        // X
  0x09, 0x31,        // Y
  0x09, 0x38,        // Wheel
  0x15, 0x81,
  0x25, 0x7F,
  0x75, 0x08,
  0x95, 0x03,
  0x81, 0x06,
  0xC0,
  0xC0,
};

class ServerCallbacks : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer *server, NimBLEConnInfo &info) override {
    connected = true;
    // 1.25 ms 单位: 请求 7.5-15 ms，无 slave latency。
    server->updateConnParams(info.getConnHandle(), 6, 12, 0, 200);
  }

  void onDisconnect(NimBLEServer *server, NimBLEConnInfo &info, int reason) override {
    (void)server;
    (void)info;
    (void)reason;
    connected = false;
    mouseButtons = 0;
  }
};

static int payloadLength(uint8_t type) {
  switch (type) {
    case 0x01: return 2;
    case 0x02: return 2;
    case 0x03: return 1;
    case 0x04: return 3;
    case 0x05: return 0;
    default: return -1;
  }
}

static bool readByteWithTimeout(uint8_t &value, uint32_t timeoutMs = 50) {
  const uint32_t started = millis();
  while (!Serial.available()) {
    if (millis() - started > timeoutMs) return false;
    delay(0);
  }
  value = static_cast<uint8_t>(Serial.read());
  return true;
}

static void sendMouse(int8_t dx, int8_t dy, int8_t wheel) {
  if (!connected || !inputMouse) return;
  const uint8_t report[4] = {
    mouseButtons,
    static_cast<uint8_t>(dx),
    static_cast<uint8_t>(dy),
    static_cast<uint8_t>(wheel),
  };
  inputMouse->setValue(report, sizeof(report));
  inputMouse->notify();
}

static void sendKeyboard(uint8_t modifiers, uint8_t usage) {
  if (!connected || !inputKeyboard) return;
  const uint8_t report[8] = {modifiers, 0, usage, 0, 0, 0, 0, 0};
  inputKeyboard->setValue(report, sizeof(report));
  inputKeyboard->notify();
}

static bool asciiToHid(uint8_t value, uint8_t &usage, uint8_t &extraModifiers) {
  extraModifiers = 0;

  if (value >= 'a' && value <= 'z') {
    usage = 0x04 + (value - 'a');
    return true;
  }
  if (value >= 'A' && value <= 'Z') {
    usage = 0x04 + (value - 'A');
    extraModifiers = 0x02;
    return true;
  }
  if (value >= '1' && value <= '9') {
    usage = 0x1E + (value - '1');
    return true;
  }
  if (value == '0') {
    usage = 0x27;
    return true;
  }

  struct Entry {
    char value;
    uint8_t usage;
    bool shift;
  };
  static const Entry entries[] = {
    {'\n', 0x28, false}, {'\r', 0x28, false}, {'\t', 0x2B, false},
    {' ', 0x2C, false}, {'-', 0x2D, false}, {'_', 0x2D, true},
    {'=', 0x2E, false}, {'+', 0x2E, true}, {'[', 0x2F, false},
    {'{', 0x2F, true}, {']', 0x30, false}, {'}', 0x30, true},
    {'\\', 0x31, false}, {'|', 0x31, true}, {';', 0x33, false},
    {':', 0x33, true}, {'\'', 0x34, false}, {'"', 0x34, true},
    {'`', 0x35, false}, {'~', 0x35, true}, {',', 0x36, false},
    {'<', 0x36, true}, {'.', 0x37, false}, {'>', 0x37, true},
    {'/', 0x38, false}, {'?', 0x38, true}, {'!', 0x1E, true},
    {'@', 0x1F, true}, {'#', 0x20, true}, {'$', 0x21, true},
    {'%', 0x22, true}, {'^', 0x23, true}, {'&', 0x24, true},
    {'*', 0x25, true}, {'(', 0x26, true}, {')', 0x27, true},
  };

  for (const Entry &entry : entries) {
    if (static_cast<uint8_t>(entry.value) == value) {
      usage = entry.usage;
      extraModifiers = entry.shift ? 0x02 : 0;
      return true;
    }
  }
  return false;
}

static void sendArduinoKey(uint8_t protocolModifiers, uint8_t key, bool pressed) {
  if (!pressed) {
    sendKeyboard(0, 0);
    return;
  }

  uint8_t modifiers = protocolModifiers;
  uint8_t usage = 0;

  // Arduino Keyboard 风格修饰键 0x80..0x87。
  if (key >= 0x80 && key <= 0x87) {
    modifiers |= static_cast<uint8_t>(1U << (key - 0x80));
  } else if (key >= 136) {
    // Arduino 特殊键编码 = HID usage + 136。
    usage = key - 136;
  } else if (key != 0) {
    uint8_t extraModifiers = 0;
    if (!asciiToHid(key, usage, extraModifiers)) return;
    modifiers |= extraModifiers;
  }

  sendKeyboard(modifiers, usage);
}

static void handleFrame(uint8_t type, const uint8_t *payload) {
  if (!connected && type != 0x05) return;

  switch (type) {
    case 0x01:
      sendMouse(static_cast<int8_t>(payload[0]), static_cast<int8_t>(payload[1]), 0);
      break;
    case 0x02: {
      const uint8_t mask = payload[0] & 0x07;
      if (payload[1]) mouseButtons |= mask;
      else mouseButtons &= static_cast<uint8_t>(~mask);
      sendMouse(0, 0, 0);
      break;
    }
    case 0x03:
      sendMouse(0, 0, static_cast<int8_t>(payload[0]));
      break;
    case 0x04:
      sendArduinoKey(payload[0], payload[1], payload[2] != 0);
      break;
    case 0x05:
      Serial.print("OK ");
      Serial.println(connected ? 1 : 0);
      break;
  }
}

static void startBleHid() {
  NimBLEDevice::init(DEVICE_NAME);
  NimBLEDevice::setSecurityAuth(true, false, true);

  NimBLEServer *server = NimBLEDevice::createServer();
  server->setCallbacks(new ServerCallbacks());
  server->advertiseOnDisconnect(true);

  hid = new NimBLEHIDDevice(server);
  inputKeyboard = hid->getInputReport(KEYBOARD_REPORT_ID);
  hid->getOutputReport(KEYBOARD_REPORT_ID);
  inputMouse = hid->getInputReport(MOUSE_REPORT_ID);
  hid->setManufacturer("AirM2M");
  hid->setPnp(0x02, 0x303A, 0x4001, 0x0100);
  hid->setHidInfo(0x00, 0x01);
  hid->setReportMap(const_cast<uint8_t *>(REPORT_MAP), sizeof(REPORT_MAP));
  hid->setBatteryLevel(100);
  hid->startServices();

  NimBLEAdvertising *advertising = server->getAdvertising();
  advertising->setAppearance(0x03C2);
  advertising->addServiceUUID(hid->getHidService()->getUUID());
  advertising->enableScanResponse(true);
  advertising->start();
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_RUN, OUTPUT);
  pinMode(LED_LINK, OUTPUT);
  digitalWrite(LED_RUN, HIGH);
  digitalWrite(LED_LINK, LOW);
  startBleHid();
}

void loop() {
  digitalWrite(LED_RUN, HIGH);
  digitalWrite(LED_LINK, connected ? HIGH : ((millis() / 500) & 1));

  if (!Serial.available()) return;
  if (static_cast<uint8_t>(Serial.read()) != FRAME_HEAD) return;

  uint8_t type = 0;
  if (!readByteWithTimeout(type)) return;
  const int length = payloadLength(type);
  if (length < 0) return;

  uint8_t payload[4] = {0};
  uint8_t checksum = 0;
  for (int i = 0; i < length; ++i) {
    if (!readByteWithTimeout(payload[i])) return;
    checksum ^= payload[i];
  }

  uint8_t receivedChecksum = 0;
  if (!readByteWithTimeout(receivedChecksum)) return;
  if (checksum != receivedChecksum) return;
  handleFrame(type, payload);
}
