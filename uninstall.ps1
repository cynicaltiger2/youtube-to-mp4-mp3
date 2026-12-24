# Removes the Video Saver helper registration. Does not uninstall Python, yt-dlp or FFmpeg.
$ErrorActionPreference = 'Stop'
$HostName  = 'com.ytsaver.helper'
$HelperDir = Join-Path $PSScriptRoot 'helper'
$RegKey    = "HKCU:\Software\Google\Chrome\NativeMessagingHosts\$HostName"

if (Test-Path $RegKey) { Remove-Item -Path $RegKey -Recurse -Force; Write-Host "Removed registry entry $RegKey" }
else { Write-Host 'Registry entry was already gone.' }

foreach ($f in (Join-Path $HelperDir 'yt_helper.bat'), (Join-Path $HelperDir "$HostName.json")) {
    if (Test-Path $f) { Remove-Item $f -Force; Write-Host "Deleted $f" }
}
$tmp = Join-Path ([IO.Path]::GetTempPath()) 'video-saver'
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }

Write-Host "`nHelper removed. To remove the extension too: open chrome://extensions and click Remove on 'Video Saver (personal)'." -ForegroundColor Green
Write-Host 'Optional: winget uninstall -e --id yt-dlp.yt-dlp   (and yt-dlp.FFmpeg, DenoLand.Deno)'
