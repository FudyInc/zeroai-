#!/usr/bin/env python3
"""Vincula un correo de Google a un usuario local: podrá entrar al dashboard con Google
aunque Supabase esté caído, con el rol y los clientes de ese usuario.

    python3 scripts/vincular-google.py diego correo@gmail.com
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zero import auth   # noqa: E402
from zero._env import load_env   # noqa: E402


def main(argv) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 1
    load_env()
    try:
        auth.link_google_email(argv[0], argv[1])
    except ValueError as exc:
        print(f"Error: {exc}")
        return 1
    print(f"Listo: {argv[1]} entra con Google como {argv[0]!r}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
