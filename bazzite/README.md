# bazzite/ (console-mod)

Customizzazioni sopra **Bazzite** (Game Mode / gamescope), non un fork dell’OS.

Parte del monorepo [`console-mod`](../README.md): plugin Decky, voci menu Steam (incl. **Passa a Playnite**), copia giochi Pi ↔ SSD, parser Windows per Steam ROM Manager.

## Cosa include

| Pezzo | Cosa fa |
| --- | --- |
| **Copia Giochi** (Decky) | Copia ROM/Windows dal Pi all’SSD e viceversa; scansione libreria |
| **Aggiorna libreria** | Voce sotto Libreria nel menu laterale Steam |
| **Copia su SSD** in Gestisci | Voce nativa nel sotto-menu Gestisci del gioco |
| **Finestrina %** | Overlay con percentuale; blocca Avvia finché la copia non finisce |
| **Windows - Proton** (SRM) | Parser per shortcut `.sh` in `Emulation/roms/windows` |
| **Spiritfarer helpers** | Script di copia/pack texture (uso manuale) |
| **Fallback HDD locale** | Copia: prima share di rete, se manca cerca lo stesso albero su un disco montato in `/run/media` |
| **remount-pi-lan.sh** | Remonta Samba sull’IP LAN (senza Tailscale) e fa uno speed test |

## Requisiti

- Bazzite in Game Mode
- [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader)
- Steam ROM Manager (EmuDeck / Bazzite)
- Mount del Pi (es. `/var/mnt/pi-streaming`) se usi la copia dalla rete

## Installazione

Sul Mini PC / deck con Bazzite:

```bash
git clone https://github.com/riccardograssi/console-mod.git
cd console-mod/bazzite
bash install.sh
```

Poi, in Game Mode:

1. Quick Access → Decky → ricarica **Copia Giochi** se serve  
2. Opzioni su un gioco → **Gestisci** → **Copia su SSD**  
3. Menu laterale → sotto **Libreria** → **Aggiorna libreria**

## Layout repo

```
plugin/copia-giochi/     # Decky plugin
game-copy/               # bridge Gestisci, worker, progress, spiritfarer
local-bin/               # hook "Aggiorna libreria" + reload-menu
systemd-user/            # unità utente
srm/windows-proton.json  # parser SRM Windows
scripts/remount-pi-lan.sh
install.sh
```

## Remount LAN (senza Tailscale)

Con Pi e Bazzite sulla stessa Wi‑Fi (`192.168.0.x`):

```bash
sudo bash scripts/remount-pi-lan.sh          # scansione
# oppure
sudo bash scripts/remount-pi-lan.sh 192.168.0.XX
```

## Note

- Non sostituisce Bazzite: si installa sopra.
- `gamemode-news-hook` di sistema non è in questa repo (binario `/usr/bin/gamemode-news-hook`).
- I path utente vengono riscritti da `install.sh` in base a `$HOME`.
- Per copiare da HDD attaccato al PC: montalo (appare in `/run/media/...`) con cartella `Download/Games` come sulla share; **Copia su SSD** usa la rete se c’è, altrimenti quel disco.
