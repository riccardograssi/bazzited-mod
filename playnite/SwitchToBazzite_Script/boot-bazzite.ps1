# One-shot boot into Bazzite EFI entry, then reboot.
# IMPORTANT: use bootsequence on {fwbootmgr}, NOT bootnext (invalid on this MSI firmware).
$ErrorActionPreference = 'Stop'
$bazziteGuid = '{91bd511c-efdf-11f1-ac69-806e6f6e6963}'
$p = Start-Process -FilePath 'bcdedit.exe' -ArgumentList '/set','{fwbootmgr}','bootsequence',$bazziteGuid -Wait -PassThru -NoNewWindow
if ($p.ExitCode -ne 0) { exit $p.ExitCode }
Start-Process -FilePath 'shutdown.exe' -ArgumentList '/r','/t','0','/f' -NoNewWindow
exit 0
