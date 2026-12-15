"""Presupuestos genéricos para clientes nuevos (alternativa A del diseño).

docs/diseno-presupuestos-genericos.md, secciones 3.1-3.5. El código arma el presupuesto
desde el catálogo del cliente; el modelo nunca pone un monto. El presupuesto NUNCA sale
directo al cliente final: va como borrador al grupo de revisión del dueño, y al cliente le
llega solo un acuse. El «ok» del dueño en el grupo (`handle_review_message`) es lo que
envía el presupuesto definitivo al cliente.

PoolEdge («losetaschile») no pasa por aquí: tiene su flujo propio en losetas_*.py.

Piezas:
- `activos`          — ¿el interruptor `presupuestos_activos` está encendido para el cliente?
- `desde_mensaje`    — extrae el pedido del mensaje y arma el presupuesto (o None).
- `armar`            — el cálculo, puro: líneas, IVA, despacho, mínimo, abono, stock, unmatched.
- `formatear_borrador` — el texto del grupo (solo dibuja, plantillas en config).
- `enviar_a_revision`  — publica el borrador en el grupo y lo guarda.
- `handle_review_message` — lee la respuesta del dueño («ok», «Despacho $X», «Retiro»,
  «Fecha ...») y, aprobado, envía el presupuesto final + datos de pago al cliente.

Las reglas se leen por NOMBRE con `client_data.regla()`. Mientras el PR 1 no registre una
regla en `config.REGLAS_CLIENTE_DEFAULT`, se usa el default neutro acordado en el contrato
(`_SIN_REGISTRO`): esto es un puente, no política — cuando la regla existe manda config.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
import unicodedata
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from . import config

# Serializa el tramo recargar → comprobar «pendiente» → marcar «enviando» → guardar, para
# que dos aprobaciones en hilos del mismo proceso no envíen dos veces al cliente.
_ENVIO_LOCK = threading.Lock()
from .quotes import (_PRICE_INTENT_RE, _QTY_WORDS, _fold, _money, _name_pattern, compute_quote,
                     extract_request)

log = logging.getLogger("zero.presupuestos")

# Defaults del contrato (decisiones de Diego, 2026-12-08) para reglas que el PR 1 aún no
# registró. Se usan SOLO si `regla()` lanza KeyError; con la regla registrada manda config.
_SIN_REGISTRO = {
    "presupuestos_activos": False,
    "precios_con_iva": True,
    "despacho_por_comuna": {},
    "despacho_gratis_desde_clp": 0,
    "compra_minima_clp": 0,
    "abono_clp": 0,
}

BUCKET = "presupuesto_borradores"
_INDICE = "presupuesto_borradores_indice"
_FIRMAS = "presupuesto_firmas"


def _regla(data: Any, nombre: str) -> Any:
    try:
        return data.regla(nombre)
    except KeyError:
        return _SIN_REGISTRO[nombre]


def _clp(valor: Any) -> int:
    """Monto en CLP entero (las reglas numéricas admiten float); negativo/basura → 0."""
    try:
        return max(0, int(round(float(valor))))
    except (TypeError, ValueError):
        return 0


def _precio_finito(valor: Any) -> bool:
    return isinstance(valor, (int, float)) and math.isfinite(valor)


def _catalogo_valido(pricing: Dict[str, Any]) -> Dict[str, Any]:
    """Sin los ítems de precio NaN/inf: `_clp` los volvería $0 (o lanzaría, con inf)."""
    items = [it for it in pricing.get("items") or [] if _precio_finito(it.get("unit_price"))]
    return {**pricing, "items": items}


def activos(data: Any) -> bool:
    """El interruptor por cliente. PoolEdge nunca: tiene su propio flujo."""
    if (getattr(data, "client_id", "") or "") == "losetaschile":
        return False
    return _regla(data, "presupuestos_activos") is True


# --- extracción del pedido ---------------------------------------------------------

def _skus(data: Any) -> Dict[str, str]:
    """{nombre del catálogo: SKU} desde la sección catálogo de la ficha (onboarding la
    escribe como «- Nombre: precio $X. ... SKU: ABC-1.»). {} si no hay SKUs."""
    from .onboarding import section_text
    out: Dict[str, str] = {}
    for line in section_text(data.knowledge(), "catalogo").splitlines():
        if not line.startswith("- "):
            continue
        name = line[2:].split(": precio ", 1)[0].strip()
        m = re.search(r"\bSKU: ([^\s.][^\s]*?)\.(?:\s|$)", line)
        if name and m:
            out[name] = m.group(1)
    return out


def _raiz(palabra: str) -> str:
    """Singular aproximado, como el plural simple que acepta `_name_pattern`."""
    if len(palabra) > 4 and palabra.endswith("es"):
        return palabra[:-2]
    return palabra[:-1] if len(palabra) > 3 and palabra.endswith("s") else palabra


_ALIAS_CACHE: Dict[Any, Any] = {}
_ALIAS_CACHE_MAX = 32
# Prefijos únicos que se guardan por ítem (los más cortos): bastan para «un taladro».
_CORTOS_POR_ITEM = 2


def _alias(pricing: Dict[str, Any], skus: Dict[str, str]) -> Any:
    """(principales, cortos): nombre completo y SKU de cada ítem; y prefijos del nombre que
    aparecen en UN solo ítem del catálogo («taladro» si hay un solo taladro). Un prefijo
    ambiguo («martillo» con dos martillos) no matchea nada. Se calcula una vez por catálogo:
    O(ítems × palabras²) con un diccionario, sin regex."""
    items = pricing.get("items") or []
    clave = (tuple((it["id"], it["name"]) for it in items), tuple(sorted(skus.items())))
    if clave in _ALIAS_CACHE:
        return _ALIAS_CACHE[clave]
    contiene: Dict[tuple, set] = {}
    palabras = {}
    for it in items:
        w = [_raiz(x) for x in _fold(it["name"]).lower().split()]
        palabras[it["id"]] = w
        for i in range(len(w)):
            for j in range(i + 1, len(w) + 1):
                contiene.setdefault(tuple(w[i:j]), set()).add(it["id"])
    principales = ([{"id": it["id"], "name": it["name"]} for it in items] +
                   [{"id": it["id"], "name": skus[it["name"]]} for it in items if skus.get(it["name"])])
    cortos: List[Dict[str, Any]] = []
    for it in items:
        words, w = it["name"].split(), palabras[it["id"]]
        if len(words) != len(w):
            continue
        guardados = 0
        for n in range(1, len(words)):
            if guardados >= _CORTOS_POR_ITEM:
                break
            if len("".join(w[:n])) < 4 or w[n - 1] in _RELLENO:
                continue
            if contiene.get(tuple(w[:n])) == {it["id"]}:
                cortos.append({"id": it["id"], "name": " ".join(words[:n])})
                guardados += 1
    if len(_ALIAS_CACHE) >= _ALIAS_CACHE_MAX:
        _ALIAS_CACHE.pop(next(iter(_ALIAS_CACHE)))
    _ALIAS_CACHE[clave] = (principales, cortos)
    return principales, cortos


# Palabras que no cierran un nombre corto («Martillo de» no es un nombre).
_RELLENO = {"de", "del", "la", "el", "los", "las", "para", "con", "y", "en", "a", "por"}
# Separadores de los ítems de un pedido: «3 martillos, 2 alicates y un taladro».
_SEGMENTOS = re.compile(r"[,;\n+]|\s(?:y|e|mas|más|ademas|además)\s")
_CANTIDAD = re.compile(r"(?:^|\s)(\d{1,4}|un|una|uno|dos|tres|cuatro|cinco|seis|siete|ocho|"
                       r"nueve|diez)\s+(?:x\s+)?([a-z][a-z0-9 .\-/\"]*)$")
# Lo que viene tras una cantidad y no es un producto: unidades de tiempo, de entrega, etc.
_NO_PRODUCTO = re.compile(r"^(?:dias?|horas?|semanas?|meses?|anos?|minutos?|km|kilometros?|"
                          r"cuotas?|pesos|lucas|personas?|vez|veces|de la (?:manana|tarde|noche))\b")


def _no_encontrado(message: str, aliases: List[Dict[str, Any]]) -> List[str]:
    """Lo que el cliente pidió con cantidad y no calza con ningún ítem del catálogo.
    Heurística por segmentos: un segmento con cantidad + palabras y sin ningún alias."""
    msg = _fold(message or "").lower()
    # Lo reconocido se marca ANTES de partir: un nombre con «y» no debe quedar cortado.
    for a in sorted(aliases, key=lambda a: -len(a["name"])):
        msg = _name_pattern(a["name"]).sub(" § ", msg)
    out: List[str] = []
    for seg in _SEGMENTOS.split(msg):
        seg = seg.strip(" .!?¡¿:")
        if not seg or "§" in seg:
            continue
        m = _CANTIDAD.search(seg)
        if not m:
            continue
        cosa = " ".join(m.group(2).split()[:4]).strip(" .")
        if len(cosa) < 3 or _NO_PRODUCTO.match(cosa) or _ENTREGA_RE.search(cosa):
            continue
        out.append(cosa)
    return out


_RETIRO_RE = re.compile(r"\b(retir[oa]|retirar|retiro|paso a buscar|lo busco|la busco|"
                        r"voy a buscar|vamos a buscar)\b")
_ENTREGA_RE = re.compile(r"\b(despacho|despachar|despachen|despachan|envio|enviar|envien|"
                         r"envian|entrega|entregar|a domicilio)\b")
_COMUNA_LIBRE_RE = re.compile(
    r"\b(?:despacho|despachar|despachen|envio|enviar|envien|entrega|entregar)\s+"
    r"(?:a|en|para|hasta)\s+(?:la comuna de\s+)?([a-zñ]+(?:\s+[a-zñ]+){0,2})")


# Palabras que cortan una comuna escrita a mano («a Maipú por favor» → «Maipu»).
_NO_COMUNA = {"por", "porfa", "porfavor", "pf", "plis", "gracias", "y", "con", "para", "el",
              "hoy", "manana", "urgente", "cuanto", "cuanta", "cual", "que", "si", "o"}


def _afirma(regex: re.Pattern, t: str) -> bool:
    """¿Alguna mención sin negar? «no retiro», «sin despacho», «ni envío» no cuentan."""
    return any(not {"no", "sin", "ni"} & set(t[:m.start()].split()[-3:]) for m in regex.finditer(t))


def _comuna_en(t: str, visible: str, claves: List[Any]) -> Optional[str]:
    for folded, original in claves:
        if folded and re.search(r"\b" + re.escape(folded) + r"\b", t):
            return original
    m = _COMUNA_LIBRE_RE.search(t)
    palabras = []
    for palabra in (visible[m.start(1):m.end(1)].split() if m else []):
        if _fold(palabra) in _NO_COMUNA:
            break
        palabras.append(palabra)
    if palabras and not _RETIRO_RE.search(_fold(" ".join(palabras))):
        return " ".join(palabras).title()
    return None


def _entrega(textos: List[str], tabla: Dict[str, Any]) -> Dict[str, Any]:
    """Retiro o despacho, y la comuna. Manda el mensaje más reciente que habla de la entrega.
    Si ese mensaje es ambiguo («retiro o despachan?») o niega sin elegir («no quiero
    despacho»), queda sin dato: el dueño lo confirma. La comuna se reconoce contra la tabla
    (sin tildes ni mayúsculas); sin tabla, «despacho a X» solo se muestra (monto por
    confirmar). `del_historial`: algo salió de un mensaje anterior, no del actual."""
    claves = sorted(((_fold(c).lower().strip(), c) for c in tabla), key=lambda kc: -len(kc[0]))
    vistos = []
    for texto in textos:
        original = unicodedata.normalize("NFC", texto or "").lower()
        t = _fold(original)
        # Mismo largo ⇒ los índices calzan y la comuna se muestra con su tilde/ñ.
        vistos.append((t, original if len(original) == len(t) else t))
    for k in range(len(vistos) - 1, -1, -1):
        t, visible = vistos[k]
        retiro, despacho = _afirma(_RETIRO_RE, t), _afirma(_ENTREGA_RE, t)
        comuna = None if retiro else _comuna_en(t, visible, claves)
        if not (retiro or despacho or comuna or _RETIRO_RE.search(t) or _ENTREGA_RE.search(t)):
            continue                                    # este mensaje no habla de la entrega
        del_historial = k != len(vistos) - 1
        if retiro and (despacho or comuna):
            return {"tipo": None, "comuna": None, "del_historial": del_historial}
        if retiro:
            return {"tipo": "retiro", "comuna": None, "del_historial": del_historial}
        if not (despacho or comuna):                     # solo negaciones: no eligió
            return {"tipo": None, "comuna": None, "del_historial": del_historial}
        if comuna is None:                               # «con despacho»: la comuna, de antes
            for j in range(k - 1, -1, -1):
                comuna = _comuna_en(vistos[j][0], vistos[j][1], claves)
                if comuna:
                    del_historial = True
                    break
        return {"tipo": "despacho", "comuna": comuna, "del_historial": del_historial}
    return {"tipo": None, "comuna": None, "del_historial": False}


_HAY_CANTIDAD_RE = re.compile(r"\d|\b(?:" + "|".join(_QTY_WORDS) + r")\b")
# «-2 taladros»: cantidad negativa. `extract_request` ignora el signo y lo leería como 2.
_CANTIDAD_NEGATIVA_RE = re.compile(r"(?:^|\s)-\s*\d+(?:[.,]\d+)?\s*(?:x\s*)?[a-z]")


def extraer(data: Any, message: str) -> Dict[str, Any]:
    """{"pedido": [{"id","qty"}], "unmatched": [texto]} del mensaje, contra el catálogo:
    nombre completo, SKU y nombre corto único. Mismo gate que `extract_request`: cantidad
    explícita o intención de precio; una mención suelta no es un pedido."""
    vacio = {"pedido": [], "unmatched": []}
    msg = _fold(message or "").lower()
    # Barato primero: sin número, cantidad en palabras ni intención de precio no hay pedido
    # («hola» no recorre el catálogo).
    if not msg.strip() or not (_HAY_CANTIDAD_RE.search(msg) or _PRICE_INTENT_RE.search(msg)):
        return vacio
    if _CANTIDAD_NEGATIVA_RE.search(msg):     # un pedido con cantidad negativa no se cotiza
        return vacio
    pricing = _catalogo_valido(data.price())
    if not pricing.get("items"):
        return vacio
    principales, cortos = _alias(pricing, _skus(data))
    P, C = {"items": principales}, {"items": cortos}
    # Por segmento («2 TAL-001, 3 DES-002»): sobre el mensaje entero `extract_request` toma
    # el número más a la izquierda que cierre la expresión, y un SKU con dígitos («001»)
    # pasaba por cantidad. «precio» solo abre el gate del segmento; el gate real es abajo.
    # Un nombre corto no cuenta si el nombre completo del mismo ítem está en el segmento:
    # en «pernos 1/2 x 3 pulgadas», el «x 3» es parte del nombre, no una cantidad.
    explicito = False
    candidatos: List[Dict[str, Any]] = []
    for seg in _SEGMENTOS.split(msg):
        prim = extract_request(seg, P)
        prim_todos = prim or extract_request("precio " + seg, P)
        ids = {r["id"] for r in prim_todos}
        cort = [r for r in extract_request(seg, C) if r["id"] not in ids]
        explicito = explicito or bool(prim or cort)
        candidatos += prim_todos + (cort or [r for r in extract_request("precio " + seg, C)
                                             if r["id"] not in ids])
    candidatos += extract_request("precio " + msg, {"items": principales + cortos})
    if not explicito and not _PRICE_INTENT_RE.search(msg):
        return vacio
    pedido: List[Dict[str, Any]] = []
    vistos = set()
    for req in candidatos:
        if req["id"] not in vistos:     # segmento antes que mensaje entero; alias específico antes
            vistos.add(req["id"])
            pedido.append(req)
    return {"pedido": pedido,
            "unmatched": _no_encontrado(message, principales + cortos) if pedido else []}


# --- cálculo (puro) -----------------------------------------------------------------

# Turnos del cliente que se miran para la entrega (retiro/comuna) del pedido en curso.
_TURNOS_ENTREGA = 8
_AGOTADO_RE = re.compile(r"^(?:0+|agotad[oa]s?|sin stock|no hay|no disponible)$")


def _stock(texto: Optional[str], qty: int) -> str:
    """ok | agotado | insuficiente | sin_dato. Solo un número legible >= qty es «ok»:
    cualquier otra cosa la confirma el dueño. Nunca se le dice al cliente que hay stock."""
    if texto is None:
        return "sin_dato"
    t = _fold(texto).lower().strip()
    if _AGOTADO_RE.match(t):
        return "agotado"
    m = re.fullmatch(r"(\d{1,7})(?:\s*(?:u|un|unidades?|uds?\.?))?", t)
    if not m:
        return "sin_dato"
    return "ok" if int(m.group(1)) >= qty else "insuficiente"


def armar(data: Any, pedido: List[Dict[str, Any]], *, unmatched: Optional[List[str]] = None,
          entrega: Optional[Dict[str, Optional[str]]] = None) -> Optional[Dict[str, Any]]:
    """El presupuesto calculado. Precios SIEMPRE del catálogo (`compute_quote`); lo pedido
    que no existe va a `unmatched`, nunca como línea. None si ninguna línea calza."""
    pricing = _catalogo_valido(data.price())
    con_iva = _regla(data, "precios_con_iva") is not False
    if con_iva:
        pricing["iva_rate"] = 0.0      # el precio del catálogo ya es el precio final
    quote = compute_quote(pricing, pedido)
    if not quote:
        return None
    stock = data.stock()
    skus = _skus(data)
    lineas = []
    for line in quote["lines"]:
        texto = stock.get(line["name"])
        lineas.append({**line, "unit_price": _clp(line["unit_price"]),
                       "subtotal": _clp(line["subtotal"]), "sku": skus.get(line["name"]),
                       "stock": texto, "stock_estado": _stock(texto, line["qty"])})
    subtotal = sum(l["subtotal"] for l in lineas)
    iva = 0 if con_iva else _clp(subtotal * float(quote["iva_rate"]))
    total_productos = subtotal + iva

    entrega = dict(entrega or {"tipo": None, "comuna": None})
    tabla = _regla(data, "despacho_por_comuna") or {}
    gratis_desde = _clp(_regla(data, "despacho_gratis_desde_clp"))
    if entrega.get("tipo") == "retiro":
        despacho = {"estado": "retiro", "clp": 0}
    elif entrega.get("tipo") is None:
        despacho = {"estado": "sin_dato", "clp": None}
    elif (gratis_desde and total_productos >= gratis_desde and
          (not tabla or entrega.get("comuna") in tabla)):
        # Gratis solo dentro de la cobertura: con tabla, una comuna fuera de ella (o sin
        # comuna) queda por confirmar; el umbral no promete despacho a cualquier parte.
        despacho = {"estado": "gratis", "clp": 0}
    elif entrega.get("comuna") in tabla and _clp(tabla[entrega["comuna"]]) > 0:
        despacho = {"estado": "tabla", "clp": _clp(tabla[entrega["comuna"]])}
    else:
        despacho = {"estado": "por_confirmar", "clp": None}
    despacho["comuna"] = entrega.get("comuna")

    minimo = _clp(_regla(data, "compra_minima_clp"))
    bajo_minimo = bool(minimo and total_productos < minimo)
    unmatched = [*quote["unmatched"], *(unmatched or [])]
    faltan: List[str] = []
    if despacho["estado"] == "sin_dato":
        faltan.append("entrega")
    elif despacho["estado"] == "por_confirmar":
        faltan.append("despacho")
    if entrega.get("del_historial") and despacho["estado"] != "sin_dato":
        faltan.append("entrega_historial")
    if any(l["stock_estado"] != "ok" for l in lineas):
        faltan.append("stock")
    if unmatched:
        faltan.append("no_encontrado")
    if bajo_minimo:
        faltan.append("minimo")
    return {
        "currency": quote["currency"], "lineas": lineas, "unmatched": unmatched,
        "subtotal": subtotal, "precios_con_iva": con_iva,
        "iva_rate": 0.0 if con_iva else float(quote["iva_rate"]), "iva": iva,
        "total_productos": total_productos, "entrega": entrega, "despacho": despacho,
        "despacho_gratis_desde_clp": gratis_desde,
        "total": total_productos + despacho["clp"] if despacho["clp"] is not None else None,
        "abono_clp": _clp(_regla(data, "abono_clp")),
        "compra_minima_clp": minimo, "bajo_minimo": bajo_minimo, "faltan": faltan,
    }


def desde_mensaje(data: Any, message: str,
                  history: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """Presupuesto del mensaje, o None si no pide nada del catálogo. La entrega (retiro,
    comuna) se busca también en los últimos mensajes del cliente."""
    pedido = extraer(data, message)
    if not pedido["pedido"]:
        return None
    turnos = list(history or [])
    # Solo el pedido en curso: lo anterior al último acuse ya fue otro presupuesto.
    corte = max((i for i, t in enumerate(turnos) if t.get("role") == "agent" and
                 str(t.get("text") or "").strip() == config.PRESUPUESTO_ACUSE_CLIENTE), default=-1)
    textos = [str(t.get("text") or "") for t in turnos[corte + 1:][-_TURNOS_ENTREGA:]
              if t.get("role") == "lead"]
    tabla = _regla(data, "despacho_por_comuna") or {}
    return armar(data, pedido["pedido"], unmatched=pedido["unmatched"],
                 entrega=_entrega([*textos, message], tabla))


# --- presentación (solo dibuja) -------------------------------------------------------

def formatear_borrador(p: Dict[str, Any], *, empresa: str, cliente: str, telefono: str) -> str:
    """El borrador para el grupo del dueño. Solo formatea: todo número viene de `armar`."""
    cur = p.get("currency", "CLP")
    m = lambda v: _money(v, cur)  # noqa: E731
    out = [config.PRESUPUESTO_BORRADOR_ENCABEZADO.format(
        prefijo=config.PRESUPUESTO_BORRADOR_PREFIJO, empresa=empresa,
        cliente=cliente or config.REVIEW_GROUP_NOTICE_NO_NAME,
        telefono=f"+{telefono}" if telefono else "sin número"), ""]
    for l in p["lineas"]:
        linea = config.PRESUPUESTO_BORRADOR_LINEA.format(
            qty=l["qty"], nombre=l["name"], unitario=m(l["unit_price"]), subtotal=m(l["subtotal"]))
        marca = config.PRESUPUESTO_BORRADOR_STOCK.get(l["stock_estado"])
        if marca:
            linea += "   " + marca.format(texto=l.get("stock") or "", qty=l["qty"])
        out.append(linea)
    if p["unmatched"]:
        out.append(config.PRESUPUESTO_BORRADOR_NO_ENCONTRADO.format(
            items=", ".join(f"«{u}»" for u in p["unmatched"])))
    out.append("")
    if p["precios_con_iva"]:
        out.append(config.PRESUPUESTO_BORRADOR_SUBTOTAL_CON_IVA.format(subtotal=m(p["subtotal"])))
    else:
        out.append(config.PRESUPUESTO_BORRADOR_SUBTOTAL_SIN_IVA.format(
            subtotal=m(p["subtotal"]), pct=round(p["iva_rate"] * 100), iva=m(p["iva"]),
            total_productos=m(p["total_productos"])))
    d = p["despacho"]
    out.append(config.PRESUPUESTO_BORRADOR_DESPACHO[d["estado"]].format(
        comuna=d.get("comuna") or "", monto=m(d["clp"] or 0),
        umbral=m(p["despacho_gratis_desde_clp"]),
        a_comuna=f" a {d['comuna']}" if d.get("comuna") else ""))
    out.append(config.PRESUPUESTO_BORRADOR_TOTAL.format(total=m(p["total"]))
               if p["total"] is not None else
               config.PRESUPUESTO_BORRADOR_TOTAL_PENDIENTE.format(total_productos=m(p["total_productos"])))
    if p["abono_clp"]:
        out[-1] += " · " + config.PRESUPUESTO_BORRADOR_ABONO.format(abono=m(p["abono_clp"]))
    if p["bajo_minimo"]:
        out.append(config.PRESUPUESTO_BORRADOR_MINIMO.format(minimo=m(p["compra_minima_clp"])))
    if p["faltan"]:
        sin_stock = [l["name"] for l in p["lineas"] if l["stock_estado"] != "ok"]
        out.append(config.PRESUPUESTO_BORRADOR_FALTAN.format(faltan=", ".join(
            config.PRESUPUESTO_FALTA[f].format(nombres=", ".join(sin_stock)) for f in p["faltan"])))
    out += ["", config.PRESUPUESTO_BORRADOR_PIE]
    return "\n".join(out)


# --- publicación en el grupo y registro del borrador ------------------------------------

def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clave_texto(texto: str) -> str:
    return hashlib.sha256(" ".join((texto or "").split()).encode("utf-8")).hexdigest()[:24]


def guardar_borrador(memory: Any, client_id: str, group_message_id: str,
                     borrador: Dict[str, Any]) -> None:
    """Registra un borrador publicado, por id del mensaje del grupo y por hash del texto,
    para que el PR 3 lo encuentre cuando el dueño responda citándolo. Bucket propio: el
    lector de PoolEdge (`losetas_review`, que hoy atiende todos los grupos) lee
    `review_drafts` y nunca debe procesar un borrador genérico con sus reglas."""
    bucket = memory.clients.setdefault(client_id, {})
    borradores = bucket.setdefault(BUCKET, {})
    indice = bucket.setdefault(_INDICE, {})
    # Un borrador nuevo del mismo cliente reemplaza al pendiente anterior: el dueño aprueba
    # el vigente, y un «ok» sin citar no queda trabado por uno viejo.
    for anterior in borradores.values():
        if (borrador.get("lead") and anterior.get("lead") == borrador.get("lead")
                and anterior.get("status") == "pending"):
            anterior["status"] = "superseded"
    # `publicado`: desde cuándo un mensaje en el chat es «posterior al borrador» (PR 3).
    borradores[group_message_id] = dict(borrador, status="pending",
                                        publicado=borrador.get("publicado") or _ahora())
    indice[_clave_texto(borrador.get("text", ""))] = group_message_id
    while len(borradores) > config.REVIEW_DRAFTS_KEPT:
        borradores.pop(next(iter(borradores)))
    for k in [k for k, v in indice.items() if v not in borradores]:
        del indice[k]


def enviar_a_revision(memory: Any, client_id: str, presupuesto: Dict[str, Any], *,
                      lead_key: str, nombre: str, telefono: str, chat_id: str,
                      to_phone_id: str, emitido: str) -> Dict[str, Any]:
    """Publica el borrador en el grupo del cliente y lo guarda. No envía nada al cliente
    final. Devuelve {"status": "accepted"|"duplicate"|"error", "id"?, "motivo"?, "text"}.
    Sin grupo o con un fallo del envío: "error" con el motivo, para dejarlo en Atención."""
    from .client_data import client_data
    data = client_data(memory, client_id)
    telefono = re.sub(r"\D", "", telefono or "")
    nombre = " ".join(str(nombre or "").split())[:80]
    texto = formatear_borrador(presupuesto, empresa=data.rules()["display_name"],
                               cliente=nombre, telefono=telefono)
    group_id = data.review_group_id()
    if not group_id or not to_phone_id:
        return {"status": "error", "motivo": config.PRESUPUESTO_SIN_GRUPO_MOTIVO, "text": texto}
    firma = hashlib.sha256(texto.encode("utf-8")).hexdigest()
    firmas = memory.clients.setdefault(client_id, {}).setdefault(_FIRMAS, {})
    if firmas.get(lead_key) == firma:
        return {"status": "duplicate", "text": texto}
    if firmas.get(lead_key) == "?" + firma:
        # Se publicó «sin confirmación»: no se repite en el grupo, pero tampoco se da por
        # visto; el pedido repetido vuelve a Atención para que alguien lo mire.
        return {"status": "error", "text": texto, "motivo": config.PRESUPUESTO_ENVIO_FALLIDO_MOTIVO.format(
            error=config.REVIEW_GROUP_UNCONFIRMED_MARK)}
    try:
        from .whatsapp_web import send_group_text
        enviado = send_group_text(client_id, to_phone_id, group_id, texto)
    except (RuntimeError, ValueError) as exc:
        if config.REVIEW_GROUP_UNCONFIRMED_MARK in str(exc):
            firmas[lead_key] = "?" + firma    # pudo llegar: no se repite sin que alguien lo mire
        return {"status": "error", "text": texto,
                "motivo": config.PRESUPUESTO_ENVIO_FALLIDO_MOTIVO.format(error=str(exc)[:160])}
    firmas[lead_key] = firma
    guardar_borrador(memory, client_id, enviado["id"], {
        "lead": lead_key, "name": nombre, "phone": telefono, "chat_id": chat_id or "",
        "presupuesto": presupuesto, "issued": emitido, "text": texto})
    return {"status": "accepted", "id": enviado["id"], "ack": enviado.get("ack"), "text": texto}


# --- aprobación del dueño y envío al cliente (PR 3) -----------------------------------
#
# El dueño responde en el grupo, citando el borrador (o, sin citar, cuando hay UN solo
# borrador pendiente). Se lee «ok», «Despacho $X», «Despacho gratis», «Retiro» y
# «Fecha <texto>», una orden por línea o separadas por coma. Cambios de cantidad o de
# precio no se leen (diseño 3.5): se responde qué se entiende y no se envía nada.
# Todo número del mensaje final sale del borrador (catálogo) o del dueño (despacho).

_ESTADO_PENDIENTE = "pending"
_ESTADO_ENVIANDO = "sending"        # en disco ANTES de tocar el puente: un doble «ok» no reenvía
_ESTADO_ENVIADO = "sent"
_ESTADO_INCIERTO = "send_failed"    # algo falló a medias: lo mira una persona, no se reintenta
_ESTADO_MANUAL = "approved_manual"  # aprobado con el envío automático apagado

_OK_RE = re.compile(r"^(?:ok[aeiy]*|okey|listo|dale|aprobado|apruebo|si|enviar|envialo|envia|"
                    r"\U0001F44D[\U0001F3FB-\U0001F3FF]?|✅)[.!]*$")
_MONTO = r"\$?\s*([1-9]\d{0,2}(?:\.\d{3})+|\d{1,9})"
_DESPACHO_RE = re.compile(r"^despacho\s*:?\s*(?:(gratis|sin costo)|" + _MONTO + r")"
                          r"(?:\s+(?:a|en|para)\s+([a-zñ][a-zñ ]{1,40}))?[.!]*$")
_RETIRO_DUENO_RE = re.compile(r"^retir[oa](?:\s+en\s+(?:el\s+)?(?:local|tienda|bodega))?[.!]*$")
_FECHA_RE = re.compile(r"^fecha(?:\s+de\s+entrega)?\s*:?\s*(\S.{0,59})$")
_PARTES_RE = re.compile(r"\n|;|,\s*(?=(?:ok|okey|listo|dale|aprobado|despacho|retir|fecha)\b)", re.I)
# Sin citar el borrador solo vale una aprobación inequívoca: «si» o 👍 en un grupo con
# conversación humana no deben enviar un presupuesto.
_OK_FUERTE_RE = re.compile(r"^(?:ok|okey|aprobado|apruebo)[.!]*$")
# Una fecha que arrastra una aprobación («Fecha 12/12 y ok») se pide reescrita: ese texto
# iría tal cual al cliente.
_FECHA_CON_OK_RE = re.compile(r"\b(?:ok|okey|listo|aprobado|dale)\b")


def _leer_dueno(texto: str) -> Dict[str, Any]:
    """{"ok", "ok_fuerte", "despacho" (CLP|None), "comuna", "retiro", "fecha",
    "no_entendido": [...]}. Puro. La fecha se guarda tal cual la escribió el dueño."""
    out: Dict[str, Any] = {"ok": False, "ok_fuerte": False, "despacho": None, "comuna": None,
                           "retiro": False, "fecha": None, "no_entendido": [], "reconocido": False}
    original = unicodedata.normalize("NFC", texto or "").strip()
    for visible in _PARTES_RE.split(original):
        visible = visible.strip()
        parte = _fold(visible).lower().strip()
        # Mismo largo ⇒ los índices calzan y lo que se copia conserva tildes y mayúsculas.
        copia = visible if len(visible) == len(parte) else parte
        if not parte:
            continue
        if _OK_RE.match(parte):
            out["ok"] = True
            out["ok_fuerte"] = out["ok_fuerte"] or bool(_OK_FUERTE_RE.match(parte))
        elif (m := _DESPACHO_RE.match(parte)):
            out["despacho"] = 0 if m.group(1) else int(m.group(2).replace(".", ""))
            out["retiro"] = False
            if m.group(3):
                out["comuna"] = copia[m.start(3):m.end(3)].strip().title()
        elif _RETIRO_DUENO_RE.match(parte):
            out["retiro"], out["despacho"], out["comuna"] = True, None, None
        elif ((m := _FECHA_RE.match(parte)) and "$" not in parte and
              not _FECHA_CON_OK_RE.search(parte[m.start(1):])):
            out["fecha"] = copia[m.start(1):].strip(" .")
        else:
            out["no_entendido"].append(visible[:80])
            continue
        out["reconocido"] = True
    return out


def _stanza(message_id: str) -> str:
    """Igual que en losetas_review: el puente puede reconstruir el id citado con otro
    prefijo; solo la stanza es común a ambas formas."""
    partes = str(message_id or "").split("_")
    return partes[2] if len(partes) >= 3 and partes[0] in ("true", "false") else ""


def buscar_borrador(memory: Any, client_id: str, quoted_id: str,
                    quoted_text: str) -> Optional[tuple]:
    """(id, borrador) del borrador citado: por id, por stanza o por el texto citado."""
    bucket = memory.clients.get(client_id, {})
    borradores = bucket.get(BUCKET) or {}
    indice = bucket.get(_INDICE) or {}
    if quoted_id:
        if quoted_id in borradores:
            return quoted_id, borradores[quoted_id]
        if indice.get(quoted_id) in borradores:
            return indice[quoted_id], borradores[indice[quoted_id]]
        stanza = _stanza(quoted_id)
        if stanza:
            for clave in [*borradores, *indice]:
                destino = clave if clave in borradores else indice[clave]
                if _stanza(clave) == stanza and destino in borradores:
                    return destino, borradores[destino]
    if quoted_text:
        destino = indice.get(_clave_texto(quoted_text))
        if destino in borradores:
            return destino, borradores[destino]
    return None


def _enlazar(memory: Any, client_id: str, borrador_id: str, texto: str,
             enviado: Dict[str, Any]) -> None:
    """Una respuesta de ZERO en el grupo que el dueño puede citar lleva al mismo borrador."""
    indice = memory.clients.setdefault(client_id, {}).setdefault(_INDICE, {})
    indice[_clave_texto(texto)] = borrador_id
    if enviado.get("id"):
        indice[str(enviado["id"])] = borrador_id


def _efectivo(borrador: Dict[str, Any]) -> Dict[str, Any]:
    """Entrega, despacho y total con las correcciones del dueño sobre el borrador."""
    p = borrador["presupuesto"]
    rev = borrador.get("revision") or {}
    d = p.get("despacho") or {}
    comuna = rev.get("comuna") or d.get("comuna")
    if rev.get("retiro"):
        tipo, clp = "retiro", 0
    elif rev.get("despacho") is not None:
        tipo, clp = "despacho", rev["despacho"]
    elif d.get("estado") == "retiro":
        tipo, clp = "retiro", 0
    elif d.get("estado") in ("tabla", "gratis") and d.get("clp") is not None:
        tipo, clp = "despacho", _clp(d["clp"])
    else:
        tipo, clp = ((p.get("entrega") or {}).get("tipo"), None)
    faltan = [] if clp is not None else ["despacho" if tipo == "despacho" else "entrega"]
    total = p["total_productos"] + clp if clp is not None else None
    return {"tipo": tipo, "despacho": clp, "comuna": comuna if tipo == "despacho" else None,
            "total": total, "fecha": rev.get("fecha"), "abono": _clp(p.get("abono_clp")),
            "faltan": faltan}


def _no_cuadra(data: Any, borrador: Dict[str, Any], ef: Dict[str, Any]) -> Optional[str]:
    """Motivo por el que el presupuesto final no puede salir, o None. Cada precio debe
    seguir siendo el del catálogo; cada cifra, cuadrar; el abono, no pasar del total."""
    p = borrador["presupuesto"]
    if not p.get("lineas"):
        return "el borrador no tiene líneas"
    catalogo = {it["id"]: it for it in (data.price().get("items") or [])}
    for l in p["lineas"]:
        item = catalogo.get(l.get("id"))
        if item is None:
            return f"«{l.get('name')}» ya no está en el catálogo"
        if _clp(item.get("unit_price")) != l["unit_price"]:
            return f"el precio de «{l['name']}» cambió en el catálogo; hay que volver a cotizar"
        if not (isinstance(l.get("qty"), int) and l["qty"] > 0) or l["qty"] * l["unit_price"] != l["subtotal"]:
            return f"la línea de «{l['name']}» no cuadra"
    subtotal = sum(l["subtotal"] for l in p["lineas"])
    if subtotal != p["subtotal"] or p["subtotal"] + p["iva"] != p["total_productos"]:
        return "el subtotal del borrador no cuadra"
    if ef["despacho"] and not (config.REVIEW_MIN_SHIPPING_CLP <= ef["despacho"]
                               <= config.PRESUPUESTO_DESPACHO_MAX_CLP):
        return f"despacho de {_money(ef['despacho'], p.get('currency', 'CLP'))} parece mal escrito"
    if ef["total"] is not None and ef["abono"] > ef["total"]:
        return "el abono es mayor que el total"
    return None


def _textos_finales(data: Any, borrador: Dict[str, Any], ef: Dict[str, Any]) -> Dict[str, Any]:
    """{"presupuesto": texto, "pago": texto|None, "banco": bool}. Solo formatea."""
    from .losetas_review import bank_block
    p = borrador["presupuesto"]
    cur = p.get("currency", "CLP")
    m = lambda v: _money(v, cur)  # noqa: E731
    emitido = str(borrador.get("issued") or "")
    try:
        from datetime import date as _date
        emitido = _date.fromisoformat(emitido).strftime("%d/%m/%Y")
    except ValueError:
        pass
    out = [config.PRESUPUESTO_FINAL_ENCABEZADO.format(empresa=data.rules()["display_name"],
                                                      emitido=emitido), ""]
    for l in p["lineas"]:
        out.append(config.PRESUPUESTO_FINAL_LINEA.format(
            qty=l["qty"], nombre=l["name"], unitario=m(l["unit_price"]), subtotal=m(l["subtotal"])))
    out.append("")
    if p["precios_con_iva"]:
        out.append(config.PRESUPUESTO_FINAL_SUBTOTAL_CON_IVA.format(subtotal=m(p["subtotal"])))
    else:
        out.append(config.PRESUPUESTO_FINAL_SUBTOTAL_SIN_IVA.format(
            subtotal=m(p["subtotal"]), pct=round(p["iva_rate"] * 100), iva=m(p["iva"]),
            total_productos=m(p["total_productos"])))
    a_comuna = config.PRESUPUESTO_FINAL_A_COMUNA.format(comuna=ef["comuna"]) if ef.get("comuna") else ""
    if ef["tipo"] == "retiro":
        out.append(config.PRESUPUESTO_FINAL_RETIRO)
    elif ef["despacho"] == 0:
        out.append(config.PRESUPUESTO_FINAL_DESPACHO_GRATIS.format(a_comuna=a_comuna))
    else:
        out.append(config.PRESUPUESTO_FINAL_DESPACHO.format(a_comuna=a_comuna, monto=m(ef["despacho"])))
    if ef.get("fecha"):
        out.append(config.PRESUPUESTO_FINAL_FECHA.format(fecha=ef["fecha"]))
    out.append(config.PRESUPUESTO_FINAL_TOTAL.format(total=m(ef["total"])))
    banco = bank_block(data.knowledge())
    pago = None
    if banco and ef["abono"]:
        pago = config.PRESUPUESTO_FINAL_PAGO_CON_ABONO.format(
            abono=m(ef["abono"]), saldo=m(ef["total"] - ef["abono"]), banco=banco)
    elif banco:
        pago = config.PRESUPUESTO_FINAL_PAGO_SIN_ABONO.format(banco=banco)
    return {"presupuesto": "\n".join(out), "pago": pago, "banco": bool(banco)}


def _escribio_despues(memory: Any, client_id: str, borrador: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Mensajes en el chat posteriores a la publicación del borrador: del cliente, o del
    dueño escribiéndole a mano (api.py los guarda como turno «agent»). El acuse no cuenta."""
    turnos = memory.get_conversation(client_id, borrador.get("lead") or "")

    def cuenta(t: Dict[str, Any]) -> bool:
        return t.get("role") == "lead" or (
            t.get("role") == "agent" and
            str(t.get("text") or "").strip() != config.PRESUPUESTO_ACUSE_CLIENTE)
    desde = borrador.get("publicado")
    if desde:
        return [t for t in turnos if cuenta(t) and str(t.get("at") or "") > desde]
    # Borrador sin marca de publicación: lo posterior al último acuse.
    corte = max((i for i, t in enumerate(turnos) if t.get("role") == "agent" and
                 str(t.get("text") or "").strip() == config.PRESUPUESTO_ACUSE_CLIENTE), default=None)
    return [] if corte is None else [t for t in turnos[corte + 1:] if cuenta(t)]


