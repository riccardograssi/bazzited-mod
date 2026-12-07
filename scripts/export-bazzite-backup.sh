#!/usr/bin/env bash
# Esporta impostazioni/custom Bazzite in una cartella ripristinabile su un altro PC.
# Non include i giochi grandi (ROM/PC), solo config + plugin + script.
set -euo pipefail

HOME_DIR="${HOME:?}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="${1:-$HOME_DIR/Emulation/backup/bazzite-config-$STAMP}"
mkdir -p "$OUT"

copy_tree() {
  local src="$1" dest="$2"
  if [[ -e "$src" ]]; then
    mkdir -p "$(dirname "$dest")"
    rsync -a --delete \
      --exclude='cache/' \
      --exclude='**/cache/**' \
      --exclude='bis/' \
      --exclude='**/bis/**' \
      --exclude='sdmc/' \
      --exclude='**/sdmc/**' \
      --exclude='games/*/cache/' \
      --exclude='*.log' \
      --exclude='__pycache__/' \
      "$src" "$dest"
    echo "OK  $src"
  else
    echo "SKIP missing $src"
  fi
}

echo "==> Export → $OUT"

# Custom bazzited-mod
copy_tree "$HOME_DIR/homebrew/plugins/copia-giochi/" "$OUT/homebrew/plugins/copia-giochi/"
copy_tree "$HOME_DIR/.config/game-copy/" "$OUT/config/game-copy/"
mkdir -p "$OUT/local-bin" "$OUT/systemd-user"
for f in copia-menu-hook.py copia-menu-hook.sh reload-menu.py; do
  [[ -f "$HOME_DIR/.local/bin/$f" ]] && cp -a "$HOME_DIR/.local/bin/$f" "$OUT/local-bin/"
done
for u in copia-menu-bridge.service copia-menu-hook.service copia-progress.service; do
  [[ -f "$HOME_DIR/.config/systemd/user/$u" ]] && cp -a "$HOME_DIR/.config/systemd/user/$u" "$OUT/systemd-user/"
done

# Emulation / SRM / EmuDeck (config, non i giochi)
copy_tree "$HOME_DIR/.config/steam-rom-manager/" "$OUT/config/steam-rom-manager/"
copy_tree "$HOME_DIR/.config/EmuDeck/" "$OUT/config/EmuDeck/"
# Ryujinx: config + updates.json / gui, senza cache/bis enormi
if [[ -d "$HOME_DIR/.config/Ryujinx" ]]; then
  mkdir -p "$OUT/config/Ryujinx"
  rsync -a \
    --exclude='cache/' --exclude='**/cache/**' \
    --exclude='bis/' --exclude='sdmc/' --exclude='system/' \
    "$HOME_DIR/.config/Ryujinx/" "$OUT/config/Ryujinx/"
  echo "OK  Ryujinx config (senza cache/bis)"
fi
# puntatori update/DLC Emulation storage (json + symlink targets list)
if [[ -d "$HOME_DIR/Emulation/storage/ryujinx" ]]; then
  mkdir -p "$OUT/emulation-storage-ryujinx"
  rsync -a \
    --exclude='games/*/cache/' \
    --include='*/' \
    --include='*.json' \
    --include='*.json.*' \
    --include='*.nsp' \
    --include='*.xci' \
    --exclude='*' \
    "$HOME_DIR/Emulation/storage/ryujinx/" "$OUT/emulation-storage-ryujinx/" || true
  # salva elenco symlink update
  find "$HOME_DIR/Emulation/storage/ryujinx/updates" -maxdepth 1 \( -type l -o -type f \) -printf '%f\t%l\t%s\n' \
    > "$OUT/emulation-storage-ryujinx/updates-index.tsv" 2>/dev/null || true
fi

