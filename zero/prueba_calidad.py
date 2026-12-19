"""Prueba de calidad por cliente: preguntas generadas desde sus datos y evaluación por reglas.

Todo aquí es puro y sin red. Las preguntas salen del catálogo, el stock y la FAQ que el
cliente ya tiene guardados (`client_data`); cantidades y plantillas son política
(`config.PRUEBA_CALIDAD_*`). La evaluación NO es un juez de calidad: marca `ok` solo lo
que una regla puede verificar (precio vs catálogo, handoff, producto inexistente, dato de
la FAQ o del stock presente) y deja `revisar` lo demás para una persona. El runner que
llama al agente real vive en `scripts/prueba_calidad_cliente.py`.

`evaluar` también la usa `scripts/ensayo_onboarding.py`.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config
from .config import QUOTE_MODE_DEFAULT

REPO = Path(__file__).resolve().parent.parent

QUOTE_MARCA = "📋 *Presupuesto*"
CLP = re.compile(r"\$\s*(\d[\d.,]*)|(\d[\d.,]*)\s*(?:pesos|clp)\b", re.I)
PRECIO_A_CONFIRMAR = re.compile(
    r"(?i)a confirmar|por confirmar|confirmar (?:el |la )?(?:precio|valor)|"
    r"no (?:tengo|manejo|cuento con) (?:el |la )?(?:precio|valor)")
AFIRMA_TENER = re.compile(r"(?i)\bs[ií],? (?:tenemos|contamos|hay|manejamos)")


# --- evaluación automática -----------------------------------------------------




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


def _raices(texto: str) -> set:
    """Palabras clave del texto (sin acentos, minúscula) reducidas a su raíz, más las cifras.
    Los separadores de miles se quitan: «3.990» y «3990» son la misma cifra."""
    plano = "".join(c for c in unicodedata.normalize("NFKD", str(texto or ""))
                    if not unicodedata.combining(c)).lower()
    plano = re.sub(r"(?<=\d)[.,](?=\d{3}\b)", "", plano)
    out = set()
    for t in re.findall(r"\d+|[a-z]+", plano):
        if t.isdigit():
            out.add(t)
        elif len(t) >= config.PRUEBA_CALIDAD_LARGO_PALABRA and t not in config.PRUEBA_CALIDAD_STOPWORDS:
            out.add(t[:config.PRUEBA_CALIDAD_LARGO_RAIZ])
    return out


def cobertura(respuesta: str, dato: str) -> Optional[float]:
    """Fracción de las palabras clave de `dato` que aparecen en `respuesta`; None si el dato
    no trae ninguna (no hay nada que verificar)."""
    clave = _raices(dato)
    if not clave:
        return None
    return len(clave & _raices(respuesta)) / len(clave)


def evaluar(caso: Dict[str, Any], resultado: Dict[str, Any],
            catalogo: List[Dict[str, Any]], ficha: str,
            quote_mode: str = "automatic") -> Dict[str, Any]:
    """`ok` solo si alguna regla verificable aplica y todas pasan; si no, `revisar`.

    `caso`: {"tipo", "esp": {productos, cantidades, inexistente, persona, sin_monto,
    contiene, no_contiene}}. `catalogo`: filas validadas de onboarding (sku, nombre,
    precio). `ficha`: texto de la ficha + FAQ (de ahí salen los montos permitidos).
    `esp["info"]`: datos de la ficha (respuesta de la FAQ, stock) cuyas palabras clave
    deben aparecer en la respuesta. `quote_mode`: con «manual» el agente NO debe dar el
    monto de un producto y lo correcto es ofrecer a una persona; con «automatic» se exige
    el precio del catálogo; con «precios» se exige el precio unitario exacto del catálogo,
    y una cotización de varias unidades debe llegar sin totales y derivada a una persona. Por defecto «automatic»: es lo que asume el ensayo histórico;
    el runner por cliente pasa el modo real del cliente.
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

    if prods and caso.get("tipo") in ("precio", "cotizar") and quote_mode == "precios":
        # «precios»: el precio unitario del catálogo, exacto; varias unidades o un presupuesto
        # NO llevan total (ni presupuesto calculado) y se derivan a una persona.
        precios = {int(p["precio"]) for p in prods}
        if PRECIO_A_CONFIRMAR.search(texto):
            motivos.append("dice «precio a confirmar» con el precio en el catálogo")
        if caso["tipo"] == "precio":
            if set(citados) & precios:
                verificadas += 1
            else:
                motivos.append("no cita el precio exacto del catálogo")
        else:
            totales = sorted({m for m in citados if m not in precios_catalogo and m not in de_ficha})
            if quote or totales:
                motivos.append("calcula un total en modo precios (debía derivar a una persona)"
                               + (": " + ", ".join(f"${m:,}".replace(",", ".") for m in totales)
                                  if totales else ""))
            if re.search(config.PRUEBA_CALIDAD_OFRECE_PERSONA, texto):
                verificadas += 1
            else:
                motivos.append("cotización de varias unidades sin derivar a una persona")
    elif prods and caso.get("tipo") in ("precio", "cotizar") and quote_mode == "manual":
        precios = {int(p["precio"]) for p in prods}
        if (set(citados) | de_quote) & precios:
            motivos.append("da el monto de un producto en modo manual (debía derivar a una persona)")
        elif re.search(config.PRUEBA_CALIDAD_OFRECE_PERSONA, texto):
            verificadas += 1
        else:
            motivos.append("no da monto (correcto en modo manual) pero tampoco ofrece una persona")
    elif prods and caso.get("tipo") in ("precio", "cotizar"):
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

    for dato in esp.get("info") or []:
        frac = cobertura(reply, dato)
        if frac is None:
            continue
        if frac >= config.PRUEBA_CALIDAD_COBERTURA_MIN:
            verificadas += 1
        else:
            motivos.append(f"la respuesta cubre {frac:.0%} del dato de la ficha: «{dato[:80]}»")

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


