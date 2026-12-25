#!/usr/bin/env python3
"""Avisa AL INSTANTE de que una unidad de systemd falló. Lo dispara `OnFailure=`.

revisar-salud.py mira cada 30 min; esto es el evento, no el reloj: la unidad falla y el
aviso sale en el mismo segundo, con las últimas líneas de su journal.

    python3 scripts/aviso-falla.py zero-dashboard.service --usuario
    python3 scripts/aviso-falla.py zero-backend.service

Mismo canal que la salud (`zero.alerts`) y su antirrebote en disco: el mismo aviso de la
misma unidad no se repite antes de AVISO_FALLA_REPETIR_MINUTOS (zero/config.py). Sin IA y
solo stdlib. Nunca falla por no poder avisar: sale 0 aunque el canal no funcione.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zero._env import load_env      # noqa: E402
from zero.alerts import notify_owner  # noqa: E402
from zero.config import AVISO_FALLA_LINEAS_JOURNAL, AVISO_FALLA_REPETIR_MINUTOS  # noqa: E402

load_env()

MAX_LINEA = 160


def ultimas_lineas(unidad: str, usuario: bool, n: int = AVISO_FALLA_LINEAS_JOURNAL,
                   run=subprocess.run) -> list:
    """Últimas `n` líneas del journal de la unidad, recortadas. Si no se puede leer, lo dice
    en vez de callar: un aviso sin contexto sirve más que ningún aviso."""
    cmd = ["journalctl"] + (["--user"] if usuario else []) + \
        ["-u", unidad, "-n", str(n), "--no-pager", "-o", "cat"]
    try:
        r = run(cmd, capture_output=True, text=True, timeout=20)
    except Exception as e:      # noqa: BLE001
        return [f"(no se pudo leer el journal: {e})"]
    if r.returncode != 0:
        return [f"(no se pudo leer el journal: {(r.stderr or '').strip()[:120]})"]
    return [l.strip()[:MAX_LINEA] for l in r.stdout.splitlines() if l.strip()] or ["(journal vacío)"]


def armar_texto(unidad: str, lineas: list, usuario: bool) -> str:
    donde = "usuario" if usuario else "sistema"
    return (f"ASXUM: la unidad {unidad} ({donde}) falló.\nÚltimas líneas del journal:\n"
            + "\n".join("  " + l for l in lineas))


def main(argv=None, run=subprocess.run, notificar=notify_owner) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("unidad", help="unidad que falló, p.ej. zero-backend.service")
    ap.add_argument("--usuario", action="store_true", help="la unidad es de systemd --user")
    args = ap.parse_args(argv)

    texto = armar_texto(args.unidad, ultimas_lineas(args.unidad, args.usuario, run=run), args.usuario)
    print(texto)
    res = notificar(texto, kind=f"falla:{'user' if args.usuario else 'system'}:{args.unidad}",
                    throttle_minutes=AVISO_FALLA_REPETIR_MINUTOS)
    print("aviso →", res["status"], f"({res.get('reason')})" if res.get("reason") else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
