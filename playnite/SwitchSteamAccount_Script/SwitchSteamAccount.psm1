$script:SteamDir = 'C:\Program Files (x86)\Steam'
$script:LoginUsers = Join-Path $script:SteamDir 'config\loginusers.vdf'
$script:SteamExe = Join-Path $script:SteamDir 'steam.exe'

# windowsvista (libreria principale) / wojsy35349 (BO3)
$script:Accounts = @{
  Vista = @{ Id = '76561198377247896'; Name = 'windowshastalavista'; Label = 'windowsvista' }
  Bo3   = @{ Id = '76561199520357210'; Name = 'wojsy35349';          Label = 'BO3 (wojsy)' }
}

function GetMainMenuItems {
  param($menuArgs)
  $a = New-Object Playnite.SDK.Plugins.ScriptMainMenuItem
  $a.Description = "Steam: account windowsvista"
  $a.MenuSection = "@"
  $a.FunctionName = "Invoke-SteamAccountVista"

  $b = New-Object Playnite.SDK.Plugins.ScriptMainMenuItem
  $b.Description = "Steam: account BO3"
  $b.MenuSection = "@"
  $b.FunctionName = "Invoke-SteamAccountBo3"

  return @($a, $b)
}

function Invoke-SteamAccountVista {
  Switch-SteamAccount -AccountKey 'Vista'
}

function Invoke-SteamAccountBo3 {
  Switch-SteamAccount -AccountKey 'Bo3'
}

function Switch-SteamAccount {
  param([string]$AccountKey)
  $acc = $script:Accounts[$AccountKey]
  if (-not $acc) {
    $PlayniteApi.Dialogs.ShowErrorMessage("Account sconosciuto.", "Steam")
    return
  }
  if (-not (Test-Path $script:LoginUsers)) {
    $PlayniteApi.Dialogs.ShowErrorMessage("loginusers.vdf non trovato.", "Steam")
    return
  }

  $choice = $PlayniteApi.Dialogs.ShowMessage(
    "Passare a Steam $($acc.Label)?`nSteam verra chiuso e riaperto.",
    "Cambia account Steam",
    "YesNo"
  )
  if ($choice -ne "Yes") { return }

  try {
    Stop-SteamProcesses
    Set-SteamAutoLogin -SteamId $acc.Id
    Start-Process -FilePath $script:SteamExe
    $PlayniteApi.Dialogs.ShowMessage(
      "Steam in avvio come $($acc.Label).`nPoi aggiorna la libreria Steam in Playnite se non vedi i giochi.",
      "Cambia account Steam"
    )
  } catch {
    $PlayniteApi.Dialogs.ShowErrorMessage("Errore: $($_.Exception.Message)", "Steam")
  }
}

function Stop-SteamProcesses {
  $names = @('steam', 'steamwebhelper', 'steamservice')
  foreach ($n in $names) {
    Get-Process -Name $n -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  }
  # wait until lock released
  for ($i = 0; $i -lt 20; $i++) {
    if (-not (Get-Process -Name steam -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 250
  }
  Start-Sleep -Seconds 1
}

function Set-SteamAutoLogin {
  param([string]$SteamId)
  $raw = [IO.File]::ReadAllText($script:LoginUsers)
  $ts = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds().ToString()

  # Flip AutoLogin: 1 only for target SteamId block
  $pattern = '("users"\s*\{)([\s\S]*)(\n\})'
  if ($raw -notmatch '"users"') { throw 'Formato loginusers.vdf non riconosciuto' }

  # Split by steam id blocks: "7656..." {
  $out = New-Object System.Text.StringBuilder
  [void]$out.AppendLine('"users"')
  [void]$out.AppendLine('{')

  $blockRe = [regex]'"(\d{17})"\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}'
  $matches = $blockRe.Matches($raw)
  if ($matches.Count -eq 0) { throw 'Nessun account in loginusers.vdf' }

  foreach ($m in $matches) {
    $id = $m.Groups[1].Value
    $body = $m.Groups[2].Value
    $isTarget = ($id -eq $SteamId)

    if ($body -match '"AutoLogin"\s+"[01]"') {
      $body = [regex]::Replace($body, '"AutoLogin"\s+"[01]"', ('"AutoLogin"' + "`t`t`"" + $(if ($isTarget) { '1' } else { '0' }) + '"'))
    } else {
      $body = $body.TrimEnd() + "`n`t`t""AutoLogin""`t`t""$(if ($isTarget) { '1' } else { '0' })""`n`t"
    }

    if ($isTarget) {
      if ($body -match '"timestamp"\s+"\d+"') {
        $body = [regex]::Replace($body, '"timestamp"\s+"\d+"', ('"timestamp"' + "`t`t`"$ts`""))
      }
      if ($body -match '"MostRecent"\s+"[01]"') {
        $body = [regex]::Replace($body, '"MostRecent"\s+"[01]"', '"MostRecent"' + "`t`t`"1`"")
      } elseif ($body -notmatch '"MostRecent"') {
        $body = $body.TrimEnd() + "`n`t`t""MostRecent""`t`t""1""`n`t"
      }
    } else {
      if ($body -match '"MostRecent"\s+"[01]"') {
        $body = [regex]::Replace($body, '"MostRecent"\s+"[01]"', '"MostRecent"' + "`t`t`"0`"")
      }
    }

    [void]$out.AppendLine("`t`"$id`"")
    [void]$out.AppendLine("`t{")
    # normalize body lines
    foreach ($line in ($body -split "`r?`n")) {
      $t = $line.Trim()
      if ($t.Length -eq 0) { continue }
      [void]$out.AppendLine("`t`t$t")
    }
    [void]$out.AppendLine("`t}")
  }
  [void]$out.AppendLine('}')

  $bak = $script:LoginUsers + '.bak-switch'
  Copy-Item $script:LoginUsers $bak -Force
  [IO.File]::WriteAllText($script:LoginUsers, $out.ToString())
}
