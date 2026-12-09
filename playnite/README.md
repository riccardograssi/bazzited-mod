# playnite/ — lato Windows della console

## Estensione SwitchToBazzite

Copia in:

`%AppData%\Playnite\Extensions\SwitchToBazzite_Script\`

File in `SwitchToBazzite_Script/`:

- `extension.yaml`
- `SwitchToBazzite.psm1` — voce menu “Passa a Bazzite”
- `boot-bazzite.cmd` / `boot-bazzite.ps1` — `bcdedit /set {fwbootmgr} bootsequence {…}` poi `shutdown /r`

Task pianificato elevato **PlayniteBootBazzite** (`/RL HIGHEST`) esegue il `.cmd` (non passare `bcdedit` diretto in `/TR`).

GUID Bazzite EFI su questo MSI (verificare con `bcdedit /enum firmware`):

`{91bd511c-efdf-11f1-ac69-806e6f6e6963}`

## ROM da SSD Bazzite

Con Windows attivo, WinBtrfs monta il volume `bazzite` come `D:`.

Gli scanner Playnite puntano a path tipo:

`D:\home\riccardo\Emulation\roms\…`

Junction opzionali: `C:\Bazzite\roms`, `C:\Bazzite\pc`.

`scripts/map-bazzite-roms.ps1` è l’helper SMB (solo se Bazzite è acceso); in dual-boot preferire WinBtrfs/`D:`.

## Autologon console (`play`)

- Account locale `play`, profilo proprio (`C:\Users\play`), non remap su profilo Microsoft.
- `AutoAdminLogon=1`, **`ForceAutoLogon=0`** (così puoi uscire e entrare come `ricca`).
- Config app: junction da `C:\Users\ricca\…` verso `play` (vedi note in `docs/ecosystem.md`).
- Non committare password in chiaro in questo repo.

## ConsoleMainMenu + Steam switch

Copia in `%AppData%\Playnite\Extensions\`:

- `ConsoleMainMenu_Script/` — inject fullscreen MainMenu (Aggiorna libreria, account Steam, chiudi Steam)
- `SwitchSteamAccount_Script/` — stesse azioni sotto Estensioni

Script runtime (non solo repo):

`C:\ProgramData\PlayniteAutostart\steam-switch.ps1` ← allineare a `scripts/steam-switch.ps1`

Account: `windowshastalavista` (vista) / `wojsy35349` (BO3).

## Libreria Steam su HDD Streaming (Pi)

1. `E:` = `\\192.168.1.68\Streaming` (stessa LAN Fastweb).
2. Cartella: `E:\Download\StreamLibraryRemote`.
3. Symlink **locale** (Steam rifiuta install su rete):  
   `mklink /D C:\SteamLibraryStreaming \\192.168.1.68\Streaming\Download\StreamLibraryRemote`
4. Aggiungere `C:\SteamLibraryStreaming` in Steam → Impostazioni → Memoria.
