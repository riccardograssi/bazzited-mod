# Ecosistema console (MSI) — note operative

## OS

| Boot | Ruolo |
| --- | --- |
| Windows 11 (`ricca` MS + `play` locale) | Playnite fullscreen, emulatori, WinBtrfs `D:` |
| Bazzite deck-nvidia | Steam Game Mode, EmuDeck, Decky Copia Giochi |

Switch reciproci one-shot via firmware `bootsequence` (non `bootnext`).

## Account Windows

- **`play`**: autologon console (`AutoAdminLogon=1`, `ForceAutoLogon=0`).
- **`ricca`**: account Microsoft / PIN; raggiungibile dopo logoff (“Passa a ricca”).
- Config app: junction da profilo `ricca` → `play` (Local/Roaming app + Desktop/Documenti…). Non remap completo del profilo MS (provoca login loop).

## Rete

- MSI e Pi su **FASTWEB-ZZ323L** (stessa LAN): MSI tipicamente `192.168.1.64`, Pi `192.168.1.68`.
- Tailscale: `msi` / `100.90.34.104`, Pi `100.104.22.80`.
- Share Samba Pi **`Streaming`** → Windows `E:` (`\\192.168.1.68\Streaming`), utente `pi`. Task logon `MapStreamingLogon` rimonta `E:` per `play`.

## Storage

- SSD interno NTFS (`C:`): Windows + Playnite (~450 GB). Spazio stretto se restano giochi AAA locali (es. Cold War Battle.net ~136 GB).
- Volume Btrfs `bazzite` via WinBtrfs → `D:` (home EmuDeck). **Non** usare `D:` come libreria Steam Windows (filesystem Linux).
- HDD Pi ~1,8 TB share `Streaming`: archivio / libreria Steam remota.
  - Path giochi: `E:\Download\StreamLibraryRemote`
  - Steam **non installa** su path di rete `E:\…`: usare symlink locale `C:\SteamLibraryStreaming` → `\\192.168.1.68\Streaming\Download\StreamLibraryRemote` e registrare **quella** cartella in `libraryfolders.vdf`.
  - Prestazioni: HDD in rete (~20 MB/s) molto più lento di SSD locale (loading / stutter).

## Steam (Windows)

| Account | Ruolo |
| --- | --- |
| `windowshastalavista` (UI: windowsvista) | Libreria principale |
| `wojsy35349` (UI: dmitriyshults1984 / BO3) | Titoli tipo Black Ops 3 |

- Switch account: estensione menu + `C:\ProgramData\PlayniteAutostart\steam-switch.ps1` (`Vista` / `Bo3` / `Quit`).
- Family Sharing tra i due account può fallire per **regione** diversa.
- Guide Xbox: chiudere Steam o disabilitare focus Guide su Steam così il tasto apre Playnite.
- BO3 AppID `311210`: install preferita su libreria Streaming (symlink) se `C:` non ha spazio.

## Menu Playnite fullscreen

Estensioni in `%AppData%\Playnite\Extensions\` (profilo `play` / junction):

- `SwitchToBazzite_Script` — Passa a Bazzite
- `ConsoleMainMenu_Script` — inject MainMenu: Aggiorna libreria, switch Steam, chiudi Steam
- `SwitchSteamAccount_Script` — voci Estensioni (fallback)

“Aggiorna libreria” deve **chiudere il menu** prima di `UpdateGamesCommand`, altrimenti overlay grigio non cliccabile.

## Menu Bazzite

- Playnite: **Passa a Bazzite** (script + task elevato).
- Bazzite Steam sidebar: **Passa a Playnite** (hook + `reboot_to_windows` Decky).