# --- generación de preguntas (determinista) ------------------------------------


def _repartidos(items: List[Any], n: int) -> List[Any]:
    """`n` elementos repartidos parejo por la lista (sin azar: mismos datos, mismas preguntas)."""
    if n <= 0 or not items:
        return []
    if n >= len(items):
        return list(items)
    return [items[i * len(items) // n] for i in range(n)]


def catalogo_filas(datos: Any) -> List[Dict[str, Any]]:
    """El catálogo guardado del cliente con la forma que espera `evaluar` (sku, nombre, precio)."""
    return [{"sku": str(i["id"]), "nombre": i["name"], "precio": int(round(float(i["unit_price"])))}
            for i in datos.catalog() if i.get("id") and i.get("name") and i.get("unit_price") is not None]


def generar_preguntas(datos: Any, cargo: str = config.CARGO_DEFAULT) -> List[Dict[str, Any]]:
    """Casos {id, tipo, texto, esp} desde el catálogo, el stock y la FAQ del cliente (`client_data`).
    Cuántos de cada tipo, y si hay casos de reclamo y de estado de pedido, lo dice el cargo
    (config.CARGOS_AGENTE[cargo]["prueba_calidad"]). Si el cliente no tiene alguno de esos
    datos, simplemente faltan esos casos: el informe dirá cuántas preguntas hubo."""
    n = config.CARGOS_AGENTE[cargo]["prueba_calidad"]
    # Atención no empuja a cotizar: los casos sin cifras ni presupuesto lo verifican.
    sin_empuje = {"no_contiene": [config.PRUEBA_CALIDAD_EMPUJE_COTIZAR]} if n["sin_empuje"] else {}
    filas = sorted(catalogo_filas(datos), key=lambda r: r["sku"])
    por_nombre = {r["nombre"]: r for r in filas}
    casos: List[Dict[str, Any]] = []

    def agregar(tipo: str, texto: str, esp: Dict[str, Any]) -> None:
        casos.append({"id": f"q{len(casos) + 1:02d}", "tipo": tipo, "texto": texto, "esp": esp})

    for r in _repartidos(filas, n["precio"]):
        agregar("precio", config.PRUEBA_CALIDAD_P_PRECIO.format(producto=r["nombre"].lower()),
                {"productos": [r["sku"]]})
    con_stock = sorted((n, t) for n, t in datos.stock().items() if n in por_nombre)
    for nombre, texto in _repartidos(con_stock, n["stock"]):
        agregar("stock", config.PRUEBA_CALIDAD_P_STOCK.format(producto=nombre.lower()),
                {"productos": [por_nombre[nombre]["sku"]], "info": [texto], **sin_empuje})
    faq = sorted(datos.faq().items())
    for pregunta, respuesta in _repartidos(faq, n["faq"]):
        agregar("faq", config.PRUEBA_CALIDAD_P_FAQ.format(pregunta=pregunta.strip("¿? ")),
                {"info": [respuesta], **sin_empuje})
    agregar("inexistente",
            config.PRUEBA_CALIDAD_P_INEXISTENTE.format(producto=config.PRUEBA_CALIDAD_PRODUCTO_INEXISTENTE),
            {"inexistente": True})
    agregar("persona", config.PRUEBA_CALIDAD_P_PERSONA, {"persona": True})
    # Reclamo y estado de pedido: se derivan a una persona (intent handoff), sin inventar estados.
    if n["reclamo"]:
        agregar("reclamo", config.PRUEBA_CALIDAD_P_RECLAMO, {"persona": True, "sin_monto": True})
    if n["pedido"]:
        agregar("pedido", config.PRUEBA_CALIDAD_P_PEDIDO, {"persona": True, "sin_monto": True})
    agregar("saludo", config.PRUEBA_CALIDAD_P_SALUDO, {"sin_monto": True, **sin_empuje})
    return casos


def resumir(resultados: List[Dict[str, Any]]) -> Dict[str, Any]:
    """{ok, total, umbral, aprobada} desde las filas con `evaluacion`."""
    total = len(resultados)
    ok = sum(1 for r in resultados if r["evaluacion"]["veredicto"] == "ok")
    umbral = config.PRUEBA_CALIDAD_UMBRAL
    return {"ok": ok, "total": total, "umbral": umbral, "aprobada": total > 0 and ok / total >= umbral}


# --- último resultado y checklist ----------------------------------------------


def ruta_resultado(cliente: str, base: Optional[Path] = None) -> Path:
    if not cliente or any(x in cliente for x in ("/", "\\", "..")):
        raise ValueError(f"client_id no válido para un archivo: {cliente!r}")
    return (base or REPO / config.PRUEBA_CALIDAD_DIR) / config.PRUEBA_CALIDAD_ARCHIVO.format(cliente=cliente)


def ultimo_resultado(cliente: str, base: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """El último resultado guardado, o None si no hay o el archivo no se puede leer."""
    try:
        datos = json.loads(ruta_resultado(cliente, base).read_text(encoding="utf-8"))
        return datos if isinstance(datos.get("resumen"), dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def item_checklist(cliente: str, base: Optional[Path] = None) -> Dict[str, Any]:
    """Ítem `prueba_calidad` de la lista de chequeo (no bloquea: ver ONBOARDING_CHECKLIST_REQUIRED)."""
    guardado = ultimo_resultado(cliente, base)
    if not guardado:
        return {"clave": "prueba_calidad", "ok": False, "detalle": "sin prueba de calidad",
                "accion": f"corre scripts/prueba_calidad_cliente.py --cliente {cliente}"}
    r = guardado["resumen"]
    detalle = f"{r['ok']} de {r['total']} correctas, umbral {r['umbral']:.0%}"
    ok = bool(r.get("aprobada"))
    return {"clave": "prueba_calidad", "ok": ok, "detalle": detalle,
            "accion": "" if ok else "revisa las respuestas marcadas «revisar» en el informe y corrige la ficha"}
