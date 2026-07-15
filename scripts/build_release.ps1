[CmdletBinding()]
param(
    [string]$Version = "1.0.0",
    [string]$EsptoolPath,
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$DistRoot = Join-Path $RepoRoot "dist"
$ReleaseDir = Join-Path $DistRoot "release"
$PyInstallerDist = Join-Path $DistRoot "pyinstaller"
$WorkDir = Join-Path $RepoRoot "build\pyinstaller"
$FirmwareSource = Join-Path $RepoRoot "firmware\release_bins"

function Invoke-Python {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        & py.exe -3 @Arguments
    } elseif (Get-Command python.exe -ErrorAction SilentlyContinue) {
        & python.exe @Arguments
    } else {
        throw "Python 3 was not found. Install Python 3.10 or newer."
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed (exit code $LASTEXITCODE): $($Arguments -join ' ')"
    }
}

function Find-RequiredFile {
    param(
        [Parameter(Mandatory = $true)][string]$Directory,
        [Parameter(Mandatory = $true)][string]$Name
    )
    $match = Get-ChildItem -LiteralPath $Directory -Filter $Name -File -Recurse |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if (-not $match) {
        throw "Missing firmware file $Name under $Directory."
    }
    return $match.FullName
}

function Resolve-Esptool {
    if ($EsptoolPath) {
        if (-not (Test-Path -LiteralPath $EsptoolPath -PathType Leaf)) {
            throw "The specified esptool.exe does not exist: $EsptoolPath"
        }
        return (Resolve-Path -LiteralPath $EsptoolPath).Path
    }

    $arduinoRoot = Join-Path $env:LOCALAPPDATA "Arduino15\packages\esp32\tools"
    if (-not (Test-Path -LiteralPath $arduinoRoot -PathType Container)) {
        throw "Arduino ESP32 tools were not found. Install the Arduino ESP32 core or pass -EsptoolPath."
    }
    $match = Get-ChildItem -LiteralPath $arduinoRoot -Filter "esptool.exe" -File -Recurse |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if (-not $match) {
        # Some Arduino installations expose the executable at the known path
        # but do not enumerate it correctly through Get-ChildItem.
        $esptoolRoot = Join-Path $arduinoRoot "esptool_py"
        if (Test-Path -LiteralPath $esptoolRoot -PathType Container) {
            $knownPath = Get-ChildItem -LiteralPath $esptoolRoot -Directory |
                Sort-Object Name -Descending |
                ForEach-Object { Join-Path $_.FullName "esptool.exe" } |
                Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
                Select-Object -First 1
            if ($knownPath) {
                return (Resolve-Path -LiteralPath $knownPath).Path
            }
        }
    }
    if (-not $match) {
        throw "esptool.exe was not found in the Arduino ESP32 tools. Pass -EsptoolPath to specify it."
    }
    return $match.FullName
}

Write-Host "Checking Python build dependencies..."
Invoke-Python -Arguments @("-m", "pip", "install", "--disable-pip-version-check", "-r", (Join-Path $RepoRoot "pc\requirements.txt"))
try {
    Invoke-Python -Arguments @("-c", "import PyInstaller")
} catch {
    Invoke-Python -Arguments @("-m", "pip", "install", "--disable-pip-version-check", "pyinstaller")
}

foreach ($directory in @($ReleaseDir, $PyInstallerDist, $WorkDir)) {
    if (Test-Path -LiteralPath $directory) {
        Remove-Item -LiteralPath $directory -Recurse -Force
    }
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
}

Write-Host "Building Windows executables with PyInstaller..."
foreach ($spec in @("integrated_control.spec", "flash_helper.spec")) {
    Invoke-Python -Arguments @(
        "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--distpath", $PyInstallerDist,
        "--workpath", $WorkDir,
        (Join-Path $RepoRoot "packaging\$spec")
    )
}

