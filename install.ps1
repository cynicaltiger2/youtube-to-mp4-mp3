# Registers the Video Saver helper with Chrome for the current Windows user (no admin needed).
# Usage: double-click install.cmd, or:  powershell -ExecutionPolicy Bypass -File install.ps1 [-ExtensionId <id>]
param([string]$ExtensionId)
$ErrorActionPreference = 'Stop'

$HostName     = 'com.ytsaver.helper'
$HelperDir    = Join-Path $PSScriptRoot 'helper'
$Script       = Join-Path $HelperDir 'yt_helper.py'
$Bat          = Join-Path $HelperDir 'yt_helper.bat'
$ManifestPath = Join-Path $HelperDir "$HostName.json"
$RegKey       = "HKCU:\Software\Google\Chrome\NativeMessagingHosts\$HostName"

function Fail($msg) { Write-Host "`n$msg" -ForegroundColor Red; exit 1 }

Write-Host '=== Video Saver helper installer ===' -ForegroundColor Cyan
if (-not (Test-Path $Script)) { Fail "Can't find $Script. Run this from the project folder." }

# 1. Extension ID
if (-not $ExtensionId) {
    Write-Host "`nOpen chrome://extensions, turn on Developer mode, and copy the ID shown under 'Video Saver (personal)'."
    $ExtensionId = Read-Host 'Paste the extension ID here'
}
$ExtensionId = $ExtensionId.Trim()
if ($ExtensionId -notmatch '^[a-p]{32}$') { Fail 'That is not a valid extension ID (it should be 32 letters from a to p).' }

# 2. Python 3.8+
$code = "import sys; print(sys.executable if sys.version_info >= (3, 8) else '')"
$Python = $null
foreach ($cmd in 'py', 'python') {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { continue }
    $pyArgs = if ($cmd -eq 'py') { @('-3', '-c', $code) } else { @('-c', $code) }
    try { $out = & $cmd @pyArgs 2>$null } catch { continue }
    if ($LASTEXITCODE -eq 0 -and $out -and (Test-Path ($out | Select-Object -Last 1).Trim())) {
        $Python = ($out | Select-Object -Last 1).Trim(); break
    }
}
if (-not $Python) { Fail 'Python 3.8 or newer was not found. Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then run this again.' }
Write-Host "Python:  $Python"

# 3. Launcher and manifest (Chrome can only start an .exe or .bat, not a .py file directly)
$batText = "@echo off`r`n`"$Python`" -u `"%~dp0yt_helper.py`" %*`r`n"
[IO.File]::WriteAllText($Bat, $batText, [Text.Encoding]::Default)

$manifest = [ordered]@{
    name            = $HostName
    description     = 'Video Saver helper (yt-dlp + FFmpeg)'
    path            = 'yt_helper.bat'
    type            = 'stdio'
    allowed_origins = @("chrome-extension://$ExtensionId/")
}
# UTF-8 without BOM: Chrome won't read a manifest that starts with a BOM.
[IO.File]::WriteAllText($ManifestPath, ($manifest | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))

# 4. Registry entry that tells Chrome where the manifest is
New-Item -Path $RegKey -Force | Out-Null
Set-Item -Path $RegKey -Value $ManifestPath
Write-Host "Registered $HostName for extension $ExtensionId"

# 5. Self-test and tool check
Write-Host ''
& $Python -I $Script --self-test
if ($LASTEXITCODE -ne 0) { Fail 'The helper self-test failed. See the error above.' }

$links = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links'
foreach ($tool in 'yt-dlp', 'ffmpeg', 'deno') {
    $found = (Get-Command $tool -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $links "$tool.exe")) -or (Test-Path (Join-Path $HelperDir "$tool.exe"))
    if (-not $found) { Write-Host "WARNING: $tool not found. Install it with:  winget install -e --id yt-dlp.yt-dlp" -ForegroundColor Yellow }
}

Write-Host "`nDone. Fully close Chrome (all windows) and open it again, then try the extension." -ForegroundColor Green