# Windows launchers (.sh) — leggeri
if [[ -d "$HOME_DIR/Emulation/roms/windows" ]]; then
  mkdir -p "$OUT/emulation-roms-windows"
  find "$HOME_DIR/Emulation/roms/windows" -maxdepth 1 -name '*.sh' -exec cp -a {} "$OUT/emulation-roms-windows/" \;
fi

# Steam userdata essenziale (shortcut, config, non shadercache)
STEAM_UD="$HOME_DIR/.local/share/Steam/userdata"
if [[ -d "$STEAM_UD" ]]; then
  mkdir -p "$OUT/steam-userdata"
  rsync -a \
    --include='*/' \
    --include='config/***' \
    --include='720/***' \
    --include='760/***' \
    --exclude='*' \
    "$STEAM_UD/" "$OUT/steam-userdata/" || true
  echo "OK  steam userdata (config/shortcuts)"
fi

# It Takes Two / Proton prefix settings (lingua, save config)
COMPAT="$HOME_DIR/.local/share/Steam/steamapps/compatdata/3041561035"
if [[ -d "$COMPAT" ]]; then
  mkdir -p "$OUT/compatdata-3041561035-config"
  CFG="$COMPAT/pfx/drive_c/users/steamuser/AppData/Local/ItTakesTwo/Saved/Config"
  [[ -d "$CFG" ]] && rsync -a "$CFG/" "$OUT/compatdata-3041561035-config/" && echo "OK  ItTakesTwo config"
fi

# Mount rete
mkdir -p "$OUT/system"
grep -n 'pi-streaming\|cifs' /etc/fstab 2>/dev/null > "$OUT/system/fstab-pi-streaming.txt" || true
[[ -f /etc/samba/pi-streaming.cred ]] && echo "PRESENT /etc/samba/pi-streaming.cred (NON copiato: secret)" > "$OUT/system/pi-streaming.cred.NOTE"
# ufw note
command -v ufw >/dev/null && sudo -n ufw status 2>/dev/null > "$OUT/system/ufw-status.txt" || true

# Inventario
{
  echo "# bazzite-config backup $STAMP"
  echo "host=$(hostname 2>/dev/null || true)"
  echo "user=$USER"
  echo "home=$HOME_DIR"
  echo
  echo "## Incluso"
  echo "- plugin Decky Copia Giochi + game-copy + systemd user + local-bin"
  echo "- steam-rom-manager, EmuDeck config, Ryujinx config (no cache/bis)"
  echo "- windows .sh launchers, steam userdata config/shortcuts"
  echo "- It Takes Two Proton GameUserSettings/Engine ini"
  echo
  echo "## NON incluso (ricostruire / ricopiare a parte)"
  echo "- Emulation/pc giochi Windows (It Takes Two ~45GB)"
  echo "- ROM Switch/PS2/... e update NSP grandi (solo index/symlink)"
  echo "- password Samba / credenziali"
  echo "- shader cache, Proton prefixes interi"
  echo
  echo "## Restore rapido"
  echo "1. Installa Bazzite + Decky + EmuDeck/SRM"
  echo "2. bash restore-bazzite-backup.sh /percorso/di/questa/cartella"
  echo "3. Ricopia i giochi in Emulation/pc e Emulation/roms se serve"
  echo "4. Rimonta pi-streaming (scripts/remount-pi-lan.sh) se usi il Pi"
} > "$OUT/README.txt"

# restore script dentro il backup
cat > "$OUT/restore-bazzite-backup.sh" <<'RESTORE'
#!/usr/bin/env bash
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
HOME_DIR="${HOME:?}"
echo "Restore da $SRC → $HOME_DIR"

restore_tree() {
  local from="$1" to="$2"
  [[ -e "$from" ]] || return 0
  mkdir -p "$to"
  rsync -a "$from" "$to"
  echo "OK  $to"
}

