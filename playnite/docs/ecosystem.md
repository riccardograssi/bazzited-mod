# Ecosistema console (MSI) — note operative

## OS

| Boot | Ruolo |
| --- | --- |
| Windows 11 (`ricca` MS + `play` locale) | Playnite fullscreen, emulatori, WinBtrfs `D:` |
| Bazzite deck-nvidia | Steam Game Mode, EmuDeck, Decky Copia Giochi |

Switch reciproci one-shot via firmware boot next / bootsequence.

## Account Windows

- **`play`**: autologon console (`AutoAdminLogon=1`, `ForceAutoLogon=0`).
- **`ricca`**: account Microsoft / PIN; raggiungibile dopo logoff (“Passa a ricca”).
- Config app: junction da profilo `ricca` → `play` (Local/Roaming app + Desktop/Documenti…). Non remap completo del profilo MS (provoca login loop).

## Storage

- SSD interno: Windows + Playnite.
- SSD/USB Btrfs etichetta `bazzite`: home EmuDeck `/home/riccardo/Emulation`.
- Da Windows: WinBtrfs → `D:\home\riccardo\…`.
- Da Bazzite: Pi Samba `Streaming` in `/var/mnt/pi-streaming`; ROM spesso symlink verso il Pi.

## Menu

- Playnite: **Passa a Bazzite** (script extension + task elevato).
- Bazzite Steam sidebar: **Passa a Playnite** (hook + `reboot_to_windows` Decky).