def _chat_valido(borrador: Dict[str, Any]) -> bool:
    """Teléfono y chat individual bien formados, y coherentes entre sí si es @c.us."""
    telefono = re.sub(r"\D", "", borrador.get("phone") or "")
    chat_id = str(borrador.get("chat_id") or "")
    if not (8 <= len(telefono) <= 15 and re.fullmatch(r"\d{8,20}@(c\.us|lid)", chat_id)):
        return False
    return not chat_id.endswith("@c.us") or chat_id.split("@", 1)[0] == telefono


def _enviar_cliente(client_id: str, borrador: Dict[str, Any], to_phone_id: str,
                    textos: List[str]) -> Dict[str, Any]:
    """Envía los textos al chat del cliente por el mismo camino que el motor (puente de
    WhatsApp Web, humanizado). Se corta al primer fallo: el pago nunca sale sin el
    presupuesto. {"enviados": n, "error": str|None}."""
    from .whatsapp_web import WhatsAppWebSender
    telefono = re.sub(r"\D", "", borrador.get("phone") or "")
    chat_id = str(borrador.get("chat_id") or "")
    if not _chat_valido(borrador):
        return {"enviados": 0, "error": "chat del cliente inválido"}
    enviados = 0
    for texto in textos:
        try:
            r = WhatsAppWebSender().send({
                "to": telefono, "body": texto, "client_id": client_id,
                "whatsapp_from": to_phone_id, "whatsapp_chat_id": chat_id, "humanize": True})
        except Exception as exc:  # noqa: BLE001 — cualquier fallo del puente se informa al dueño
            return {"enviados": enviados, "error": str(exc)[:160] or type(exc).__name__,
                    "parcial": False}
        if r.get("status") != "sent":
            return {"enviados": enviados, "error": str(r.get("error") or "sin confirmación")[:160],
                    "parcial": bool(r.get("partial"))}
        enviados += 1
    return {"enviados": enviados, "error": None, "parcial": False}


