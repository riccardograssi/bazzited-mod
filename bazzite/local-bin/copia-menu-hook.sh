#!/bin/bash
for _ in $(seq 1 40); do
  if python3 /var/home/riccardo/.local/bin/copia-menu-hook.py; then
    exit 0
  fi
  sleep 3
done
exit 1
