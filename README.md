# console-mod

Modifiche all’ecosistema **console** sul portatile MSI: dual-boot **Windows/Playnite** + **Bazzite** (Game Mode).

Repo ex `bazzited-mod`, riorganizzato in due alberi.

| Cartella | Cosa |
| --- | --- |
| [`bazzite/`](bazzite/) | Decky plugin Copia Giochi, menu Steam, “Passa a Playnite”, SRM Windows-Proton, install |
| [`playnite/`](playnite/) | Estensione “Passa a Bazzite”, script WinBtrfs/ROM, note autologon console |

## Install rapida

**Bazzite (Game Mode):**

```bash
git clone https://github.com/riccardograssi/console-mod.git
cd console-mod/bazzite
bash install.sh
```

**Playnite (Windows):** vedi [`playnite/README.md`](playnite/README.md).

## Dual-boot (stato attuale)

- BootOrder: Windows prima, Bazzite dopo (timeout breve).
- Da Playnite → Bazzite: one-shot `bcdedit … bootsequence` (non `bootnext`) + reboot.
- Da Bazzite → Playnite: menu “Passa a Playnite” → `efibootmgr -n 0000` + reboot.
- ROM Bazzite: SSD Btrfs; da Windows montato con **WinBtrfs** come `D:` (share Samba solo mentre Bazzite è avviato).
- Sessione console Windows: utente locale `play` con autologon; account Microsoft `ricca` ancora raggiungibile (ForceAutoLogon off + “Passa a ricca”).
