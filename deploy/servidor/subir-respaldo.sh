#!/usr/bin/env bash
# Sube los respaldos cifrados (RESPALDO_DESTINO) a un remoto de rclone.
# Lo llama zero-respaldo.service despues de respaldo_diario.py. El remoto es
# RESPALDO_RCLONE_REMOTO en el .env (p.ej. "onedrive:ZeroAI-respaldos"); sin el, no hace
# nada. Las credenciales del remoto se configuran a mano: `sudo -u zero rclone config`.
set -euo pipefail

REMOTO="${RESPALDO_RCLONE_REMOTO:-}"
ORIGEN="${RESPALDO_DESTINO:-}"

if [ -z "$REMOTO" ]; then
  echo "RESPALDO_RCLONE_REMOTO vacio: el respaldo queda solo en el servidor."
  exit 0
fi
if [ -z "$ORIGEN" ] || [ ! -d "$ORIGEN" ]; then
  echo "RESPALDO_DESTINO no existe: $ORIGEN" >&2
  exit 1
fi

# `copy` y no `sync`: borrar respaldos viejos en la nube es decision de una persona.
rclone copy "$ORIGEN" "$REMOTO" --log-level NOTICE
echo "respaldos subidos a $REMOTO"
