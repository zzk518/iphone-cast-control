[CmdletBinding()]
param(
    [switch]$Repair
)

$ErrorActionPreference = "Stop"

function Assert-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        $arguments = @(
            "-NoProfile",
            "-ExecutionPolicy", "Bypass",
            "-File", "`"$PSCommandPath`""
        )
        if ($Repair) { $arguments += "-Repair" }
        Start-Process powershell.exe -Verb RunAs -ArgumentList $arguments
        exit
    }
}

function Install-WingetPackage {
    param(
        [Parameter(Mandatory = $true)][string]$Id,
        [Parameter(Mandatory = $true)][string]$Name
    )

    & winget list --id $Id --exact --accept-source-agreements | Out-Null
    $alreadyInstalled = ($LASTEXITCODE -eq 0)
    if ($alreadyInstalled -and -not $Repair) {
        Write-Host "$Name is already installed."
        return
    }

    Write-Host "Installing or repairing $Name..."
    $arguments = @(
        "install", "--id", $Id, "--exact",
        "--accept-package-agreements", "--accept-source-agreements",
        "--silent"
    )
    if ($Repair) { $arguments += "--force" }
    & winget @arguments
    if ($LASTEXITCODE -ne 0) {
        throw "winget failed to install $Name (exit code $LASTEXITCODE)."
    }
}

function Find-BonjourService {
    foreach ($serviceName in @("Bonjour Service", "mDNSResponder")) {
        $service = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
        if ($service) { return $service }
    }
    return $null
}

function Find-BonjourExecutable {
    $candidates = @(
        (Join-Path $env:ProgramFiles "Bonjour\mDNSResponder.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Bonjour\mDNSResponder.exe")
    ) | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) }
    return $candidates | Select-Object -First 1
}

function Find-UxPlay {
    $command = Get-Command uxplay.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "uxplay-windows\_internal\bin\uxplay.exe"),
        (Join-Path $env:ProgramFiles "uxplay-windows\_internal\bin\uxplay.exe"),
        (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\uxplay.exe")
    ) | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) }
    return $candidates | Select-Object -First 1
}

Assert-Administrator

if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
    throw "winget was not found. Install or update App Installer from Microsoft Store."
}

Install-WingetPackage -Id "Apple.Bonjour" -Name "Apple Bonjour"
Install-WingetPackage -Id "leapbtw.uxplay" -Name "UxPlay"

$bonjour = Find-BonjourService
if (-not $bonjour) {
    throw "Bonjour is installed but its Windows service was not found. Restart Windows and run this script with -Repair."
}
Set-Service -Name $bonjour.Name -StartupType Automatic
if ($bonjour.Status -ne "Running") {
    Start-Service -Name $bonjour.Name
}

$uxplay = Find-UxPlay
if (-not $uxplay) {
    throw "UxPlay is installed but uxplay.exe could not be located. Firewall rules were not created."
}

$ruleBase = "iPhone Cast Control -"
Get-NetFirewallRule -DisplayName "$ruleBase *" -ErrorAction SilentlyContinue |
    Remove-NetFirewallRule

New-NetFirewallRule -DisplayName "$ruleBase UxPlay UDP In" -Direction Inbound `
    -Action Allow -Program $uxplay -Protocol UDP -Profile Private,Public | Out-Null
New-NetFirewallRule -DisplayName "$ruleBase UxPlay TCP In" -Direction Inbound `
    -Action Allow -Program $uxplay -Protocol TCP -Profile Private,Public | Out-Null

$bonjourExecutable = Find-BonjourExecutable
if (-not $bonjourExecutable) {
    throw "Bonjour is running but mDNSResponder.exe could not be located."
}
New-NetFirewallRule -DisplayName "$ruleBase Bonjour mDNS In" -Direction Inbound `
    -Action Allow -Program $bonjourExecutable -Protocol UDP -LocalPort 5353 `
    -Profile Private,Public | Out-Null

Write-Host ""
Write-Host "Dependency setup completed." -ForegroundColor Green
Write-Host "Bonjour is running and UxPlay is allowed on Private/Public firewall profiles."
Write-Host "No Windows network category was changed."
