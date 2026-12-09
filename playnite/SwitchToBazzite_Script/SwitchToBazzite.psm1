function GetMainMenuItems {
  param($menuArgs)
  $item = New-Object Playnite.SDK.Plugins.ScriptMainMenuItem
  $item.Description = "Passa a Bazzite"
  $item.MenuSection = "@"
  $item.FunctionName = "Invoke-SwitchToBazzite"
  return $item
}

function Invoke-SwitchToBazzite {
  $choice = $PlayniteApi.Dialogs.ShowMessage(
    "Riavviare in Bazzite (Game Mode)?",
    "Passa a Bazzite",
    "YesNo"
  )
  if ($choice -ne "Yes") { return }
  $p = Start-Process -FilePath "schtasks.exe" -ArgumentList "/Run","/TN","PlayniteBootBazzite" -Wait -PassThru -NoNewWindow
  if ($p.ExitCode -ne 0) {
    $PlayniteApi.Dialogs.ShowErrorMessage("Task PlayniteBootBazzite fallito (exit $($p.ExitCode)).", "Passa a Bazzite")
  }
}
