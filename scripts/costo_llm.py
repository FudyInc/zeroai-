#!/usr/bin/env python3
"""Costo y tokens del LLM de pago, por día y del mes en curso (zero/consumo.py).

    python3 scripts/costo_llm.py [--dias N] [--cliente X]

Solo stdlib. Dato crudo: lo que el agente registró, sin juicios.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zero import consumo  # noqa: E402


def _linea(clave: str, f: dict) -> str:
    prom = f["costo_usd"] / f["llamadas"] if f["llamadas"] else 0.0
    return (f"{clave}  llamadas {f['llamadas']:>5}  costo US$ {f['costo_usd']:>9.4f}  "
            f"promedio US$ {prom:.4f}  entrada {f['input_tokens']}  "
            f"caché escrita {f['cache_creation_input_tokens']}  "
            f"caché leída {f['cache_read_input_tokens']}  salida {f['output_tokens']}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dias", type=int, default=30)
    ap.add_argument("--cliente", default=None)
    args = ap.parse_args()
    if not consumo.hay_registro():
        print("sin registro de consumo todavía")
        return 0
    datos = consumo.resumen(args.cliente, args.dias)
    for dia, f in datos["por_dia"].items():
        print(_linea(dia, f))
    mes = datetime.now(timezone.utc).strftime("%Y-%m")
    if mes in datos["por_mes"]:
        print("--")
        print(_linea("mes " + mes, datos["por_mes"][mes]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
