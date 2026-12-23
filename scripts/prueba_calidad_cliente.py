#!/usr/bin/env python3
"""Prueba de calidad de un cliente real antes de pasarlo a modo automático.

Genera preguntas desde SU catálogo, stock y FAQ (`zero/prueba_calidad.py`), se las hace al
agente general de WhatsApp con el motor de producción y evalúa cada respuesta por reglas.
Escribe el informe (md + json con fecha) y `prueba-calidad-<cliente>.json`, que lee el
ítem `prueba_calidad` del checklist de onboarding. La evaluación no es un juez de calidad:
`ok` = una regla verificable pasó; lo demás queda `revisar` para una persona.

Mismo aislamiento que `ensayo_onboarding.py`: memoria temporal con una COPIA de los datos
del cliente (el state.json real solo se lee), sin Supabase, solo `Zero.converse_result`
(arma la respuesta, no la envía), barreras de red, topes de llamadas y de gasto
(`ENSAYO_MAX_LLAMADAS` / `ENSAYO_TOPE_USD`) y consumo en un JSONL temporal.

Uso:
    python3 scripts/prueba_calidad_cliente.py --cliente <id>   # CUESTA saldo de Anthropic
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from zero import prueba_calidad as pc  # noqa: E402
from zero import config  # noqa: E402


def _cargar_ensayo():
    spec = importlib.util.spec_from_file_location(
        "ensayo_onboarding", REPO / "scripts" / "ensayo_onboarding.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def copiar_cliente(origen: Any, destino: Any, cliente: str) -> None:
    """Copia a `destino` solo lo que define cómo responde el agente (ficha, precios, perfil, reglas)."""
    ficha = origen.clients.get(cliente)
    if not ficha:
        raise SystemExit(f"el cliente {cliente!r} no existe en el estado leído")
    destino.register_client(cliente, ficha.get("tier") or "STARTER")
    for campo in ("knowledge", "pricing", "agent_profile", "reglas"):
        if campo in ficha:
            destino.clients[cliente][campo] = copy.deepcopy(ficha[campo])


def leer_memoria_real(estado: Optional[str]) -> Any:
    """La memoria del cliente tal como la lee producción, SOLO lectura (nunca se llama a `save()`).
    Con Supabase configurado, el estado vive en la nube: `SupabaseMemory(fresh=True)` solo
    descarga (su constructor no escribe; el marcador de estado retenido lo pone `make_memory`,
    que acá no se usa). Si la nube falla o el estado está retenido en local, se aborta en vez
    de probar con datos viejos. `estado` fuerza ese archivo local."""
    from zero import estado_retenido, store
    from zero.memory import SessionMemory

    if estado:
        return SessionMemory(estado)
    if not store._supabase_on():
        return SessionMemory(str(REPO / "state.json"))
    if estado_retenido.activo():
        raise SystemExit("el estado de producción está retenido en local hasta reconciliar: "
                         "pasa --estado <archivo> para probar con ese archivo")
    from zero.memory_supabase import SupabaseMemory
    try:
        return SupabaseMemory(fresh=True)
    except Exception as exc:    # noqa: BLE001 — se informa, no se esconde
        raise SystemExit(f"no pude leer el estado de la nube ({exc}); usa --estado <archivo>")


def correr_prueba(cliente: str, estado: Optional[str], env: str) -> Dict[str, Any]:
    """Corre las preguntas contra el agente real del cliente. Gasta saldo: no la llames desde tests."""
    from zero._env import load_env
    from zero.client_data import client_data, effective_cargo, effective_quote_mode
    from zero.config import ENSAYO_MAX_LLAMADAS, ENSAYO_TOPE_USD

    ensayo = _cargar_ensayo()
    load_env(env)
    import api  # noqa: F401  (su load_env repone claves: se importa ANTES de leer la nube y de apagarla)
    real = leer_memoria_real(estado)
    ensayo.cortar_supabase()                           # desde aquí nada escribe en la nube

    with tempfile.TemporaryDirectory(prefix="prueba-calidad-") as d:
        tmp = Path(d)
        salidas, restaurar = ensayo._cargar_arnes().aislar(tmp, "https://api.anthropic.com", "")
        try:
            zero, memoria, backend, _, consumo_ruta, avisos = ensayo.construir_agente(tmp, cliente)
            copiar_cliente(real, memoria, cliente)
            datos = client_data(memoria, cliente)
            modo = effective_quote_mode(cliente, memoria.get_client_agent_profile(cliente))
            cargo = effective_cargo(cliente, memoria.get_client_agent_profile(cliente))
            casos = pc.generar_preguntas(datos, cargo)
            catalogo, ficha = pc.catalogo_filas(datos), datos.knowledge()

            estado_run = {"llamadas": 0, "avisos": avisos}
            complete = backend.complete

            def medido(*a, **kw):
                gastado = sum(f.get("costo_usd") or 0.0 for f in ensayo._filas_consumo(consumo_ruta))
                if estado_run["llamadas"] >= ENSAYO_MAX_LLAMADAS:
                    raise ensayo.EnsayoAbortado(f"tope de {ENSAYO_MAX_LLAMADAS} llamadas")
                if gastado > ENSAYO_TOPE_USD:
                    raise ensayo.EnsayoAbortado(f"tope de gasto US$ {ENSAYO_TOPE_USD} (van {gastado:.4f})")
                estado_run["llamadas"] += 1
                return complete(*a, **kw)
            backend.complete = medido

            resultados: List[Dict[str, Any]] = []
            abortado = ""
            try:
                for caso in casos:
                    fila = ensayo.preguntar(zero, cliente, backend, consumo_ruta, caso["texto"], [],
                                            caso, catalogo, ficha, estado_run)
                    if not fila["error"]:     # con error, `preguntar` ya dejó «revisar»
                        fila["evaluacion"] = pc.evaluar(
                            caso, {"reply": fila["respuesta"], "intent": fila["intent"],
                                   "quote": fila["quote"]}, catalogo, ficha, modo)
                    resultados.append({"id": caso["id"], "tipo": caso["tipo"], **fila})
                    print(f'{caso["id"]} {caso["tipo"]} {fila["evaluacion"]["veredicto"]} {fila["costo_usd"]}',
                          flush=True)
            except ensayo.EnsayoAbortado as exc:
                abortado = str(exc)
            todas = ensayo._filas_consumo(consumo_ruta)
            resumen = pc.resumir(resultados)
            completa = not abortado and len(resultados) == len(casos)
            if not completa:
                resumen["aprobada"] = False       # una prueba cortada no aprueba a nadie
            return {
                "completa": completa,
                "cliente": cliente, "quote_mode": modo, "resumen": resumen,
                "preguntas_generadas": len(casos), "resultados": resultados, "abortado": abortado,
                "llamadas": estado_run["llamadas"],
                "costo_total_usd": round(sum(f.get("costo_usd") or 0.0 for f in todas), 6),
                "modelo": todas[0]["model"] if todas else None,
                "avisos_al_dueno_bloqueados": avisos, "red_bloqueada": list(salidas["red"]),
            }
        finally:
            restaurar()


def informe(datos: Dict[str, Any], fecha: str) -> str:
    r = datos["resumen"]
    out = [f"# Prueba de calidad — {datos['cliente']} — {fecha}", "",
           f"Motor: {datos.get('modelo') or 'sin medir'} · modo de cotización: **{datos['quote_mode']}**", "",
           f"- Correctas (`ok`): **{r['ok']} de {r['total']}** · umbral {r['umbral']:.0%} · "
           f"**{'APROBADA' if r['aprobada'] else 'NO aprobada'}**",
           f"- Preguntas generadas: {datos['preguntas_generadas']} · llamadas: {datos['llamadas']} · "
           f"costo US$ {datos['costo_total_usd']:.4f}"]
    if not datos.get("completa"):
        out.append(f"- **INCOMPLETA** ({datos.get('abortado') or 'interrumpida'}): "
                   "no reemplaza el último resultado completo")
    out += ["", "`ok` solo significa que una regla verificable pasó. No es un juicio de calidad: "
            "lee las marcadas `revisar`.", ""]
    for x in datos["resultados"]:
        v = x["evaluacion"]
        out += [f"### {x['id']} · {x['tipo']} · **{v['veredicto']}**", "",
                f"**Cliente:** {x['pregunta']}", "",
                f"**Agente** (intent `{x['intent']}`, {x['segundos']} s, US$ {x['costo_usd']:.4f}):", "",
                "> " + (x["respuesta"].replace("\n", "\n> ") or "(vacía)"), ""]
        if v["motivos"]:
            out += ["Motivos: " + "; ".join(v["motivos"]), ""]
    return "\n".join(out)


def guardar(datos: Dict[str, Any], destino: Path, fecha: str) -> Path:
    """Informe md + json con fecha, y el «último resultado» que lee el checklist."""
    destino.mkdir(parents=True, exist_ok=True)
    crudo = json.dumps(datos, ensure_ascii=False, indent=1)
    sufijo = "" if datos.get("completa") else "-incompleta"
    base = destino / f"{fecha}-prueba-calidad-{datos['cliente']}{sufijo}"
    base.with_suffix(".json").write_text(crudo, encoding="utf-8")
    base.with_suffix(".md").write_text(informe(datos, fecha), encoding="utf-8")
    if datos.get("completa"):     # una prueba cortada no pisa el último resultado completo
        pc.ruta_resultado(datos["cliente"], destino).write_text(crudo, encoding="utf-8")
    return base


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cliente", required=True)
    ap.add_argument("--fecha", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--salida", default=str(REPO / config.PRUEBA_CALIDAD_DIR))
    ap.add_argument("--estado", default=None,
                    help="forzar este state.json local (solo lectura); por defecto, el estado de producción")
    ap.add_argument("--env", default="/home/diego/zeroai/.env", help="solo lectura (API key)")
    args = ap.parse_args(argv)
    datos = correr_prueba(args.cliente, args.estado, args.env)
    base = guardar(datos, Path(args.salida), args.fecha)
    r = datos["resumen"]
    aviso = "" if datos["completa"] else f" · INCOMPLETA ({datos['abortado'] or 'interrumpida'}): no reemplaza el último resultado"
    print(f"{r['ok']} de {r['total']} correctas, umbral {r['umbral']:.0%}{aviso} · escrito: {base}.md y .json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
