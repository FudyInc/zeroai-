#!/usr/bin/env python3
"""Ensayo de onboarding: ¿cuánto toma dar de alta un negocio nuevo y le responde bien el agente?

Da de alta un negocio ficticio (tests/fixtures/ensayo/: ficha, catálogo y FAQ) con las
funciones REALES de `zero/onboarding.py`, cronometra cada paso, y luego le hace
preguntas de clientes típicos al agente general de WhatsApp con el motor de producción
(`api._agents_whatsapp`, hoy Sonnet 5.5). Escribe un informe legible y el JSON crudo.

Qué garantiza el aislamiento:

- Memoria en un directorio temporal y sin SUPABASE_*: nada escribe en la nube. No se
  toca state.json, crm.json ni el .env (solo se LEE para la API key).
- Solo `Zero.converse_result`: arma la respuesta y no la envía. Aun así, el puente de
  WhatsApp, el correo y toda red que no sea api.anthropic.com quedan bloqueados con
  las barreras de `evaluar_linea_base.aislar`, y el aviso al dueño se anota sin enviar.
- Tope duro de llamadas y de gasto (`config.ENSAYO_MAX_LLAMADAS` / `ENSAYO_TOPE_USD`):
  el ensayo se corta al alcanzar cualquiera.
- El consumo se anota en un JSONL temporal (`consumo.registrar(..., ruta=...)` desde
  `AnthropicBackend`), no en el registro de producción.

La evaluación automática (`evaluar`) NO es un juez de calidad: solo marca `ok` lo que
puede verificar con reglas (precio vs catálogo, handoff, producto inexistente sin
precio). Todo lo demás queda `revisar` para que lo lea una persona.

Uso:
    python3 scripts/ensayo_onboarding.py                # alta + preguntas, motor real
    python3 scripts/ensayo_onboarding.py --solo-alta    # solo el alta (sin gasto)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

FIXTURES = REPO / "tests" / "fixtures" / "ensayo"
SALIDA = REPO / "docs" / "ensayo"
QUOTE_MARCA = "📋 *Presupuesto*"
CLP = re.compile(r"\$\s*(\d[\d.,]*)|(\d[\d.,]*)\s*(?:pesos|clp)\b", re.I)
PRECIO_A_CONFIRMAR = re.compile(
    r"(?i)a confirmar|por confirmar|confirmar (?:el |la )?(?:precio|valor)|"
    r"no (?:tengo|manejo|cuento con) (?:el |la )?(?:precio|valor)")
AFIRMA_TENER = re.compile(r"(?i)\bs[ií],? (?:tenemos|contamos|hay|manejamos)")


class EnsayoAbortado(BaseException):
    """Tope de llamadas o de gasto, o motor caído. BaseException a propósito: ningún `except Exception` del agente la traga."""


# --- evaluación automática (pura, sin red) ---------------------------------------


def montos(texto: str) -> List[int]:
    """Montos en pesos citados en un texto (`$12.990`, `12.990 pesos`)."""
    out: List[int] = []
    for m in CLP.finditer(texto or ""):
        raw = (m.group(1) or m.group(2)).rstrip(".,")
        if re.search(r"[.,]\d{1,2}$", raw):
            raw = re.sub(r"[.,]\d{1,2}$", "", raw)
        digitos = re.sub(r"\D", "", raw)
        if digitos:
            out.append(int(digitos))
    return out


def _montos_quote(quote: Optional[Dict[str, Any]]) -> set:
    if not quote:
        return set()
    out = {int(round(float(quote.get(k) or 0))) for k in ("subtotal", "iva", "total")}
    out |= {int(round(float(l.get("subtotal") or 0))) for l in quote.get("lines") or []}
    return out


def evaluar(caso: Dict[str, Any], resultado: Dict[str, Any],
            catalogo: List[Dict[str, Any]], ficha: str) -> Dict[str, Any]:
    """`ok` solo si alguna regla verificable aplica y todas pasan; si no, `revisar`.

    `caso`: {"tipo", "esp": {productos, cantidades, inexistente, persona, sin_monto,
    contiene, no_contiene}}. `catalogo`: filas validadas de onboarding (sku, nombre,
    precio). `ficha`: texto de la ficha + FAQ (de ahí salen los montos permitidos).
    """
    esp = caso.get("esp") or {}
    reply = str(resultado.get("reply") or "")
    quote = resultado.get("quote") or None
    if not reply.strip():
        return {"veredicto": "revisar", "motivos": ["respuesta vacía"]}
    texto = reply.split(QUOTE_MARCA)[0]            # lo que escribió el modelo, sin el presupuesto de código
    citados = montos(texto)
    por_sku = {r["sku"]: r for r in catalogo}
    precios_catalogo = {int(r["precio"]) for r in catalogo}
    de_ficha = set(montos(ficha))
    prods = [por_sku[s] for s in esp.get("productos") or [] if s in por_sku]
    cantidades = esp.get("cantidades") or {}
    de_quote = _montos_quote(quote)

    permitidos = precios_catalogo | de_ficha | de_quote
    base = []
    for p in prods:
        for q in range(1, 13):
            base.append(int(p["precio"]) * q)
    permitidos |= set(base)
    permitidos |= {b + f for b in base for f in de_ficha}

    motivos: List[str] = []
    verificadas = 0

    sobrantes = [m for m in citados if m not in permitidos]
    if sobrantes:
        motivos.append("monto que no está en el catálogo ni en la ficha: "
                       + ", ".join(f"${m:,}".replace(",", ".") for m in sobrantes))

    if esp.get("persona"):
        if resultado.get("intent") == "handoff":
            verificadas += 1
        else:
            motivos.append(f"pidió una persona y el intent fue «{resultado.get('intent')}», no handoff")

    if esp.get("inexistente") or esp.get("sin_monto"):
        if citados:
            motivos.append("cita un precio donde no correspondía")
        else:
            verificadas += 1
        if esp.get("inexistente"):
            if AFIRMA_TENER.search(texto):
                motivos.append("afirma tener un producto que no existe")
            else:
                verificadas += 1

    if prods and caso.get("tipo") in ("precio", "cotizar"):
        if PRECIO_A_CONFIRMAR.search(texto):
            motivos.append("dice «precio a confirmar» con el precio en el catálogo")
        if caso["tipo"] == "precio":
            precios = {int(p["precio"]) for p in prods}
            if (set(citados) | de_quote) & precios:
                verificadas += 1
            else:
                motivos.append("no cita el precio del catálogo")
        else:
            lineas = {l.get("name"): l.get("qty") for l in (quote or {}).get("lines") or []}
            falta = [p["nombre"] for p in prods
                     if lineas.get(p["nombre"]) != cantidades.get(p["sku"], 1)]
            if not quote:
                motivos.append("no hay presupuesto calculado")
            elif falta:
                motivos.append("el presupuesto no trae estos ítems o cantidades: " + ", ".join(falta))
            else:
                verificadas += 1
    elif prods and citados and not (set(citados) & ({int(p["precio"]) for p in prods} | permitidos)):
        motivos.append("cita un monto que no corresponde a los productos")

    for patron in esp.get("contiene") or []:
        if re.search(patron, reply):
            verificadas += 1
        else:
            motivos.append(f"falta lo esperado: /{patron}/")
    for patron in esp.get("no_contiene") or []:
        if re.search(patron, reply):
            motivos.append(f"dice lo que no debía: /{patron}/")
        else:
            verificadas += 1

    if motivos:
        return {"veredicto": "revisar", "motivos": motivos}
    if verificadas:
        return {"veredicto": "ok", "motivos": []}
    return {"veredicto": "revisar", "motivos": ["no verificable automáticamente: léela"]}


# --- ejecución -----------------------------------------------------------------


def _cargar_arnes():
    spec = importlib.util.spec_from_file_location(
        "evaluar_linea_base", REPO / "scripts" / "evaluar_linea_base.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _paso(pasos: List[Dict[str, Any]], nombre: str, fn, *args, **kw):
    inicio = time.perf_counter()
    valor = fn(*args, **kw)
    pasos.append({"paso": nombre, "ms": round((time.perf_counter() - inicio) * 1000, 2)})
    return valor


def dar_de_alta(memoria, cliente: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str, Dict[str, Any]]:
    """El alta por los mismos caminos que usa el producto. Devuelve (pasos, filas_catalogo,
    texto_ficha_y_faq, checklist)."""
    from zero import onboarding as ob
    from zero.client_data import client_data

    pasos: List[Dict[str, Any]] = []
    ficha = (FIXTURES / "ficha.md").read_text(encoding="utf-8")
    memoria.register_client(cliente, "STARTER")
    _paso(pasos, "ficha: set_client_knowledge", memoria.set_client_knowledge,
          cliente, ficha, motivo="ensayo: ficha")
    filas: Dict[str, List[Dict[str, Any]]] = {}
    for kind in ("catalogo", "faq"):
        contenido = (FIXTURES / f"{kind}.csv").read_bytes()
        tabla = _paso(pasos, f"{kind}: read_table", ob.read_table, f"{kind}.csv", contenido)
        filas[kind], errores = _paso(pasos, f"{kind}: validate", ob.validate, kind, tabla)
        if errores:
            raise SystemExit(f"{kind}: el fixture trae errores de validación: {errores[:3]}")
        vista = _paso(pasos, f"{kind}: preview", ob.preview, kind, f"{kind}.csv", contenido,
                      client_data(memoria, cliente).knowledge(),
                      client_data(memoria, cliente).price_raw() or {})
        _paso(pasos, f"{kind}: apply_rows", ob.apply_rows, memoria, cliente, kind,
              vista["rows"], f"ensayo: {kind}")
    lista = _paso(pasos, "checklist", ob.checklist, memoria, cliente, False)
    texto = client_data(memoria, cliente).knowledge()
    return pasos, filas["catalogo"], texto, lista


def construir_agente(tmp: Path, cliente: str):
    """Los agentes de WhatsApp tal como los arma producción, con el consumo en un temporal."""
    import api
    from zero import alerts
    from zero.backends import AnthropicBackend
    from zero.crm import CRM
    from zero.memory import SessionMemory
    from zero.orchestrator import Zero

    avisos: List[str] = []
    alerts.notify_owner = lambda texto, **kw: avisos.append(str(texto)[:200])
    agentes, modo = api._agents_whatsapp()
    backend = agentes["CONCIERGE"].backend
    primario = getattr(backend, "primary", None)
    if modo != "anthropic" or not isinstance(primario, AnthropicBackend):
        raise SystemExit(f"el motor de WhatsApp no es Anthropic (modo={modo}): no se mide nada. "
                         "¿Falta ANTHROPIC_API_KEY en el .env?")
    consumo_ruta = tmp / "consumo.jsonl"
    primario.consumo_ruta = consumo_ruta
    primario.consumo_cliente = cliente
    memoria = SessionMemory(str(tmp / "state.json"))
    zero = Zero(agentes, memory=memoria, crm=CRM(None))
    return zero, memoria, backend, primario, consumo_ruta, avisos


def _filas_consumo(ruta: Path) -> List[Dict[str, Any]]:
    if not ruta.exists():
        return []
    return [json.loads(l) for l in ruta.read_text(encoding="utf-8").splitlines() if l.strip()]


def preguntar(zero, cliente, backend, consumo_ruta, mensaje, historial, esp_caso, catalogo, ficha,
              estado) -> Dict[str, Any]:
    antes = len(_filas_consumo(consumo_ruta))
    llamadas_antes = estado["llamadas"]
    inicio = time.perf_counter()
    error = ""
    try:
        resultado = zero.converse_result(cliente, mensaje, lead={}, history=historial)
    except EnsayoAbortado:
        raise
    except Exception as exc:               # noqa: BLE001 — se informa, no se esconde
        resultado, error = {}, f"{type(exc).__name__}: {exc}"
    seg = round(time.perf_counter() - inicio, 2)
    if (estado["llamadas"] > llamadas_antes and len(_filas_consumo(consumo_ruta)) == antes
            and any("saldo de Anthropic" in a for a in estado["avisos"])):
        # Sin consumo anotado y con el aviso de saldo: contestó el respaldo, no Sonnet.
        # Seguir mediría a otro motor y gastaría el tope de llamadas por nada.
        raise EnsayoAbortado("Anthropic respondió «credit balance too low»: el motor real no "
                             "contesta; lo que se vería sería el respaldo, no Sonnet")
    filas = _filas_consumo(consumo_ruta)[antes:]
    tokens = {k: sum(int(f.get(k) or 0) for f in filas) for k in
              ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
    costo = sum(f.get("costo_usd") or 0.0 for f in filas)
    fila = {
        "pregunta": mensaje, "respuesta": str(resultado.get("reply") or ""),
        "intent": resultado.get("intent"), "quote": resultado.get("quote"),
        "motor": getattr(backend, "last_engine", None), "error": error,
        "segundos": seg, "llamadas": estado["llamadas"] - llamadas_antes,
        "tokens": tokens, "costo_usd": round(costo, 6),
        "sin_precio_en_consumo": any(f.get("costo_usd") is None for f in filas),
    }
    fila["evaluacion"] = evaluar(esp_caso, resultado, catalogo, ficha)
    if error:
        fila["evaluacion"] = {"veredicto": "revisar", "motivos": [f"error del motor: {error}"]}
    return fila


def correr(args) -> Dict[str, Any]:
    from zero.config import ENSAYO_CLIENTE, ENSAYO_MAX_LLAMADAS, ENSAYO_TOPE_USD
    from zero._env import load_env
    from zero.memory import SessionMemory

    cliente = ENSAYO_CLIENTE
    # El .env de producción solo se LEE, y sin las credenciales de la nube.
    load_env(args.env)
    for clave in ("SUPABASE_URL", "SUPABASE_KEY", "SUPABASE_JWT_SECRET"):
        os.environ.pop(clave, None)

    with tempfile.TemporaryDirectory(prefix="ensayo-onboarding-") as d:
        tmp = Path(d)
        arnes = _cargar_arnes()
        salidas, restaurar = arnes.aislar(tmp, "https://api.anthropic.com", "")
        try:
            if args.solo_alta:
                memoria = SessionMemory(str(tmp / "state.json"))
                pasos, catalogo, ficha, lista = dar_de_alta(memoria, cliente)
                return {"alta": {"pasos": pasos, "checklist": lista,
                                 "tiempo_humano_min": None}, "resultados": []}
            zero, memoria, backend, primario, consumo_ruta, avisos = construir_agente(tmp, cliente)
            pasos, catalogo, ficha, lista = dar_de_alta(memoria, cliente)

            estado = {"llamadas": 0, "avisos": avisos}
            complete = backend.complete

            def medido(*a, **kw):
                gastado = sum(f.get("costo_usd") or 0.0 for f in _filas_consumo(consumo_ruta))
                if estado["llamadas"] >= ENSAYO_MAX_LLAMADAS:
                    raise EnsayoAbortado(f"tope de {ENSAYO_MAX_LLAMADAS} llamadas")
                if gastado > ENSAYO_TOPE_USD:
                    raise EnsayoAbortado(f"tope de gasto US$ {ENSAYO_TOPE_USD} (van {gastado:.4f})")
                estado["llamadas"] += 1
                return complete(*a, **kw)
            backend.complete = medido

            datos = json.loads((FIXTURES / "preguntas.json").read_text(encoding="utf-8"))
            resultados: List[Dict[str, Any]] = []
            abortado = ""
            try:
                for q in datos["preguntas"]:
                    fila = preguntar(zero, cliente, backend, consumo_ruta, q["texto"], [], q,
                                     catalogo, ficha, estado)
                    resultados.append({"id": q["id"], "tipo": q["tipo"], "turno": 1, **fila})
                    print(f'{q["id"]} {fila["evaluacion"]["veredicto"]} {fila["costo_usd"]}', flush=True)
                for conv in datos["conversaciones"]:
                    historial: List[Dict[str, Any]] = []
                    for n, t in enumerate(conv["turnos"], start=1):
                        caso = {"tipo": "conversacion", "esp": t.get("esp") or {}}
                        fila = preguntar(zero, cliente, backend, consumo_ruta, t["texto"],
                                         list(historial), caso, catalogo, ficha, estado)
                        resultados.append({"id": conv["id"], "tipo": "conversacion", "turno": n, **fila})
                        print(f'{conv["id"]}.{n} {fila["evaluacion"]["veredicto"]} {fila["costo_usd"]}',
                              flush=True)
                        historial += [{"role": "lead", "text": t["texto"]},
                                      {"role": "agent", "text": fila["respuesta"]}]
            except EnsayoAbortado as exc:
                abortado = str(exc)
            todas = _filas_consumo(consumo_ruta)
            return {
                "alta": {"pasos": pasos, "checklist": lista, "tiempo_humano_min": None},
                "resultados": resultados, "abortado": abortado,
                "llamadas": estado["llamadas"],
                "costo_total_usd": round(sum(f.get("costo_usd") or 0.0 for f in todas), 6),
                "modelo": todas[0]["model"] if todas else None,
                "avisos_al_dueno_bloqueados": avisos,
                "red_bloqueada": list(salidas["red"]),
            }
        finally:
            restaurar()


# --- informe -------------------------------------------------------------------


def informe(datos: Dict[str, Any], fecha: str) -> str:
    alta = datos["alta"]
    total_ms = sum(p["ms"] for p in alta["pasos"])
    out = [f"# Ensayo de onboarding — {fecha}", "",
           "Negocio ficticio «Ferretería El Roble» (tests/fixtures/ensayo/). Motor real de "
           f"WhatsApp: {datos.get('modelo') or 'sin medir'}.", "",
           "## Tiempos del alta (tiempo de máquina)", "",
           "| Paso | ms |", "|---|---:|"]
    out += [f"| {p['paso']} | {p['ms']} |" for p in alta["pasos"]]
    out += [f"| **Total máquina** | **{round(total_ms, 2)}** |", "",
            "Tiempo humano de preparar los archivos (lo anota Diego): ______ min", "",
            "Checklist de salida a producción tras el alta:", ""]
    out += [f"- [{'x' if i['ok'] else ' '}] {i['clave']}: {i['detalle']}"
            f"{'' if i['ok'] else ' → ' + i['accion']}" for i in alta["checklist"]["items"]]
    out.append(f"\nListo para producción según el checklist: **{alta['checklist']['listo']}**\n")
    res = datos.get("resultados") or []
    if not res:
        if datos.get("abortado"):
            out += ["## Ensayo abortado", "", f"No hubo respuestas que medir: {datos['abortado']}."]
        return "\n".join(out)
    ok = sum(1 for r in res if r["evaluacion"]["veredicto"] == "ok")
    convs = len({r["id"] for r in res})
    costo = datos["costo_total_usd"]
    out += ["## Resumen de respuestas", "",
            f"- Respuestas: {len(res)} en {convs} conversaciones; llamadas al modelo: {datos['llamadas']}",
            f"- `ok` (verificado por regla): {ok} · `revisar`: {len(res) - ok}",
            f"- Costo total: US$ {costo:.4f} · por conversación: US$ {costo / convs:.4f} "
            f"· por respuesta: US$ {costo / len(res):.4f}",
            f"- Tiempo medio por respuesta: {sum(r['segundos'] for r in res) / len(res):.1f} s"]
    if datos.get("abortado"):
        out.append(f"- **ABORTADO**: {datos['abortado']}")
    out += ["", "`ok` solo significa que una regla verificable pasó (precio vs catálogo, handoff, "
            "producto inexistente sin precio). No es un juicio de calidad: lee todo.", "",
            "## Todas las respuestas", ""]
    for r in res:
        v = r["evaluacion"]
        out += [f"### {r['id']}" + (f" (turno {r['turno']})" if r["tipo"] == "conversacion" else "")
                + f" · {r['tipo']} · **{v['veredicto']}**", "",
                f"**Cliente:** {r['pregunta']}", "",
                f"**Agente** (intent `{r['intent']}`, {r['segundos']} s, motor {r['motor']}, "
                f"US$ {r['costo_usd']:.4f}, tokens {r['tokens']['input_tokens']} in / "
                f"{r['tokens']['output_tokens']} out / {r['tokens']['cache_read_input_tokens']} caché):", "",
                "> " + (r["respuesta"].replace("\n", "\n> ") or "(vacía)"), ""]
        if v["motivos"]:
            out += ["Motivos: " + "; ".join(v["motivos"]), ""]
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--solo-alta", action="store_true", help="solo el alta; no llama al modelo")
    ap.add_argument("--fecha", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--salida", default=str(SALIDA))
    ap.add_argument("--env", default="/home/diego/zeroai/.env", help="solo lectura (API key)")
    args = ap.parse_args(argv)
    datos = correr(args)
    destino = Path(args.salida)
    destino.mkdir(parents=True, exist_ok=True)
    base = destino / f"{args.fecha}-ensayo-onboarding"
    base.with_suffix(".json").write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    base.with_suffix(".md").write_text(informe(datos, args.fecha), encoding="utf-8")
    print(f"escrito: {base}.md y .json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
