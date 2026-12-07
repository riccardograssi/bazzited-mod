#!/usr/bin/env bash
# Remonta pi-streaming sull'IP LAN del Pi (senza Tailscale) e misura la velocità.
# Uso: sudo bash remount-pi-lan.sh [IP]
set -euo pipefail

SHARE_NAME="Streaming"
MOUNTPOINT="/var/mnt/pi-streaming"
CRED="${CRED:-/etc/samba/pi-streaming.cred}"
FSTAB="/etc/fstab"
LAN_PREFIX="${LAN_PREFIX:-192.168.0}"
TEST_REL="Download/Games"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Lancia con sudo" >&2
  exit 1
fi

pick_ip() {
  if [[ -n "${1:-}" ]]; then
    echo "$1"
    return
  fi
  # Preferisci host già in fstab se è LAN; altrimenti scansione /24
  echo "Cerco share //$LAN_PREFIX.*/$SHARE_NAME ..." >&2
  for i in $(seq 1 254); do
    ip="$LAN_PREFIX.$i"
    if timeout 0.2 bash -c "echo >/dev/tcp/$ip/445" 2>/dev/null; then
      if timeout 3 smbclient -L "//$ip" -A "$CRED" -m SMB3 2>/dev/null | grep -qi "$SHARE_NAME"; then
        echo "$ip"
        return
      fi
    fi
  done
  return 1
}

IP="$(pick_ip "${1:-}" || true)"
if [[ -z "${IP:-}" ]]; then
  echo "Pi/Samba non trovato su ${LAN_PREFIX}.0/24. Passa l'IP: sudo bash $0 192.168.0.XX" >&2
  exit 2
fi

echo "Uso //$IP/$SHARE_NAME → $MOUNTPOINT"

systemctl stop var-mnt-pi\\x2dstreaming.automount 2>/dev/null || true
systemctl stop var-mnt-pi\\x2dstreaming.mount 2>/dev/null || true
umount -l "$MOUNTPOINT" 2>/dev/null || true

OPTS="credentials=$CRED,uid=1000,gid=1000,file_mode=0664,dir_mode=0775,iocharset=utf8,vers=3.0,nofail,_netdev,x-systemd.automount,x-systemd.mount-timeout=30"
LINE="//$IP/$SHARE_NAME $MOUNTPOINT cifs $OPTS 0 0"

if grep -q "$MOUNTPOINT" "$FSTAB"; then
  cp -a "$FSTAB" "$FSTAB.bak-pi-streaming"
  # sostituisci riga del mountpoint
  awk -v line="$LINE" -v mp="$MOUNTPOINT" '
    $2 == mp { print line; next }
    { print }
  ' "$FSTAB" > "$FSTAB.tmp"
  mv "$FSTAB.tmp" "$FSTAB"
else
  echo "$LINE" >> "$FSTAB"
fi

systemctl daemon-reload
systemctl start var-mnt-pi\\x2dstreaming.automount 2>/dev/null || true
mkdir -p "$MOUNTPOINT"
mount "$MOUNTPOINT"

echo "Mount:"
findmnt -n "$MOUNTPOINT" || mount | grep pi-streaming

echo
echo "Speed test (64 MB da $TEST_REL se presente)..."
SRC="$(find "$MOUNTPOINT/$TEST_REL" -type f -size +64M 2>/dev/null | head -1 || true)"
if [[ -z "$SRC" ]]; then
  # fallback: leggi qualunque file grande sotto il mount
  SRC="$(find "$MOUNTPOINT" -type f -size +16M 2>/dev/null | head -1 || true)"
fi
if [[ -n "$SRC" ]]; then
  echo "file: $SRC"
  dd if="$SRC" of=/dev/null bs=4M count=16 status=progress 2>&1 | tail -5
else
  echo "Nessun file di test trovato; mount comunque ok."
fi

echo
echo "Fatto. Share su IP LAN $IP (niente Tailscale)."