Copy-Item -LiteralPath (Join-Path $PyInstallerDist "iPhoneCastControl.exe") -Destination $ReleaseDir
Copy-Item -LiteralPath (Join-Path $PyInstallerDist "ESP32Flasher.exe") -Destination $ReleaseDir
Copy-Item -LiteralPath (Join-Path $RepoRoot "scripts\setup_dependencies.ps1") -Destination (Join-Path $ReleaseDir "SetupDependencies.ps1")
Copy-Item -LiteralPath (Join-Path $RepoRoot "QUICKSTART.md") -Destination $ReleaseDir
Copy-Item -LiteralPath (Join-Path $RepoRoot "THIRD_PARTY_NOTICES.md") -Destination $ReleaseDir

if (-not (Test-Path -LiteralPath $FirmwareSource -PathType Container)) {
    throw "Missing $FirmwareSource. Generate release_bins with the firmware workflow first."
}
$releaseFirmware = New-Item -ItemType Directory -Path (Join-Path $ReleaseDir "firmware") -Force
$firmwarePatterns = [ordered]@{
    "bootloader.bin"  = @("bootloader.bin", "*.bootloader.bin")
    "partitions.bin"  = @("partitions.bin", "*.partitions.bin")
    "application.bin" = @("application.bin", "*.ino.bin")
}
foreach ($targetName in $firmwarePatterns.Keys) {
    $source = $null
    foreach ($pattern in $firmwarePatterns[$targetName]) {
        try {
            $source = Find-RequiredFile -Directory $FirmwareSource -Name $pattern
            break
        } catch {
            $source = $null
        }
    }
    if (-not $source) { throw "Missing firmware image for $targetName." }
    Copy-Item -LiteralPath $source -Destination (Join-Path $releaseFirmware.FullName $targetName)
}

$bootApp0 = Get-ChildItem -LiteralPath $FirmwareSource -Filter "boot_app0*.bin" -File -Recurse |
    Select-Object -First 1
if (-not $bootApp0) {
    $arduinoHardware = Join-Path $env:LOCALAPPDATA "Arduino15\packages\esp32\hardware\esp32"
    if (Test-Path -LiteralPath $arduinoHardware -PathType Container) {
        $bootApp0 = Get-ChildItem -LiteralPath $arduinoHardware -Filter "boot_app0.bin" -File -Recurse |
            Sort-Object LastWriteTime -Descending |
            Select-Object -First 1
    }
}
if (-not $bootApp0) { throw "Missing boot_app0.bin in firmware output and Arduino ESP32 core." }
Copy-Item -LiteralPath $bootApp0.FullName -Destination (Join-Path $releaseFirmware.FullName "boot_app0.bin")

$resolvedEsptool = Resolve-Esptool
$esptoolDir = New-Item -ItemType Directory -Path (Join-Path $ReleaseDir "esptool") -Force
Copy-Item -LiteralPath $resolvedEsptool -Destination (Join-Path $esptoolDir.FullName "esptool.exe")

$installerPath = $null
if (-not $SkipInstaller) {
    $isccCandidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    $iscc = $isccCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) } |
        Select-Object -First 1
    if ($iscc) {
        Write-Host "Building the Inno Setup installer..."
        & $iscc "/DMyAppVersion=$Version" (Join-Path $RepoRoot "installer\iphone_cast_control.iss")
        if ($LASTEXITCODE -ne 0) {
            throw "Inno Setup failed (exit code $LASTEXITCODE)."
        }
        $installerPath = Join-Path $DistRoot "installer\iPhoneCastControl-Setup.exe"
    } else {
        Write-Warning "Inno Setup 6 was not found; skipping installer compilation and building the ZIP."
    }
}

$zipPath = Join-Path $DistRoot "iPhoneCastControl-$Version-win64.zip"
if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
Compress-Archive -Path (Join-Path $ReleaseDir "*") -DestinationPath $zipPath -CompressionLevel Optimal

$artifacts = @($zipPath)
if ($installerPath -and (Test-Path -LiteralPath $installerPath -PathType Leaf)) {
    $artifacts += $installerPath
}
foreach ($artifact in $artifacts) {
    $hash = (Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash.ToLowerInvariant()
    $hashFile = "$artifact.sha256"
    "$hash  $([IO.Path]::GetFileName($artifact))" | Set-Content -LiteralPath $hashFile -Encoding ASCII
    Write-Host "Created: $artifact"
    Write-Host "SHA256: $hash"
}
