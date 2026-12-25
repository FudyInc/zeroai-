#!/usr/bin/env python3
"""Sube a la nube los leads que el CRM escribió en local durante una caída de Supabase.

Con Supabase caído, el CRM lee y escribe `crm-retenido.json` (zero/store.py). Al volver
la nube, `/api/health` avisa `crm_retenido_pendiente`: hay leads que solo existen en ese
archivo. Este script los fusiona con la tabla `crm_leads`.

    python3 scripts/fusionar_crm_retenido.py              # DRY-RUN: muestra, no escribe nada
    python3 scripts/fusionar_crm_retenido.py --aplicar    # sube a la nube y archiva el retenido
    python3 scripts/fusionar_crm_retenido.py --aplicar --si

REGLAS, lead por lead (identidad `client_id::key`):
  - Cliente en CRM_RETENIDO_CLIENTES_OMITIDOS (config.py): se omite.
  - No está en la nube: se sube tal cual.
  - Igual a su copia en crm.json (no cambió durante la caída): se omite.
  - Está en ambos y cambió: se parte de la nube; el historial es la unión sin duplicados
    ordenada por `ts`, y los demás campos se toman del lado con `updated` más reciente.

Al aplicar, `crm-retenido.json` se renombra a `crm-retenido.fusionado-<fecha>.json`
(no se borra). Códigos de salida: 0 ok · 1 error o cancelado.
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from zero.config import CRM_RETENIDO_CLIENTES_OMITIDOS  # noqa: E402


def _historial(a: List[Dict[str, Any]], b: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    visto, out = set(), []
    for h in list(a or []) + list(b or []):
        firma = json.dumps(h, sort_keys=True, ensure_ascii=False)
        if firma not in visto:
            visto.add(firma)
            out.append(h)
    return sorted(out, key=lambda h: str(h.get("ts") or ""))


def fusionar_lead(nube: Dict[str, Any], retenido: Dict[str, Any]) -> Dict[str, Any]:
    gana_retenido = str(retenido.get("updated") or "") > str(nube.get("updated") or "")
    base = dict(retenido if gana_retenido else nube)
    base["history"] = _historial(nube.get("history"), retenido.get("history"))
    return base


def plan(retenido: Dict[str, Dict[str, Any]], nube: Dict[str, Dict[str, Any]],
         base: Dict[str, Dict[str, Any]],
         omitidos=CRM_RETENIDO_CLIENTES_OMITIDOS) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[str]]]:
    """Devuelve (leads a subir, resumen por motivo). Función pura: no toca red ni disco."""
    subir: Dict[str, Dict[str, Any]] = {}
    resumen: Dict[str, List[str]] = {"nuevo": [], "fusionado": [], "omitido_cliente": [], "sin_cambios": []}
    for k, lead in sorted(retenido.items()):
        if lead.get("client_id") in omitidos:
            resumen["omitido_cliente"].append(k)
        elif k not in nube:
            subir[k] = lead
            resumen["nuevo"].append(k)
        elif base.get(k) == lead or nube[k] == lead:
            resumen["sin_cambios"].append(k)
        else:
            subir[k] = fusionar_lead(nube[k], lead)
            resumen["fusionado"].append(k)
    return subir, resumen


def _cargar_env() -> None:
    env = RAIZ / ".env"
    if not env.exists():
        return
    for linea in env.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#") and "=" in linea:
            k, v = linea.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--aplicar", action="store_true", help="sube a la nube (por defecto, dry-run)")
    ap.add_argument("--si", action="store_true", help="no pedir confirmación interactiva")
    ap.add_argument("--crm", default=str(RAIZ / "crm.json"))
    a = ap.parse_args(argv)

    _cargar_env()
    from zero.crm import CRM
    from zero.store import datos_en_pc, ruta_retenido
    if a.aplicar and datos_en_pc():
        # Archivar el retenido dejaría al panel leyendo el `crm.json` viejo.
        print("ZERO_DATOS=pc: crm-retenido.json es el CRM vigente y no se archiva ni se sube. "
              "No se tocó nada.", file=sys.stderr)
        return 1
    ruta = Path(ruta_retenido(a.crm))
    if not ruta.exists():
        print(f"No hay CRM retenido ({ruta}): nada que fusionar.")
        return 0
    from zero.crm_supabase import SupabaseCRM

    retenido = CRM(str(ruta)).leads
    base = CRM(a.crm).leads if Path(a.crm).exists() else {}
    nube_crm = SupabaseCRM()
    for c in sorted({l.get("client_id") for l in retenido.values()} - set(CRM_RETENIDO_CLIENTES_OMITIDOS)):
        nube_crm._ensure(c)
    subir, resumen = plan(retenido, nube_crm.leads, base)

    print(f"CRM retenido: {ruta}  ({len(retenido)} leads)")
    for motivo, claves in resumen.items():
        print(f"  {motivo:16s} {len(claves)}")
        if motivo in ("nuevo", "fusionado"):
            for k in claves:
                l = subir[k]
                print(f"      {k}  {l.get('name') or ''}  etapa={l.get('stage')}  updated={l.get('updated')}")
    if not a.aplicar:
        print("\nDRY-RUN: no se escribió nada. Para aplicar: --aplicar")
        return 0
    if not subir:
        print("Nada que subir.")
    else:
        if not a.si and input(f"\nSubir {len(subir)} leads a la nube? Escribe SI: ").strip() != "SI":
            print("Cancelado: no se escribió nada.")
            return 1
        nube_crm.leads = subir
        nube_crm.save()
        print(f"Subidos {len(subir)} leads a la nube.")
    destino = ruta.with_name(f"{ruta.stem}.fusionado-{datetime.now():%Y%m%d-%H%M}{ruta.suffix}")
    ruta.rename(destino)
    print(f"Retenido archivado en {destino.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