def handle_review_message(memory: Any, message: Dict[str, Any], crm: Any = None) -> Dict[str, Any]:
    """Respuesta del dueño en el grupo de revisión de un cliente genérico.
    {"matched", "manual_review", "review_group", "presupuesto": bool (¿era sobre un
    borrador genérico?), "accion"}. Silencioso si no es sobre un borrador genérico."""
    out: Dict[str, Any] = {"matched": True, "manual_review": True, "review_group": True,
                           "presupuesto": False}
    client_id = message.get("client") or ""
    if not client_id or client_id == "losetaschile":
        return out
    lectura = _leer_dueno(message.get("text", ""))
    encontrado = buscar_borrador(memory, client_id, message.get("quoted_id", ""),
                                 message.get("quoted_text", ""))
    citado = encontrado is not None
    if not citado and (message.get("quoted_id") or message.get("quoted_text")):
        # Cita algo que no es un borrador vigente (una nota, un borrador ya desalojado):
        # nunca se reinterpreta como respuesta al pendiente de turno.
        return out
    borradores = memory.clients.get(client_id, {}).get(BUCKET) or {}
    pendientes = [(k, b) for k, b in borradores.items() if b.get("status") == _ESTADO_PENDIENTE]
    if not citado:
        # Sin citar: solo una orden reconocida, sin nada más, con un único pendiente, y si
        # aprueba, con «ok»/«aprobado» (no «si» ni 👍).
        if (not lectura["reconocido"] or lectura["no_entendido"] or not pendientes or
                (lectura["ok"] and not lectura["ok_fuerte"])):
            return out
        if len(pendientes) > 1:
            out.update(presupuesto=True, accion="varios")
            _al_grupo(memory, client_id, message, None,
                      [config.PRESUPUESTO_GRUPO_VARIOS.format(n=len(pendientes))])
            memory.save()
            return out
        encontrado = pendientes[0]
        if lectura["ok"]:
            # Un «ok» sin citar puede ser para otra conversación del grupo: nunca envía al
            # cliente. Se anota lo que traiga y se pide citar el borrador para aprobar.
            lectura = dict(lectura, ok=False, ok_fuerte=False)
    borrador_id, borrador = encontrado
    if not isinstance(borrador.get("presupuesto"), dict):
        return out
    out["presupuesto"] = True
    try:
        out["accion"] = _atender(memory, client_id, message, borrador_id, borrador, lectura, crm)
    finally:
        memory.save()
    return out


