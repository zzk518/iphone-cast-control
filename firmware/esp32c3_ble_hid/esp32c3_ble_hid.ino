/*
 * ESP32-C3 BLE HID 桥接固件
 * ---------------------------------
 * 作用:把 USB 串口收到的指令转换成 BLE 蓝牙鼠标/键盘事件发给 iPhone。
 *
 * 依赖库(Arduino IDE 库管理器安装):
 *   - NimBLE-Arduino
 *   - ESP32BLECombo: https://github.com/kokofixcomputers/ESP32BLECombo
 *
 * 开发板设置(Arduino IDE):
 *   开发板: "AirM2M CORE ESP32C3"
 *   USB CDC On Boot: "Disabled" (经典版使用 CH343 串口)
 *
 * 串口协议(115200 波特率,二进制帧):
 *   帧头 0xAB + 类型(1字节) + 载荷 + 校验(载荷字节异或)
 *   类型 0x01 鼠标移动: int8 dx, int8 dy          (4字节帧+1校验)
 *   类型 0x02 鼠标按键: uint8 buttons(bit0左 bit1右 bit2中), uint8 press(1按下/0释放)
 *   类型 0x03 滚轮:     int8 wheel
 *   类型 0x04 键盘按键: uint8 modifiers, uint8 keycode, uint8 press
 *   类型 0x05 心跳/查询: 无载荷,回复 "OK <connected>\n"
 */

#include <ESP32BLECombo.h>

const uint8_t FRAME_HEAD = 0xAB;
const uint8_t LED_RUN = 12;
const uint8_t LED_LINK = 13;
const uint8_t HID_LEFT_CTRL = 0x80;
const uint8_t HID_LEFT_SHIFT = 0x81;
const uint8_t HID_LEFT_ALT = 0x82;
const uint8_t HID_LEFT_GUI = 0x83;

ESP32BLECombo ble;

// 各类型的载荷长度
int payloadLen(uint8_t type) {
  switch (type) {
    case 0x01: return 2;  // dx, dy
    case 0x02: return 2;  // buttons, press
    case 0x03: return 1;  // wheel
    case 0x04: return 3;  // modifiers, keycode, press
    case 0x05: return 0;  // ping
    default:   return -1;
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_RUN, OUTPUT);
  pinMode(LED_LINK, OUTPUT);
  digitalWrite(LED_RUN, HIGH);
  digitalWrite(LED_LINK, LOW);

  ESP32BLEComboConfig cfg;
  cfg.mode = ESP32BLEComboMode::KEYBOARD_MOUSE;
  cfg.deviceName = "iPhone Control C3";
  cfg.manufacturer = "AirM2M";
  cfg.batteryLevel = 100;
  cfg.appearance = ESP32BLEComboAppearance::MOUSE;
  cfg.enableSecurity = true;

  bool started = ble.begin(cfg);
  Serial.println(started ? "BLE READY" : "BLE ERROR");
}

bool readByteBlocking(uint8_t &b, uint32_t timeoutMs = 50) {
  uint32_t start = millis();
  while (!Serial.available()) {
    if (millis() - start > timeoutMs) return false;
  }
  b = Serial.read();
  return true;
}

void handleFrame(uint8_t type, uint8_t *p) {
  if (!ble.isConnected() && type != 0x05) return;

  switch (type) {
    case 0x01:
      ble.mouseMove((int8_t)p[0], (int8_t)p[1]);
      break;
    case 0x02: {
      uint8_t btn = 0;
      if (p[0] & 0x01) btn = ESP32BLECombo::MOUSE_LEFT;
      else if (p[0] & 0x02) btn = ESP32BLECombo::MOUSE_RIGHT;
      else if (p[0] & 0x04) btn = ESP32BLECombo::MOUSE_MIDDLE;
      if (btn) {
        if (p[1]) ble.mousePress(btn);
        else ble.mouseRelease(btn);
      }
      break;
    }
    case 0x03:
      ble.mouseScroll((int8_t)p[0]);
      break;
    case 0x04: {
      uint8_t mods = p[0], key = p[1], press = p[2];
      if (press) {
        if (mods & 0x01) ble.press(HID_LEFT_CTRL);
        if (mods & 0x02) ble.press(HID_LEFT_SHIFT);
        if (mods & 0x04) ble.press(HID_LEFT_ALT);
        if (mods & 0x08) ble.press(HID_LEFT_GUI);  // iPhone 上是 Cmd
        if (key) ble.press(key);
      } else {
        ble.releaseAll();
      }
      break;
    }
    case 0x05:
      Serial.print("OK ");
      Serial.println(ble.isConnected() ? 1 : 0);
      break;
  }
}

void updateStatusLeds() {
  digitalWrite(LED_RUN, HIGH);
  if (ble.isConnected()) {
    digitalWrite(LED_LINK, HIGH);
  } else {
    digitalWrite(LED_LINK, (millis() / 500) % 2);
  }
}

void loop() {
  updateStatusLeds();
  if (!Serial.available()) return;

  uint8_t b = Serial.read();
  if (b != FRAME_HEAD) return;  // 丢弃直到帧头,自动重新同步

  uint8_t type;
  if (!readByteBlocking(type)) return;
  int len = payloadLen(type);
  if (len < 0) return;

  uint8_t payload[4] = {0};
  for (int i = 0; i < len; i++) {
    if (!readByteBlocking(payload[i])) return;
  }

  uint8_t checksum;
  if (!readByteBlocking(checksum)) return;
  uint8_t calc = 0;
  for (int i = 0; i < len; i++) calc ^= payload[i];
  if (calc != checksum) return;  // 校验失败丢帧

  handleFrame(type, payload);
}
