#!/usr/bin/env python3
"""Vista previa: cuántas entradas ya guardadas en Atención calzan con el filtro de vacíos.

Solo lectura. Lee un archivo JSON con la forma de `state.json` y cuenta; no abre el almacén,
no guarda y no cambia ninguna entrada. Por defecto muestra solo números, sin textos de
clientes. Los pedidos se cuentan aparte: el filtro nunca los toca.

Uso:
    python3 scripts/vista_previa_huecos.py --estado copia-de-state.json --cliente acme
    python3 scripts/vista_previa_huecos.py --estado copia-de-state.json --cliente acme --textos
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from zero.memory import _gap_es_ruido, _gap_key, gap_no_es_vacio  # noqa: E402


def _turno_agente_previo(cliente: Dict[str, Any], item: Dict[str, Any]) -> str:
    """Lo último que dijo el agente antes de ese mensaje, si el historial lo conserva."""
    turnos = (cliente.get("conversations") or {}).get(str(item.get("lead_key") or "").lower()) or []
    clave = _gap_key(item.get("pregunta") or "")
    for i in range(len(turnos) - 1, -1, -1):
        if turnos[i].get("role") == "lead" and _gap_key(turnos[i].get("text") or "") == clave:
            return next((str(t.get("text") or "") for t in reversed(turnos[:i])
                         if t.get("role") == "agent"), "")
    return ""


def revisar(cliente: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Cada entrada abierta con el motivo por el que calza ("" si se registraría igual)."""
    salida = []
    for clave, item in (cliente.get("knowledge_gaps") or {}).items():
        if not item or item.get("estado", "abierta") != "abierta":
            continue
        pregunta = str(item.get("pregunta") or "")
        motivo = ("cortesía o fragmento (filtro anterior)" if _gap_es_ruido(clave) else
                  gap_no_es_vacio(pregunta, _turno_agente_previo(cliente, item)))
        salida.append({"pregunta": pregunta, "motivo": motivo,
                       "pedido": item.get("tipo") == "pedido"})
    return salida


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--estado", required=True, help="archivo JSON con la forma de state.json")
    parser.add_argument("--cliente", required=True)
    parser.add_argument("--textos", action="store_true", help="muestra también cada mensaje")
    args = parser.parse_args(argv)
    try:
        with open(args.estado, encoding="utf-8") as archivo:
            cliente = json.load(archivo)["clients"][args.cliente]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"No se pudo leer el cliente {args.cliente!r}: {exc!r}", file=sys.stderr)
        return 1

    filas = revisar(cliente)
    preguntas = [f for f in filas if not f["pedido"]]
    pedidos = [f for f in filas if f["pedido"]]
    caen = [f for f in preguntas if f["motivo"]]
    print(f"Entradas abiertas: {len(filas)} ({len(preguntas)} preguntas, {len(pedidos)} pedidos)")
    print(f"Preguntas que calzan con el filtro: {len(caen)}")
    for motivo, n in Counter(f["motivo"] for f in caen).most_common():
        print(f"  {n:4}  {motivo}")
    print(f"Pedidos con un texto parecido (se conservan siempre): "
          f"{sum(1 for f in pedidos if f['motivo'])}")
    if args.textos:
        for f in caen:
            print(f"  [{f['motivo']}] {f['pregunta']!r}")
    print("Es un máximo: si el agente no pudo responder, un mensaje así se registra igual.")
    print("Solo lectura: no se modificó nada. Un caso abierto puede ser de un cliente que aún espera.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