restore_tree "$SRC/homebrew/plugins/copia-giochi/" "$HOME_DIR/homebrew/plugins/copia-giochi/"
restore_tree "$SRC/config/game-copy/" "$HOME_DIR/.config/game-copy/"
restore_tree "$SRC/config/steam-rom-manager/" "$HOME_DIR/.config/steam-rom-manager/"
restore_tree "$SRC/config/EmuDeck/" "$HOME_DIR/.config/EmuDeck/"
restore_tree "$SRC/config/Ryujinx/" "$HOME_DIR/.config/Ryujinx/"

mkdir -p "$HOME_DIR/.local/bin" "$HOME_DIR/.config/systemd/user"
cp -a "$SRC/local-bin/." "$HOME_DIR/.local/bin/" 2>/dev/null || true
cp -a "$SRC/systemd-user/." "$HOME_DIR/.config/systemd/user/" 2>/dev/null || true
# riscrivi path riccardo → utente corrente
if [[ "$(basename "$HOME_DIR")" != "riccardo" ]]; then
  find "$HOME_DIR/.config/game-copy" "$HOME_DIR/.local/bin" "$HOME_DIR/.config/systemd/user" \
    -type f 2>/dev/null | while read -r f; do
      sed -i \
        -e "s|/var/home/riccardo|$HOME_DIR|g" \
        -e "s|/home/riccardo|/home/$(basename "$HOME_DIR")|g" \
        "$f" || true
    done
fi
chmod +x "$HOME_DIR/.local/bin/"* "$HOME_DIR/.config/game-copy/"*.py "$HOME_DIR/.config/game-copy/"*.sh 2>/dev/null || true

if [[ -d "$SRC/emulation-roms-windows" ]]; then
  mkdir -p "$HOME_DIR/Emulation/roms/windows"
  cp -a "$SRC/emulation-roms-windows/." "$HOME_DIR/Emulation/roms/windows/"
fi
if [[ -d "$SRC/emulation-storage-ryujinx" ]]; then
  mkdir -p "$HOME_DIR/Emulation/storage/ryujinx"
  rsync -a "$SRC/emulation-storage-ryujinx/" "$HOME_DIR/Emulation/storage/ryujinx/"
fi
if [[ -d "$SRC/steam-userdata" ]]; then
  mkdir -p "$HOME_DIR/.local/share/Steam/userdata"
  rsync -a "$SRC/steam-userdata/" "$HOME_DIR/.local/share/Steam/userdata/"
fi
if [[ -d "$SRC/compatdata-3041561035-config" ]]; then
  DST="$HOME_DIR/.local/share/Steam/steamapps/compatdata/3041561035/pfx/drive_c/users/steamuser/AppData/Local/ItTakesTwo/Saved/Config"
  mkdir -p "$DST"
  rsync -a "$SRC/compatdata-3041561035-config/" "$DST/"
fi

systemctl --user daemon-reload || true
systemctl --user enable --now copia-menu-bridge.service copia-progress.service 2>/dev/null || true
systemctl --user enable copia-menu-hook.service 2>/dev/null || true
echo
echo "Fatto. Ricarica Decky plugin Copia Giochi e, se serve, rimonta pi-streaming."
echo "Vedi README.txt per cosa NON è incluso (giochi)."
RESTORE
chmod +x "$OUT/restore-bazzite-backup.sh"

# tarball comodo
TAR="$OUT.tar.zst"
if command -v zstd >/dev/null; then
  tar -C "$(dirname "$OUT")" -I 'zstd -T0 -3' -cf "$TAR" "$(basename "$OUT")"
  echo "==> Archivio $TAR ($(du -h "$TAR" | awk '{print $1}'))"
else
  tar -C "$(dirname "$OUT")" -czf "${OUT}.tar.gz" "$(basename "$OUT")"
  echo "==> Archivio ${OUT}.tar.gz"
fi

echo
echo "Cartella: $OUT"
echo "Copia quella cartella (o il .tar.zst) sul nuovo PC e lancia restore-bazzite-backup.sh"