def _al_grupo(memory: Any, client_id: str, message: Dict[str, Any], borrador_id: Optional[str],
              textos: List[str]) -> int:
    """Publica en el grupo; un fallo se registra y no se reintenta (el puente puede
    responder error aunque el mensaje haya llegado)."""
    from . import whatsapp_web
    n = 0
    for texto in textos:
        try:
            r = whatsapp_web.send_group_text(client_id, message.get("to_phone_id", ""),
                                             message.get("chat_id", ""), texto)
        except (RuntimeError, ValueError) as exc:
            memory.log("presupuesto_grupo_envio_incierto", client=client_id, error=str(exc)[:300])
            break
        n += 1
        if borrador_id:
            _enlazar(memory, client_id, borrador_id, texto, r)
    return n


def _atender(memory: Any, client_id: str, message: Dict[str, Any], borrador_id: str,
             borrador: Dict[str, Any], lectura: Dict[str, Any], crm: Any) -> str:
    from .client_data import client_data
    grupo = lambda *t: _al_grupo(memory, client_id, message, borrador_id, list(t))  # noqa: E731
    estado = borrador.get("status")
    if not lectura["reconocido"] and not lectura["no_entendido"]:
        return "vacio"
    if estado == _ESTADO_ENVIADO or estado == _ESTADO_MANUAL:
        if lectura["reconocido"]:
            grupo(config.PRESUPUESTO_GRUPO_YA_ENVIADO)
        return "ya_enviado"
    if estado in (_ESTADO_ENVIANDO, _ESTADO_INCIERTO):
        grupo(config.PRESUPUESTO_GRUPO_ENVIO_INCIERTO)
        return "incierto"
    if estado == "superseded":
        grupo(config.PRESUPUESTO_GRUPO_HAY_NUEVO)
        return "hay_nuevo"
    if estado != _ESTADO_PENDIENTE:
        return "ignorado"
    if lectura["no_entendido"]:
        # Una orden a medias no se aplica: el dueño ve qué se entiende y lo reescribe.
        grupo(config.PRESUPUESTO_GRUPO_NO_ENTENDI.format(texto="; ".join(lectura["no_entendido"])))
        return "no_entendido"
    lead = borrador.get("lead")
    nuevos = [k for k, b in (memory.clients.get(client_id, {}).get(BUCKET) or {}).items()
              if b.get("lead") == lead and k != borrador_id and
              str(b.get("publicado") or "") > str(borrador.get("publicado") or "")]
    if nuevos:
        grupo(config.PRESUPUESTO_GRUPO_HAY_NUEVO)
        return "hay_nuevo"

    data = client_data(memory, client_id)
    if lectura["comuna"]:
        # La comuna llega al cliente: solo una conocida (la tabla del cliente o la del
        # borrador). «Despacho $5.000 para mañana» no termina en «Despacho a Mañana».
        conocidas = {_fold(c).lower().strip(): c for c in
                     [*(data.regla("despacho_por_comuna") or {}),
                      (borrador["presupuesto"].get("despacho") or {}).get("comuna") or ""] if c}
        comuna = conocidas.get(_fold(lectura["comuna"]).lower().strip())
        if not comuna:
            grupo(config.PRESUPUESTO_GRUPO_COMUNA_DESCONOCIDA.format(comuna=lectura["comuna"]))
            return "no_entendido"
        lectura["comuna"] = comuna
    if lectura["despacho"] and lectura["despacho"] > config.PRESUPUESTO_DESPACHO_MAX_CLP:
        grupo(config.PRESUPUESTO_GRUPO_DESPACHO_ALTO.format(
            monto=_money(lectura["despacho"], borrador["presupuesto"].get("currency", "CLP")),
            maximo=_money(config.PRESUPUESTO_DESPACHO_MAX_CLP, borrador["presupuesto"].get("currency", "CLP"))))
        return "no_entendido"
    rev = borrador.setdefault("revision", {})
    if lectura["retiro"]:
        rev.update(retiro=True, despacho=None, comuna=None)
    elif lectura["despacho"] is not None:
        rev.update(retiro=False, despacho=lectura["despacho"])
        if lectura["comuna"]:
            rev["comuna"] = lectura["comuna"]
    if lectura["fecha"]:
        rev["fecha"] = lectura["fecha"]

    ef = _efectivo(borrador)
    cur = borrador["presupuesto"].get("currency", "CLP")
    m = lambda v: _money(v, cur)  # noqa: E731
    if ef["faltan"]:
        grupo(config.PRESUPUESTO_GRUPO_FALTA.format(faltan=", ".join(
            config.PRESUPUESTO_GRUPO_FALTA_NOMBRES[f] for f in ef["faltan"])))
        return "falta"
    motivo = _no_cuadra(data, borrador, ef)
    if motivo:
        grupo(config.PRESUPUESTO_GRUPO_NO_CUADRA.format(motivo=motivo))
        return "no_cuadra"
    if not lectura["ok"]:
        resumen = config.PRESUPUESTO_GRUPO_RESUMEN.format(
            total=m(ef["total"]),
            abono=config.PRESUPUESTO_GRUPO_RESUMEN_ABONO.format(abono=m(ef["abono"])) if ef["abono"] else "",
            fecha=config.PRESUPUESTO_GRUPO_RESUMEN_FECHA.format(fecha=ef["fecha"]) if ef.get("fecha") else "")
        grupo(config.PRESUPUESTO_GRUPO_ANOTADO.format(resumen=resumen))
        return "anotado"

    despues = _escribio_despues(memory, client_id, borrador)
    if despues and borrador.get("visto_hasta") != despues[-1].get("at"):
        borrador["visto_hasta"] = despues[-1].get("at")
        grupo(config.PRESUPUESTO_GRUPO_CLIENTE_ESCRIBIO.format(
            texto=" ".join(str(despues[-1].get("text") or "").split())[:160]))
        return "cliente_escribio"

    textos = _textos_finales(data, borrador, ef)
    a_enviar = [textos["presupuesto"]] + ([textos["pago"]] if textos["pago"] else [])
    telefono = re.sub(r"\D", "", borrador.get("phone") or "")
    sin_banco = [] if textos["banco"] else [config.PRESUPUESTO_GRUPO_SIN_BANCO.format(
        abono=config.PRESUPUESTO_GRUPO_SIN_BANCO_ABONO.format(abono=m(ef["abono"]))
        if ef["abono"] else "")]
    if not data.regla("auto_envio_presupuesto_revisado"):
        borrador["status"] = _ESTADO_MANUAL
        borrador["total_final"] = ef["total"]
        memory.log("presupuesto_aprobado_manual", client=client_id, lead=lead, total=ef["total"])
        grupo(config.PRESUPUESTO_GRUPO_MANUAL.format(telefono=telefono), *a_enviar, *sin_banco)
        return "manual"
    if not _chat_valido(borrador):
        # Nada salió: el borrador sigue pendiente y el dueño le escribe al cliente él.
        grupo(config.PRESUPUESTO_GRUPO_NO_SE_PUDO.format(telefono=telefono or "?",
                                                         motivo="chat del cliente inválido"), *a_enviar)
        return "chat_invalido"

    if not lead:
        grupo(config.PRESUPUESTO_GRUPO_NO_SE_PUDO.format(telefono=telefono or "?",
                                                         motivo="borrador sin cliente asociado"), *a_enviar)
        return "chat_invalido"

    # El estado «enviando» queda en disco ANTES del puente: un segundo «ok» que llegue
    # mientras tanto, o tras una caída, no vuelve a enviar. Antes se recarga el estado:
    # otro escritor (un endpoint del dashboard) pudo guardar un snapshot viejo y no debe
    # devolver a «pendiente» un borrador que ya está saliendo.
    with _ENVIO_LOCK:
        if hasattr(memory, "reload"):
            cambios = {k: borrador[k] for k in ("revision", "visto_hasta") if k in borrador}
            memory.reload()
            fresco = (memory.clients.get(client_id, {}).get(BUCKET) or {}).get(borrador_id)
            if not fresco or fresco.get("status") != _ESTADO_PENDIENTE:
                grupo(config.PRESUPUESTO_GRUPO_ENVIO_INCIERTO)
                return "incierto"
            fresco.update(cambios)
            borrador = fresco
        borrador["status"] = _ESTADO_ENVIANDO
        borrador["total_final"] = ef["total"]
        memory.save()
    r = _enviar_cliente(client_id, borrador, message.get("to_phone_id", ""), a_enviar)
    for texto in a_enviar[:r["enviados"]]:
        if lead:
            memory.add_turn(client_id, lead, "agent", texto)
    if r["enviados"] == len(a_enviar):
        borrador["status"] = _ESTADO_ENVIADO
        borrador["enviado_at"] = _ahora()
        memory.log("presupuesto_enviado", client=client_id, lead=lead, total=ef["total"],
                   abono=ef["abono"] if textos["pago"] else 0, pago=bool(textos["pago"]))
        if crm is not None and lead:
            crm.log(client_id, lead, "quote_sent",
                    f"Presupuesto aprobado por el dueño y enviado: {m(ef['total'])}")
            crm.save()
        avisos = [config.PRESUPUESTO_GRUPO_ENVIADO.format(
            telefono=telefono, total=m(ef["total"]),
            pago=config.PRESUPUESTO_GRUPO_ENVIADO_PAGO if textos["pago"]
            else config.PRESUPUESTO_GRUPO_ENVIADO_SIN_PAGO)]
        grupo(*avisos, *sin_banco)
        return "enviado"
    # Falló (o salió solo una parte): no se reintenta nunca solo. El puente puede responder
    # error aunque el mensaje haya llegado; el dueño revisa el chat y lo manda él.
    borrador["status"] = _ESTADO_INCIERTO
    memory.log("presupuesto_envio_fallido", client=client_id, lead=lead,
               enviados=r["enviados"], error=r["error"])
    if crm is not None and lead:
        crm.log(client_id, lead, "auto_reply_failed", f"Presupuesto aprobado no enviado: {r['error']}")
        crm.save()
    grupo(config.PRESUPUESTO_GRUPO_NO_SE_PUDO.format(telefono=telefono, motivo=r["error"]),
          *a_enviar[r["enviados"]:])
    return "fallo"
