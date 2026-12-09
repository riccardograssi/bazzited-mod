#!/usr/bin/env bash
# One-shot reboot into Windows Boot Manager (Playnite).
set -euo pipefail
if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: passa-a-playnite.sh"
  exit 0
fi
LOG=/tmp/passa-a-playnite.log
{
  date -Is
  if command -v efibootmgr >/dev/null; then
    efibootmgr -n 0000 || efibootmgr -n 0 || true
    efibootmgr | head -5 || true
  fi
  sync
  systemctl reboot
} >>"$LOG" 2>&1