#!/usr/bin/env bash
# Installa le custom bazzited-mod sull'utente corrente (Bazzite / Steam Deck).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
HOME_DIR="${HOME:?}"
# Su Bazzite $HOME è spesso /var/home/USER; alcuni path usano /home/USER
HOME_ALT="/home/$(basename "$HOME_DIR")"
USER_NAME="$(basename "$HOME_DIR")"

echo "==> console-mod/bazzite → $USER_NAME ($HOME_DIR)"

rewrite() {
  local src="$1" dest="$2"
  mkdir -p "$(dirname "$dest")"
  # Sostituisci path hard-coded dell'export con quelli dell'utente attuale
  sed \
    -e "s|/var/home/riccardo|${HOME_DIR}|g" \
    -e "s|/home/riccardo|${HOME_ALT}|g" \
    "$src" > "$dest"
}

# --- Decky plugin ---
PLUGIN_DST="${HOME_DIR}/homebrew/plugins/copia-giochi"
echo "==> Plugin Decky → $PLUGIN_DST"
mkdir -p "$PLUGIN_DST/dist"
cp -f "$ROOT/plugin/copia-giochi/plugin.json" "$PLUGIN_DST/"
cp -f "$ROOT/plugin/copia-giochi/main.py" "$PLUGIN_DST/"
cp -f "$ROOT/plugin/copia-giochi/dist/index.js" "$PLUGIN_DST/dist/"

# --- game-copy scripts ---
GC="${HOME_DIR}/.config/game-copy"
echo "==> Scripts → $GC"
mkdir -p "$GC"
for f in menu-bridge.py copia-progress.py copia-worker.py \
         spiritfarer-copy.py spiritfarer-pack.py; do
  if [[ -f "$ROOT/game-copy/$f" ]]; then
    rewrite "$ROOT/game-copy/$f" "$GC/$f"
    chmod +x "$GC/$f"
  fi
done

# --- local bin ---
BIN="${HOME_DIR}/.local/bin"
echo "==> Bin → $BIN"
mkdir -p "$BIN"
for f in copia-menu-hook.py copia-menu-hook.sh reload-menu.py passa-a-playnite.sh; do
  if [[ -f "$ROOT/local-bin/$f" ]]; then
    rewrite "$ROOT/local-bin/$f" "$BIN/$f"
    chmod +x "$BIN/$f"
  fi
done
# passwordless reboot helper for Decky "Passa a Playnite"
if [[ -f "$BIN/passa-a-playnite.sh" ]]; then
  SUDOERS_LINE="${USER_NAME} ALL=(root) NOPASSWD: ${BIN}/passa-a-playnite.sh, /usr/sbin/efibootmgr, /usr/bin/systemctl reboot"
  echo "==> sudoers tip (install manually if needed):"
  echo "    $SUDOERS_LINE"
fi

# --- systemd user units ---
UNIT_DST="${HOME_DIR}/.config/systemd/user"
echo "==> systemd user → $UNIT_DST"
mkdir -p "$UNIT_DST"
for u in copia-menu-bridge.service copia-menu-hook.service copia-progress.service; do
  rewrite "$ROOT/systemd-user/$u" "$UNIT_DST/$u"
done

systemctl --user daemon-reload
systemctl --user enable --now copia-menu-bridge.service copia-progress.service
systemctl --user enable copia-menu-hook.service
# avvia hook una volta (non è Restart=always)
systemctl --user start copia-menu-hook.service || true

# --- SRM Windows parser (merge se esiste userConfigurations) ---
SRM_USER="${HOME_DIR}/.config/steam-rom-manager/userConfigurations.json"
SRM_PARSER="$ROOT/srm/windows-proton.json"
if [[ -f "$SRM_USER" ]] && command -v python3 >/dev/null; then
  echo "==> Merge parser Windows - Proton in SRM"
  python3 - "$SRM_USER" "$SRM_PARSER" <<'PY'
import json, sys
from pathlib import Path
user_path = Path(sys.argv[1])
parser = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
data = json.loads(user_path.read_text(encoding="utf-8"))
# userConfigurations può essere lista o dict a seconda della versione
title = parser.get("parserType") or parser.get("configTitle") or "Windows - Proton"
def is_windows(p):
    t = (p.get("configTitle") or p.get("parserType") or "")
    return "Windows" in t and "Proton" in t
if isinstance(data, list):
    data = [p for p in data if not is_windows(p)]
    data.append(parser)
elif isinstance(data, dict):
    # alcune build usano chiave per titolo
    keys = [k for k, v in data.items() if isinstance(v, dict) and is_windows(v)]
    for k in keys:
        del data[k]
    key = parser.get("configTitle") or "Windows - Proton"
    data[key] = parser
else:
    print("Formato userConfigurations sconosciuto, salto merge", file=sys.stderr)
    sys.exit(0)
user_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("OK:", user_path)
PY
else
  echo "==> SRM non trovato: copia manuale di srm/windows-proton.json in Steam ROM Manager"
fi

echo
echo "Fatto."
echo "  - Decky: ricarica il plugin Copia Giochi"
echo "  - Gestisci → Copia su SSD"
echo "  - Menu → sotto Libreria → Aggiorna libreria"
echo "  - Se il menu non appare: systemctl --user restart copia-menu-bridge copia-progress"
