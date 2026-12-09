# Map Bazzite Samba [roms] when Bazzite is running.
# Prefer WinBtrfs D: mount while Windows is the active OS (dual-boot).
$ErrorActionPreference = 'Stop'
$envFileCandidates = @(
  (Join-Path $PSScriptRoot '..\..\..\riccardograssi\framework\.env'),
  'C:\Users\ricca\Repos\riccardograssi\framework\.env'
)
$envFile = $envFileCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $envFile) { throw 'framework .env not found (need BAZZITE_SMB_PASSWORD)' }
$pass = (Select-String -Path $envFile -Pattern '^BAZZITE_SMB_PASSWORD=(.*)$').Matches[0].Groups[1].Value.Trim().Trim('"')
foreach ($hostName in @('bazzite.tailf582c9.ts.net', '100.69.7.11')) {
  cmdkey /delete:$hostName 2>$null | Out-Null
  cmdkey /add:$hostName /user:riccardo /pass:$pass | Out-Null
  net use \\$hostName\roms /delete /y 2>$null | Out-Null
  net use \\$hostName\roms /user:riccardo $pass | Out-Null
}
Write-Output 'OK'
Get-ChildItem '\\bazzite.tailf582c9.ts.net\roms' -ErrorAction SilentlyContinue | Select-Object -First 8 Name
