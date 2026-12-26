"""Tiny .env loader (stdlib) — so secrets live in a gitignored .env, set once.

Reads KEY=VALUE lines from the project's .env into os.environ, without clobbering
anything already set in the shell. No dependency on python-dotenv.
"""
from __future__ import annotations

import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path


def load_env(path: str | None = None) -> None:
    p = Path(path) if path else Path(__file__).resolve().parents[1] / ".env"
    if not p.exists():
        return
    for raw in p.read_text("utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if key and val:                      # ignore empty placeholders
            os.environ.setdefault(key, val)  # shell value wins if already set


_escritura = threading.Lock()


@contextmanager
def _exclusivo(p: Path):
    """Uno a la vez: entre hilos y entre procesos (el servidor y `scripts/poner-key.py`)."""
    import fcntl
    with _escritura, open(p.with_name(p.name + ".lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)     # se suelta al cerrar
        yield


def set_env(key: str, value: str, path: str | None = None) -> None:
    """Persist KEY=value into .env (update in place or append) and set it live.

    Un salto de línea en el valor agregaría otra variable al archivo: se rechaza. La
    escritura es atómica y de a una, porque ahora también la disparan los clientes."""
    value = str(value)
    if any(c in value for c in "\r\n\x00\x85\u2028\u2029\x0b\x0c\x1c\x1d\x1e"):
        raise ValueError(f"valor inválido para {key}: tiene saltos de línea")
    path = path or os.environ.get("ZERO_ENV_PATH")   # la suite escribe en un temporal
    p = (Path(path) if path else Path(__file__).resolve().parents[1] / ".env").resolve()
    with _exclusivo(p):
        lines = p.read_text("utf-8").splitlines() if p.exists() else []
        out, found = [], False
        for line in lines:
            if line.strip().split("=", 1)[0].strip() == key:
                out.append(f"{key}={value}")
                found = True
            else:
                out.append(line)
        if not found:
            out.append(f"{key}={value}")
        modo = p.stat().st_mode & 0o777 if p.exists() else 0o600
        fd, tmp = tempfile.mkstemp(prefix=p.name + ".", dir=p.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
        os.chmod(tmp, modo)
        os.replace(tmp, p)
        os.environ[key] = value
