"""Presupuestos genéricos para clientes nuevos (alternativa A del diseño).

docs/diseno-presupuestos-genericos.md, secciones 3.1-3.5. El código arma el presupuesto
desde el catálogo del cliente; el modelo nunca pone un monto. El presupuesto NUNCA sale
directo al cliente final: va como borrador al grupo de revisión del dueño, y al cliente le
llega solo un acuse. El «ok» del dueño (y el envío final) es el PR 3.

PoolEdge («losetaschile») no pasa por aquí: tiene su flujo propio en losetas_*.py.

Piezas:
- `activos`          — ¿el interruptor `presupuestos_activos` está encendido para el cliente?
- `desde_mensaje`    — extrae el pedido del mensaje y arma el presupuesto (o None).
- `armar`            — el cálculo, puro: líneas, IVA, despacho, mínimo, abono, stock, unmatched.
- `formatear_borrador` — el texto del grupo (solo dibuja, plantillas en config).
- `enviar_a_revision`  — publica el borrador en el grupo y lo guarda para el PR 3.

Las reglas se leen por NOMBRE con `client_data.regla()`. Mientras el PR 1 no registre una
regla en `config.REGLAS_CLIENTE_DEFAULT`, se usa el default neutro acordado en el contrato
(`_SIN_REGISTRO`): esto es un puente, no política — cuando la regla existe manda config.
"""
from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from typing import Any, Dict, List, Optional

from . import config
from .quotes import (_PRICE_INTENT_RE, _fold, _money, _name_pattern, compute_quote,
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


def _alias(pricing: Dict[str, Any], skus: Dict[str, str]) -> List[Dict[str, Any]]:
    """Nombres por los que se reconoce cada ítem, en orden de preferencia: nombre completo,
    SKU, y prefijos del nombre que aparecen en UN solo ítem del catálogo («taladro» si hay un
    solo taladro). Un prefijo ambiguo («martillo» con dos martillos) no matchea nada."""
    items = pricing.get("items") or []
    folded = [_fold(it["name"]).lower() for it in items]
    full = [{"id": it["id"], "name": it["name"]} for it in items]
    by_sku = [{"id": it["id"], "name": skus[it["name"]]} for it in items if skus.get(it["name"])]
    short: List[Dict[str, Any]] = []
    for it in items:
        words = it["name"].split()
        for n in range(len(words) - 1, 0, -1):
            prefix = " ".join(words[:n])
            last = _fold(words[n - 1]).lower()
            if len(_fold(prefix)) < 4 or last in _RELLENO:
                continue
            pattern = _name_pattern(prefix)
            if sum(1 for name in folded if pattern.search(name)) == 1:
                short.append({"id": it["id"], "name": prefix})
    return full + by_sku + short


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


def _entrega(textos: List[str], tabla: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """Retiro o despacho, y la comuna. Lee del más reciente al más antiguo: lo último que
    dijo el cliente manda. La comuna se reconoce contra la tabla (sin tildes ni mayúsculas);
    sin tabla, se toma la frase «despacho a X» solo para mostrarla (el monto queda por
    confirmar)."""
    tipo: Optional[str] = None
    comuna: Optional[str] = None
    claves = sorted(((_fold(c).lower().strip(), c) for c in tabla), key=lambda kc: -len(kc[0]))
    for texto in reversed(textos):
        original = unicodedata.normalize("NFC", texto or "").lower()
        t = _fold(original)
        # Mismo largo ⇒ los índices calzan y la comuna se muestra con su tilde/ñ.
        visible = original if len(original) == len(t) else t
        if comuna is None:
            for folded, original in claves:
                if folded and re.search(r"\b" + re.escape(folded) + r"\b", t):
                    comuna = original
                    break
        if comuna is None:
            m = _COMUNA_LIBRE_RE.search(t)
            palabras = []
            for palabra in (visible[m.start(1):m.end(1)].split() if m else []):
                if _fold(palabra) in _NO_COMUNA:
                    break
                palabras.append(palabra)
            if palabras and not _RETIRO_RE.search(_fold(" ".join(palabras))):
                comuna = " ".join(palabras).title()
        if tipo is None:
            if _RETIRO_RE.search(t):
                tipo = "retiro"
            elif _ENTREGA_RE.search(t) or comuna:
                tipo = "despacho"
        if tipo and (comuna or tipo == "retiro"):
            break
    if tipo == "retiro":
        comuna = None
    elif comuna and tipo is None:
        tipo = "despacho"
    return {"tipo": tipo, "comuna": comuna}


def extraer(data: Any, message: str) -> Dict[str, Any]:
    """{"pedido": [{"id","qty"}], "unmatched": [texto]} del mensaje, contra el catálogo:
    nombre completo, SKU y nombre corto único. Mismo gate que `extract_request`: cantidad
    explícita o intención de precio; una mención suelta no es un pedido."""
    pricing = data.price()
    if not pricing.get("items"):
        return {"pedido": [], "unmatched": []}
    aliases = {"items": _alias(pricing, _skus(data))}
    msg = _fold(message or "").lower()
    if not msg.strip():
        return {"pedido": [], "unmatched": []}
    # Por segmento («2 TAL-001, 3 DES-002»): sobre el mensaje entero `extract_request` toma
    # el número más a la izquierda que cierre la expresión, y un SKU con dígitos («001»)
    # pasaba por cantidad. «precio» solo abre el gate en el segmento; el gate real es abajo.
    explicito = False
    candidatos: List[Dict[str, Any]] = []
    for seg in _SEGMENTOS.split(msg):
        encontrados = extract_request(seg, aliases)
        explicito = explicito or bool(encontrados)
        candidatos += encontrados or extract_request("precio " + seg, aliases)
    candidatos += extract_request(msg, aliases) or extract_request("precio " + msg, aliases)
    if not explicito and not _PRICE_INTENT_RE.search(msg):
        return {"pedido": [], "unmatched": []}
    pedido: List[Dict[str, Any]] = []
    vistos = set()
    for req in candidatos:
        if req["id"] not in vistos:     # segmento antes que mensaje entero; alias específico antes
            vistos.add(req["id"])
            pedido.append(req)
    return {"pedido": pedido, "unmatched": _no_encontrado(message, aliases["items"]) if pedido else []}


# --- cálculo (puro) -----------------------------------------------------------------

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
    pricing = dict(data.price())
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
    elif gratis_desde and total_productos >= gratis_desde:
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
    textos = [str(t.get("text") or "") for t in (history or [])[-8:] if t.get("role") == "lead"]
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
    borradores[group_message_id] = dict(borrador, status="pending")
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
    try:
        from .whatsapp_web import send_group_text
        enviado = send_group_text(client_id, to_phone_id, group_id, texto)
    except (RuntimeError, ValueError) as exc:
        if config.REVIEW_GROUP_UNCONFIRMED_MARK in str(exc):
            firmas[lead_key] = firma    # pudo llegar: no se repite sin que alguien lo mire
        return {"status": "error", "text": texto,
                "motivo": config.PRESUPUESTO_ENVIO_FALLIDO_MOTIVO.format(error=str(exc)[:160])}
    firmas[lead_key] = firma
    guardar_borrador(memory, client_id, enviado["id"], {
        "lead": lead_key, "name": nombre, "phone": telefono, "chat_id": chat_id or "",
        "presupuesto": presupuesto, "issued": emitido, "text": texto})
    return {"status": "accepted", "id": enviado["id"], "ack": enviado.get("ack"), "text": texto}
