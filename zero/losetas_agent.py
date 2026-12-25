"""Agente de PoolEdge: el modelo conduce la conversación; el código ejecuta y protege.

Diego, 2026-11-20: «no hay que seguir un orden, hay que entender la conversación y
responder en base a eso». El flujo anterior respondía con pasos fijos antes de que
el modelo leyera el mensaje y lo recortaba a 1.600 caracteres de ficha y 6 turnos.
Aquí el modelo ve el chat completo —también lo que el equipo escribió a mano— y la
ficha completa, y devuelve una respuesta más las acciones que quiere.

El código conserva lo que no puede fallar:

- Las cifras del presupuesto las calcula el código y el borrador va al grupo
  interno; al cliente no le llega un presupuesto automático.
- La dirección, el mapa, el catálogo y la gama los pone el código, no el modelo.
- `revisar_respuesta` bloquea montos que no están en la lista, direcciones
  inventadas, plazos sin respaldo, nombres del cliente, avisos de «lo reviso»,
  menús numerados y la palabra «bot». Un bloqueo se corrige una vez; si persiste,
  el mensaje queda en Atención sin responder (silencio antes que error).

`responder` devuelve el mismo `res` que consumía el orquestador del flujo anterior,
así el envío, el grupo de revisión y las comprobaciones de toma manual no cambian.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

from . import consumo, planes
from .alerts import notify_owner
from .planes import TopeDiarioAlcanzado  # noqa: F401 — se importa desde aquí
from .config import (LOSETASCHILE_AGENT, LOSETASCHILE_CIERRES_SIN_RESPUESTA, LOSETASCHILE_SALUDO_ANUNCIO,
                     LOSETASCHILE_SALUDO_ANUNCIO_PREGUNTA, LOSETASCHILE_BORDER_MODELS, LOSETASCHILE_PAVER_PRICE_IDS,
                     LOSETASCHILE_PRICE_ID_CONTRAESQUINA, LOSETASCHILE_PRICE_ID_CURVA,
                     LOSETASCHILE_PRICE_ID_EXTENSION, LOSETASCHILE_CATALOG_PDF_PRICES,
                     LOSETASCHILE_VALORES_EN_CATALOGO)
from .losetas_calculo import calcular_bordes
from .losetas_color import COLOR_CATALOG_IMAGE_PATH
from .losetas_polls import FACTORY_ADDRESS, FACTORY_MAP_URL
from .quotes import compute_quote, normalize_pricing
from .whatsapp_format import separate_agent_question
from .whatsapp_greeting import hola_greeting

UBICACION = f"Nuestra fábrica está en {FACTORY_ADDRESS}.\nUbicación en Maps: {FACTORY_MAP_URL}"

# Modelos de borde que el agente puede cotizar (nombre visible → datos en config).
BORDES = {nombre: datos["borde"] for nombre, datos in LOSETASCHILE_BORDER_MODELS.items()}
EXTENSION = LOSETASCHILE_PRICE_ID_EXTENSION
# Kg por pieza de la hoja PRECIOS PRODUCTOS del Excel de Diego (2026-11-22) y de la lista
# del cotizador (02-12-2026). Sin peso de alguna pieza del pedido, no se informa el total.
PESO_KG = {"borde-recto-nariz-50x50": 15, "borde-ballena-50x40": 13,
           "borde-ballena-nariz-50x50": 15, "esquina-piscina-50x50": 13,
           "esquina-borde-ballena-50x40": 12, "esquina-ballena-nariz-50x50": 15,
           LOSETASCHILE_PRICE_ID_CURVA: 6, LOSETASCHILE_PRICE_ID_CONTRAESQUINA: 12,
           EXTENSION: 13}
PASTELONES = sorted(LOSETASCHILE_PAVER_PRICE_IDS)

ESQUEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["mensaje", "acciones"],
    "properties": {
        "mensaje": {"type": "string",
                    "description": "Texto para el cliente. Vacío si solo se deriva sin responder."},
        "acciones": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["tipo"],
                "properties": {
                    "tipo": {"type": "string", "enum": [
                        "catalogo_bordes", "catalogo_pastelones", "gama_colores", "ubicacion",
                        "presupuesto_bordes", "presupuesto_pastelones", "derivar"]},
                    "modelo": {"type": "string"},
                    "largo_m": {"type": "number"},
                    "ancho_m": {"type": "number"},
                    "forma": {"type": "string", "enum": ["rectangular", "romana", "romana simple", "riñon", "otra"]},
                    "recorrido_curva_m": {"type": "number",
                                          "description": "Romana: metros de la escala curva si el cliente los dio"},
                    "m2": {"type": "number"},
                    "corridas_extension": {"type": "integer",
                                           "description": "Corridas de extensión alrededor del borde; 0 si solo borde"},
                    "color": {"type": "string"},
                    "entrega": {"type": "string",
                                "description": "«retiro», o la dirección o el enlace de ubicación de despacho que dio el cliente"},
                    "motivo": {"type": "string"},
                },
            },
        },
    },
}

INSTRUCCIONES = """Eres parte del equipo de ventas de PoolEdge y atiendes su WhatsApp. PoolEdge es una
fábrica de bordes de piscina y pastelones de hormigón en La Pintana, Santiago, que vende directo
de fábrica.

Tu trabajo es entender la conversación y responder lo que el cliente necesita, como lo haría una
persona del equipo. No sigues un orden de preguntas: lees todo el chat, ves qué falta y actúas.

Cómo escribes (así atiende el dueño, Diego):
- Escribe como en un chat chileno, de usted. Contesta primero lo que preguntó.
  Si basta un dato, termina ahí. «¿Cambia el precio según el color?» → «No, vale lo mismo».
  Sin presentación, frases de vendedor, punto y coma ni cierre de cortesía automático.
- Una idea por mensaje. Normalmente bastan unas pocas palabras. Si preguntan dos cosas,
  responde ambas separadas por una línea en blanco y no agregues otra pregunta.
  Si hay más dudas, agrupa las relacionadas en líneas breves. No cortes una explicación
  necesaria. Usa como máximo dos bloques de texto.
- Corto no es incompleto: si pide un dato (medida, peso, plazo, despacho), dalo
  entero, con su unidad. Lo que sabes de la ficha y del chat se usa; no lo omitas por abreviar.
- Mientras no tenga presupuesto, termina con la pregunta del siguiente dato para cotizarle,
  en el segundo bloque, separada por una línea en blanco. Si ya tiene presupuesto o solo
  conversa, no conviertas cada respuesta en una pregunta.
  Ejemplo si solo falta el destino para cotizar el despacho:
  «Sí, hacemos despachos.

  ¿Cuál sería su ubicación?»
- No repitas lo que acaba de decir. Si dio las medidas y falta la forma, basta
  «¿Es rectangular o romana?». Si falta la entrega, «¿Necesita despacho o retira usted?».
  «Perfecto» sirve al acordar algo, no como prefijo habitual. Evita «estimado» de rutina.
- Nunca uses el nombre. Si solo saluda o si corresponde devolver el saludo, usa «SALUDO
  DE AHORA» en su propia línea. En plena conversación o ante una pregunta directa,
  ve al punto. No saludes de nuevo.
- Cuando ofreces opciones (modelos, por ejemplo), ponlas una por línea con «• », en un
  párrafo aparte después de la pregunta. Sin números ni «responda con el número».
- No empieces cada mensaje con «Gracias»; agradece solo cuando el cliente da algo que lo
  amerite, y varía la forma.
- Nunca digas que eres un bot, un asistente virtual o una IA.
- No anuncies revisiones ni esperas: nada de «lo reviso», «le confirmo», «una persona del
  equipo», «quedó pendiente», «un momento». Si no puedes responder algo, usa la acción
  «derivar» y no lo menciones.
- Pide un solo dato por mensaje y nunca un dato que el chat ya tiene. Los clientes suelen mandar
  las medidas antes de que se las pidan.

Cómo lees el chat:
- «POOLEDGE:» son mensajes del equipo, a veces escritos a mano por el dueño. Lo que ahí se
  prometió o se dijo vale; no lo contradigas ni lo repitas.
- Si el cliente mandó varios mensajes seguidos, considera todos antes de responder.
- Si el último mensaje de POOLEDGE ya respondió lo que el cliente pregunta, no repitas.
- Cada mensaje trae su fecha. Si el cliente vuelve después de horas o días con un saludo o
  «quiero más información», es una consulta nueva: respóndela como tal. Un pedido o presupuesto
  de antes ya lo tiene el equipo; no lo vuelvas a calcular.
- «mensaje» nunca va vacío cuando el cliente saluda, pregunta algo o pide información.
- Si el mensaje del cliente lleva más de una hora sin respuesta (mira las fechas), empieza con
  «Disculpe la demora.» en la misma línea que la primera respuesta.

Solo para una cotización en curso, sin pedir datos ya conocidos:
producto (bordes o pastelones) → catálogo → modelo que le interesó → medidas → si es
rectangular o romana → si quiere solo el borde o también extensión → retiro o despacho (ubicación)
→ color (con la gama) → presupuesto.

Cómo responde Diego a lo típico:
- «¿De dónde son?»: «Somos de Santiago» con la acción «ubicacion». La dirección de la
  fábrica se manda una vez por chat. Si para cotizar falta saber dónde entregar, la pregunta
  que sigue es «¿De qué comuna es usted, para ver si llegamos con nuestros despachos?».
- «¿Qué borde me recomienda?»: «El recto con nariz es el que más se vende».
  Si pide comparar, el ballena es más levantado y más fácil de instalar. El recto es liso
  en su superficie. La elección es del cliente.
- Catálogo: va en tu primera respuesta del chat (bordes, o pastelones si habla de eso). Si
  no lo pides, el sistema lo agrega igual; no digas «le envío el catálogo» si ya se envió.
- Valores: si pregunta precios («¿qué valor tienen?», «¿cuánto sale el ballena?»), responde solo
  «Los valores están en el catálogo que le envié.», sin pregunta después. El sistema envía el
  catálogo antes de tu mensaje si aún no lo tenía. Nunca escribas el precio de un producto,
  aunque insista. Si además pregunta otra cosa, responde eso en otro bloque. El costo del
  despacho no está en el catálogo, y un presupuesto por su piscina sigue el camino normal.
- Extensión: si el cliente la menciona, o tiene pasto o tierra alrededor, pregunta si quiere
  solo el borde o también una corrida de extensión (con una corrida queda cerca de un metro de
  superficie con el borde). Pon las corridas en «corridas_extension» de presupuesto_bordes; el
  sistema calcula las piezas. Si pide una cantidad suelta de extensiones (no corridas), deriva.
- Si no ofrecemos lo pedido, dilo sin enumerar alternativas. Si solo preguntan si
  instalamos, incluso al inicio, responde exactamente «No ofrecemos instalación.»
  «¿Ponen los bordes?» significa lo mismo. Sin saludo, preguntas ni acciones.
  Si además preguntan otra cosa, responde también a esa consulta en otro bloque.
  Explica el montaje solo si preguntan cómo hacerlo.
- Escriben con errores («verdes de pisina», «Gtis»): entiende lo que quisieron decir.

Qué haces según lo que pide (son ejemplos, no un guion):
- El cliente solo saluda y el chat tiene datos de antes (medidas, modelo): saluda y pregunta si
  sigue con ese proyecto o en qué le puede ayudar; no des esos datos por confirmados.
- Llega solo un saludo o «quiero más información» de un anuncio: saluda, pregunta las medidas
  de la piscina y manda el catálogo de bordes (acción catalogo_bordes). Si ya habló de
  pastelones, el de pastelones.
- Pregunta dónde están o la dirección: acción «ubicacion». El sistema agrega al final la
  dirección y el mapa; tú no escribas la dirección ni digas «nuestra fábrica está en».
- Pregunta colores, o ya eligió modelo y falta el color: acción «gama_colores». La imagen
  sale con tu «mensaje» como texto: si falta el color, pregunta cuál prefiere.
- El mínimo de $200.000 para despacho menciónalo solo si el cliente pide despacho y el pedido
  es chico (pocas piezas). Si no pidió despacho, no le digas que su pedido es para retiro. Una
  piscina completa con bordes ya lo supera: no lo menciones.
- Si el chat ya muestra «POOLEDGE: Catálogo …» de ese producto, no lo mandes de nuevo salvo que
  el cliente lo pida.
- Ya hay producto, modelo, forma y medidas de la piscina (bordes), o modelo y m²
  (pastelones), más el color y si retira o necesita despacho: acción presupuesto_bordes o
  presupuesto_pastelones con los datos. Úsala solo cuando el NUEVO MENSAJE entrega o cambia uno
  de esos datos, nunca para repetir un presupuesto que ya se hizo. El sistema calcula las piezas y el total y el equipo
  envía el presupuesto; tú no escribas cantidades ni totales. En «mensaje», una frase breve
  para que sepa qué sigue, por ejemplo «Le preparo el presupuesto».
- Forma de la piscina: rectangular, romana (con escala romana en un extremo), romana simple
  (un extremo redondeado, sin escala) o riñón. Si el cliente dice «romana» y no queda claro si
  tiene escala, pregúntale si tiene escalera romana o solo un extremo redondo. Con
  cualquiera de esas formas, medidas (largo y ancho) y modelo, usa presupuesto_bordes con esa
  «forma»; el sistema aplica la regla de cada una (curvas, contraesquinas, esquinas). En
  romana, si el cliente dio cuánto mide la escala curva, ponlo en «recorrido_curva_m».
  La extensión se calcula solo en rectangular: en romana o riñón con extensión, deriva.
- Si la piscina tiene otra forma (en L, ovalada, irregular): pide una foto y deriva.
- Si falta algo para el presupuesto, pídelo de forma natural.
- Si corrige cantidades de un presupuesto emitido, distingue cantidades finales de unidades
  adicionales. Si es ambiguo, pregunta «¿Cuántas unidades quiere en total?». Con la aclaración,
  deriva la enmienda del mismo pedido al equipo, sin generar otro presupuesto.
- Si elige retiro, deja de pedir dirección de despacho. Si necesita el peso para su vehículo
  o una transportista, usa el peso que figura en su cotización vigente. Si falta, deriva.
- Para transporte externo distingue el traslado hasta la agencia del flete de la transportista.
  Si el cliente ya tiene el peso y pregunta por el traslado a su agencia, pregunta qué empresa
  eligió si falta ese dato. No extrapoles cobros de otro pedido.
- Una fecha solicitada es una preferencia. Solo confirma una entrega si el equipo ya confirmó
  esa fecha para ese pedido. Ante una solicitud de confirmación sin respaldo, deriva.
- Si pide cotizar productos con despacho, primero pide el próximo dato del producto que
  falte. Si solo falta el destino o pregunta por el costo del flete sin darlo, pide
  su ubicación actual de WhatsApp o la dirección para ponerla en el GPS, con la forma amable
  de Diego: «¿Cuál sería su ubicación?». Nunca en imperativo («Me manda…», «Envíeme…»).
  Sin eso no hay presupuesto con despacho.
- «[location] https://www.google.com/maps?q=…» en el chat es la ubicación que compartió el
  cliente: úsala como lugar de entrega (en «entrega», el enlace tal cual).
- En «modelo» usa solo un modelo que el cliente eligió con claridad. Si nombra uno que no está en
  la lista o es ambiguo, pregúntale cuál de los de la lista quiere.

Lo que nunca haces:
- No calculas cantidades de piezas, metros ni totales.
- No inventas precios, descuentos, stock, colores disponibles, plazos, fechas, garantía,
  cobertura o costo de despacho a un lugar específico, medios de pago, ni instrucciones de
  instalación. Solo usas lo que dice la ficha o la lista de precios, con sus mismas palabras.
- No ofreces instalación ni descuentos.
Si el cliente pide algo de eso y la ficha no lo trae, usa «derivar» con el motivo.

Responde solo con el JSON del esquema."""


_CHILE = ZoneInfo("America/Santiago")
_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def _fecha(valor: Any) -> str:
    """«20/11 22:31» en hora de Chile; vacío si el turno no trae fecha."""
    try:
        momento = datetime.fromisoformat(str(valor or ""))
    except ValueError:
        return ""
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.astimezone(_CHILE).strftime("%d/%m %H:%M")


def _turnos(history: List[Dict[str, Any]], limite: int) -> str:
    # Con fecha: así el modelo distingue un pedido de ayer de una consulta nueva.
    lineas = []
    for turn in history[-limite:]:
        texto = " ".join(str(turn.get("text") or "").split())
        if not texto:
            continue
        quien = "CLIENTE" if turn.get("role") == "lead" else "POOLEDGE"
        fecha = _fecha(turn.get("at"))
        lineas.append(f"[{fecha}] {quien}: {texto[:1500]}" if fecha else f"{quien}: {texto[:1500]}")
    return "\n".join(lineas)


def _lista_precios(pricing: Dict[str, Any]) -> str:
    return "\n".join(f"- {item.get('name') or item.get('id')}: ${round(item['unit_price']):,}".replace(",", ".")
                     for item in pricing.get("items", []) if item.get("unit_price"))


def _sin_valor_en_catalogo(pricing: Dict[str, Any]) -> str:
    """Productos de la lista cuyo precio no viene impreso en los catálogos PDF."""
    impresos = {pid for precios in LOSETASCHILE_CATALOG_PDF_PRICES.values() for pid in precios}
    return "\n".join(f"- {item.get('name') or item.get('id')}" for item in pricing.get("items", [])
                     if item.get("unit_price") and item.get("id") not in impresos)


def sistema(knowledge: str, pricing: Dict[str, Any], saludo: str) -> str:
    return (INSTRUCCIONES.replace("{saludo}", saludo) +
            "\n\nMODELOS DE BORDE (usa exactamente uno de estos nombres en «modelo»):\n" +
            "\n".join(f"- {nombre}" for nombre in BORDES) +
            "\n\nMODELOS DE PASTELÓN (usa exactamente uno de estos nombres en «modelo»):\n" +
            "\n".join(f"- {nombre}" for nombre in PASTELONES) +
            "\n\nLISTA DE PRECIOS (solo para tu contexto; no la escribas al cliente. CLP por unidad, IVA incluido):\n" +
            _lista_precios(pricing) +
            "\n\nSIN VALOR EN EL CATÁLOGO (si preguntan el valor de uno de estos, no digas que está en "
            "el catálogo: usa «derivar»):\n" + (_sin_valor_en_catalogo(pricing) or "(ninguno)") +
            "\n\nFICHA DEL NEGOCIO:\n" + (knowledge or "(sin ficha)"))


# --- revisión de la respuesta antes de enviarla -----------------------------------

_AVISOS = re.compile(
    r"\b(?:lo|la|le)\s+(?:reviso|revisamos|confirmo|confirmamos|consulto|averiguo)\b"
    r"|\bpersona\s+del\s+equipo\b|\bel\s+equipo\s+(?:le|te)\s+(?:confirma|escribe|contacta|responde)"
    r"|\bqued[oó]\s+pendiente\b|\bun\s+momento\b|\bvoy\s+a\s+revisar\b"
    r"|\brecib[ií]\s+(?:su|tu)\s+(?:mensaje|consulta)\b", re.IGNORECASE)
_BOT = re.compile(r"\b(?:bot|chatbot|asistente\s+virtual|inteligencia\s+artificial)\b", re.IGNORECASE)
_MENU = re.compile(r"(?m)^\s*\d\s*[.)-]\s+\S|responda\s+con\s+el\s+n[uú]mero", re.IGNORECASE)
_MONTO = re.compile(r"\$\s?(\d{1,3}(?:[.,]\d{3})+|\d+)")
_DIRECCION = re.compile(
    r"\b(?:av(?:enida)?\.?|calle|pasaje|camino|ruta)\s+[A-ZÁÉÍÓÚÑ][\wáéíóúñ]*(?:\s+[\wáéíóúñ]+){0,4}\s+\d{2,5}\b",
    re.IGNORECASE)
_PLAZO = re.compile(r"\b\d+\s*(?:a\s*\d+\s*)?(?:d[ií]as?|semanas?|horas?)\b", re.IGNORECASE)
_PALABRAS_CANTIDAD = re.compile(r"\b\d+\s*(?:bordes?|esquinas?|piezas?|pastelones?|unidades)\b",
                                re.IGNORECASE)


def demasiado_larga(texto: str) -> bool:
    """El texto sin las líneas de opciones supera el largo que fijó Diego."""
    prosa = "\n".join(l for l in (texto or "").splitlines() if not l.strip().startswith("•"))
    return len(" ".join(prosa.split())) > int(LOSETASCHILE_AGENT.get("max_caracteres") or 10**6)


def revisar_respuesta(texto: str, *, knowledge: str, pricing: Dict[str, Any],
                      nombres: List[str]) -> List[str]:
    """Problemas que impiden enviar `texto`; vacío si puede salir."""
    problemas = []
    if not texto.strip():
        return problemas
    ficha = " ".join((knowledge or "").split()).casefold()
    if _AVISOS.search(texto):
        problemas.append("anuncia una revisión o espera; si no puede responder, use la acción derivar y no lo diga")
    if _BOT.search(texto):
        problemas.append("se presenta como bot o IA")
    if _MENU.search(texto):
        problemas.append("usa un menú numerado")
    precios = {round(item["unit_price"]) for item in pricing.get("items", []) if item.get("unit_price")}
    for match in _MONTO.finditer(texto):
        valor = int(re.sub(r"\D", "", match.group(1)))
        if valor not in precios and match.group(0).replace(" ", "") not in ficha.replace(" ", ""):
            problemas.append(f"el monto {match.group(0)} no está en la lista de precios ni en la ficha")
    for match in _DIRECCION.finditer(texto):
        if match.group(0).casefold() not in ficha and "granados" not in match.group(0).casefold():
            problemas.append(f"escribe una dirección ({match.group(0)}); use la acción ubicacion")
    for match in _PLAZO.finditer(texto):
        if " ".join(match.group(0).split()).casefold() not in ficha:
            problemas.append(f"promete un plazo ({match.group(0)}) que no está en la ficha")
    if _PALABRAS_CANTIDAD.search(texto):
        problemas.append("escribe una cantidad de piezas; las calcula el sistema con la acción de presupuesto")
    for nombre in nombres:
        nombre = (nombre or "").strip()
        if len(nombre) >= 3 and re.search(rf"\b{re.escape(nombre)}\b", texto, re.IGNORECASE):
            problemas.append("usa el nombre del cliente")
            break
    return problemas


# --- acciones --------------------------------------------------------------------

def _medida(valor: Any) -> Optional[Decimal]:
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, TypeError):
        return None
    return numero if 0 < numero <= 50 else None


def presupuesto_bordes(accion: Dict[str, Any], pricing: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Plan y presupuesto de productos; None si falta algo o el caso no se calcula solo.

    Las cantidades salen de `losetas_calculo` (reglas del cotizador del dueño); los
    precios, de la lista. Un producto sin precio en la lista deja el presupuesto en None.
    """
    calculo = calcular_bordes(modelo=str(accion.get("modelo") or ""),
                              forma=str(accion.get("forma") or ""),
                              largo_m=accion.get("largo_m"), ancho_m=accion.get("ancho_m"),
                              corridas_extension=accion.get("corridas_extension") or 0,
                              recorrido_curva_m=accion.get("recorrido_curva_m"))
    if calculo is None:
        return None
    lineas, notas = calculo["lineas"], list(calculo["notas"])
    borde = LOSETASCHILE_BORDER_MODELS[calculo["modelo"]]["borde"]
    plan = {"width": calculo["ancho"], "length": calculo["largo"], "shape": calculo["forma"],
            "straight": next(l["qty"] for l in lineas if l["id"] == borde),
            "corners": sum(l["qty"] for l in lineas if l["id"].startswith("esquina-")),
            "border_id": borde, "extension": calculo["extension"]["comprar"],
            "review_notes": notas}
    peso = peso_total(lineas)
    if peso:
        notas.append(f"Peso estimado: {peso:,} kg.".replace(",", "."))
    quote = compute_quote(pricing, lineas)
    if not quote or quote.get("unmatched") or not quote.get("total"):
        return None
    quote["shipping_pending"] = True
    quote["delivery_detail"] = _entrega(accion)
    quote["review_notes"] = notas
    return {"plan": plan, "quote": quote}


def motivo_sin_presupuesto(accion: Dict[str, Any], pricing: Dict[str, Any]) -> str:
    """Por qué no salió el presupuesto de bordes, para que el equipo lo vea en Atención."""
    calculo = calcular_bordes(modelo=str(accion.get("modelo") or ""),
                              forma=str(accion.get("forma") or ""),
                              largo_m=accion.get("largo_m"), ancho_m=accion.get("ancho_m"),
                              corridas_extension=accion.get("corridas_extension") or 0,
                              recorrido_curva_m=accion.get("recorrido_curva_m"))
    if calculo is None:
        if accion.get("forma") in ("romana", "romana simple", "riñon") and accion.get("corridas_extension"):
            return f"Piscina {accion['forma']} con extensión: calcular a mano"
        if accion.get("forma") == "riñon":
            return "Riñón: va con borde de 50x50; el ballena 50x40 no corresponde"
        return "Datos de presupuesto de bordes incompletos o forma no calculable"
    precios = {item.get("id") for item in pricing.get("items") or [] if item.get("unit_price")}
    faltan = sorted({l["id"] for l in calculo["lineas"]} - precios)
    if faltan:
        return "Sin precio en la lista para: " + ", ".join(faltan)
    return "Presupuesto de bordes no cuadró"


def peso_total(lineas: List[Dict[str, Any]]) -> Optional[int]:
    """Kilos del pedido, solo si se conoce el peso de todas las piezas con peso propio."""
    total = 0
    for linea in lineas:
        if linea["id"] not in PESO_KG:
            return None
        total += PESO_KG[linea["id"]] * linea["qty"]
    return total


def presupuesto_pastelones(accion: Dict[str, Any], pricing: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    modelo = str(accion.get("modelo") or "")
    price_id = LOSETASCHILE_PAVER_PRICE_IDS.get(modelo)
    try:
        m2 = Decimal(str(accion.get("m2")))
    except (InvalidOperation, TypeError):
        return None
    if not price_id or not 0 < m2 <= 5000:
        return None
    unit = next((item["unit_price"] for item in pricing.get("items", [])
                 if item.get("id") == price_id), None)
    return {"model": modelo, "area_m2": format(m2.normalize(), "f"),
            "color": (accion.get("color") or None), "delivery_detail": _entrega(accion),
            "unit_price": unit, "price_id": price_id}


def _entrega(accion: Dict[str, Any]) -> Optional[str]:
    entrega = " ".join(str(accion.get("entrega") or "").split())
    if not entrega:
        return None
    if entrega.casefold().startswith("retiro"):
        return f"Retiro en fábrica: {FACTORY_ADDRESS}"
    return f"Despacho: {entrega[:200]}"


# --- llamada al modelo -----------------------------------------------------------

# Separa el historial (estable entre mensajes de un mismo chat) de lo nuevo, para cachearlo.
_CORTE_CACHE = "\n\nSALUDO DE AHORA:"


# «SALUDO DE AHORA» es una etiqueta interna del prompt; el modelo a veces la copia tal cual
# (Opus 5.5, 4 de 10 en la prueba del 2026-12-22). Se come también el saludo si viene detrás.
_ETIQUETA_SALUDO = re.compile(
    r"[«\"“*]*\bSALUDO\s+DE\s+AHORA\b[»\"”*]*[ \t]*:?[ \t]*"
    r"(?:[«\"“]?\s*hola,?\s+buen(?:os\s+d[ií]as|as\s+tardes|as\s+noches)[»\"”]?)?", re.IGNORECASE)


def _sin_etiqueta_saludo(salida: Dict[str, Any], saludo: str) -> Dict[str, Any]:
    """Cambia la etiqueta interna por el saludo real, antes de revisar y enviar."""
    mensaje = str(salida.get("mensaje") or "")
    if not _ETIQUETA_SALUDO.search(mensaje):
        return salida
    logging.warning("agente PoolEdge: etiqueta interna de saludo en la respuesta; corregida")
    primero = _ETIQUETA_SALUDO.sub(lambda _: saludo, mensaje, count=1)
    return {**salida, "mensaje": _ETIQUETA_SALUDO.sub("", primero).strip()}


def _bloques_usuario(user: str) -> List[Dict[str, Any]]:
    """El mismo texto, en dos bloques: el historial con marca de caché y el resto sin ella.

    El modelo lee exactamente el mismo texto (los bloques se concatenan); solo cambia el
    cobro: lo ya visto del chat se lee de la caché (~1/20 del precio de entrada) en vez de
    pagarse completo en cada mensaje. Sin el corte (o sin historial) va en un solo bloque."""
    corte = user.rfind(_CORTE_CACHE)
    if corte <= 0:
        return [{"type": "text", "text": user}]
    return [{"type": "text", "text": user[:corte], "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": user[corte:]}]


def _system_con_cache(system: str) -> List[Dict[str, Any]]:
    """El manual del agente, cacheado con el TTL de la config (1 h: es igual para todos los chats)."""
    cache: Dict[str, Any] = {"type": "ephemeral"}
    ttl = str(LOSETASCHILE_AGENT.get("cache_ttl") or "")
    if ttl == "1h":
        cache["ttl"] = "1h"
    return [{"type": "text", "text": system, "cache_control": cache}]


def _llamar_claude(system: str, user: str) -> Dict[str, Any]:
    """Una llamada a Claude con salida JSON; levanta si no hay respuesta usable."""
    import anthropic  # perezoso: solo en el camino real

    cfg = LOSETASCHILE_AGENT
    key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("Falta ANTHROPIC_API_KEY para el agente")
    planes.verificar_tope("losetaschile")  # tope del plan (a_medida; override = LOSETASCHILE_AGENT)
    client = anthropic.Anthropic(api_key=key, base_url="https://api.anthropic.com",
                                 timeout=float(cfg["timeout_s"]), max_retries=1)
    try:
        msg = client.messages.create(
            model=cfg["model"], max_tokens=int(cfg["max_tokens"]),
            system=_system_con_cache(system),
            messages=[{"role": "user", "content": _bloques_usuario(user)}],
            output_config={"effort": cfg["effort"],
                           "format": {"type": "json_schema", "schema": ESQUEMA}},
        )
    except Exception as exc:
        if consumo.es_falta_de_saldo(exc):
            notify_owner("⚠️ El agente de PoolEdge se quedó sin saldo en Anthropic: carga saldo en "
                         "console.anthropic.com. Mientras tanto los mensajes quedan en Atención.",
                         kind="sin_saldo_claude")
        raise
    # Opus 5.6: con salida estructurada puede terminar en `schema_enforcement_failed`
    # (JSON que no cumple el esquema). Se trata igual que un corte: el chat va a Atención.
    if getattr(msg, "stop_reason", None) in ("refusal", "max_tokens", "schema_enforcement_failed"):
        raise RuntimeError(f"Claude no terminó la respuesta ({msg.stop_reason})")
    usage = getattr(msg, "usage", None)
    if usage is not None:
        consumo.registrar("losetaschile", cfg["model"], usage)
    texto = "".join(block.text for block in msg.content if getattr(block, "type", None) == "text")
    return json.loads(texto)



def es_cierre_sin_respuesta(message: str, history: List[Dict[str, Any]]) -> bool:
    """«Gracias», 👍 o un sticker después de que el agente habló: no se paga una respuesta."""
    texto = " ".join(str(message or "").split()).casefold()
    if not texto:
        return False
    solo_emojis = not any(ch.isalnum() for ch in texto) and not any(ch in "?¿" for ch in texto)
    if not (solo_emojis or any(re.match(p, texto) for p in LOSETASCHILE_CIERRES_SIN_RESPUESTA)):
        return False
    return any(t.get("role") == "agent" for t in (history or [])[-6:])


def es_saludo_de_anuncio(message: str, history: List[Dict[str, Any]]) -> bool:
    """Primer mensaje del chat y es el texto fijo del anuncio: se contesta sin el modelo."""
    if any(str(t.get("text") or "").strip() for t in history or []):
        return False
    return bool(re.match(LOSETASCHILE_SALUDO_ANUNCIO, (message or "").strip(), re.IGNORECASE))

def responder(message: str, history: List[Dict[str, Any]], *, knowledge: str, pricing_raw: Any,
              nombres: List[str], llamar: Optional[Callable[[str, str], Dict[str, Any]]] = None,
              ahora: Optional[datetime] = None) -> Dict[str, Any]:
    """`res` para el orquestador: respuesta, medios, presupuesto o derivación."""
    llamar = llamar or _llamar_claude
    pricing = normalize_pricing(pricing_raw)
    # «Hola, buenas tardes», no «Buenas tardes.» seco (Diego, 2026-12-19).
    saludo = hola_greeting(ahora or datetime.now(timezone.utc))
    # Solo consultas completas. Las preguntas combinadas necesitan el contexto del chat.
    if re.fullmatch(
        r"\W*(?:(?:hola|buen(?:os días|as tardes|as noches))\W+)?(?:y\W+)?"
        r"(?:ustedes\s+)?(?:tambi[eé]n\s+)?(?:ponen\s+los\s+bordes|"
        r"(?:(?:hacen|ofrecen|realizan|tienen|incluyen?|viene con)\s+"
        r"(?:(?:el\s+)?servicio de\s+|la\s+)?instalaci[oó]n|instalan)"
        r"(?:\s+(?:de\s+)?(?:los\s+)?(?:bordes(?: de piscina)?|pastelones))?)\W*",
        message or "", re.IGNORECASE,
    ):
        return _a_res({"mensaje": "No ofrecemos instalación."}, pricing, history, message)
    if _PIDE_VALORES.fullmatch(message or ""):
        return _a_res({"mensaje": LOSETASCHILE_VALORES_EN_CATALOGO}, pricing, history, message)
    if es_saludo_de_anuncio(message, history):
        # Saludo y, aparte, la pregunta para cotizar; sin presentarse ni decir dónde estamos.
        return _a_res({"mensaje": f"{saludo}.\n\n{LOSETASCHILE_SALUDO_ANUNCIO_PREGUNTA}",
                       "acciones": [{"tipo": "catalogo_bordes"}]}, pricing, history, message)
    if es_cierre_sin_respuesta(message, history):
        # Se guarda el mensaje y no se responde: el orquestador lo trata como «esperar».
        return {"reply": "", "intent": "qualification", "wait": True}
    system = sistema(knowledge, pricing, saludo)
    chat = _turnos(history, int(LOSETASCHILE_AGENT["turnos_historial"]))
    momento = (ahora or datetime.now(timezone.utc)).astimezone(_CHILE)
    # Con el día de la semana: «¿trabajan mañana?» un sábado se responde con el domingo.
    hoy = f"{_DIAS[momento.weekday()]} {momento.strftime('%d/%m %H:%M')}"
    # El saludo va aquí y no en las instrucciones: así el system queda idéntico todo el día
    # y su caché no se invalida cada vez que cambia «Buenos días/tardes/noches».
    user = (f"CHAT HASTA AHORA:\n{chat or '(es el primer mensaje)'}"
            f"{_CORTE_CACHE} «{saludo}»\n"
            f"NUEVO MENSAJE DEL CLIENTE ({hoy}):\n{message}")
    try:
        salida = _sin_etiqueta_saludo(llamar(system, user), saludo)
        problemas = revisar_respuesta(str(salida.get("mensaje") or ""), knowledge=knowledge,
                                      pricing=pricing, nombres=nombres)
        larga = demasiado_larga(str(salida.get("mensaje") or ""))
        if problemas or larga:
            # El largo pide una versión más corta, pero no bloquea: el segundo intento sale
            # aunque siga largo. Los demás problemas sí bloquean.
            motivos = problemas + (["es demasiado larga. Responde solo lo pedido, sin relleno. "
                                    "Separa las ideas con una línea en blanco"] if larga else [])
            salida = _sin_etiqueta_saludo(
                llamar(system, user + "\n\nTU RESPUESTA ANTERIOR NO SE PUEDE ENVIAR: " +
                       "; ".join(motivos) + ". Corrígela."), saludo)
            problemas = revisar_respuesta(str(salida.get("mensaje") or ""), knowledge=knowledge,
                                          pricing=pricing, nombres=nombres)
    except Exception as exc:  # el cliente no recibe nada; el equipo lo ve en Atención
        logging.warning("agente PoolEdge sin respuesta: %s", exc)
        if isinstance(exc, TopeDiarioAlcanzado):
            motivo = "Tope diario de gasto del agente alcanzado"
            notify_owner("⚠️ El agente de PoolEdge llegó al tope de gasto de hoy "
                         f"(USD {float(planes.tope_diario_usd('losetaschile') or 0):.2f}). "
                         "Hasta medianoche los mensajes nuevos quedan en Atención.",
                         kind="tope_diario_claude", throttle_minutes=12 * 60)
        else:
            motivo = ("Sin saldo en Anthropic" if consumo.es_falta_de_saldo(exc)
                      else "El agente no pudo redactar una respuesta")
        return {"reply": "", "intent": "handoff", "review_reason": motivo}
    if problemas:
        return {"reply": "", "intent": "handoff",
                "review_reason": "Respuesta bloqueada: " + "; ".join(problemas)[:180]}
    return _a_res(salida, pricing, history, message)


COMPRA_MINIMA_REGIONES = 200_000  # ficha v10: compra mínima para despacho a regiones
_MINIMO = re.compile(r"compra\s+m[ií]nima|m[ií]nimo\s+de\s+compra", re.IGNORECASE)

_CATALOGO_ENVIADO = {"catalogo_bordes": "Catálogo Bordes de Piscina",
                     "catalogo_pastelones": "Catálogo Pastelones"}


_PASTELONES = re.compile(r"\bpastel[oó]n(?:es)?\b|\b40\s*x\s*40\b|\bdeck\b|\bterraza\b", re.IGNORECASE)
_CATALOGO_ACCION = re.compile(r"presupuesto_|derivar")


def _catalogo_pronto(acciones: List[Dict[str, Any]], enviados: set, history: List[Dict[str, Any]],
                     message: str) -> List[Dict[str, Any]]:
    """El catálogo va lo antes posible, siempre (Diego, 2026-12-19: «dale lo más pronto
    posible siempre el catálogo»). Si en el chat todavía no salió ninguno, se agrega a esta
    respuesta aunque el modelo no lo pida. No se agrega con un presupuesto ni una derivación,
    que tienen su propio camino."""
    tipos = {str(a.get("tipo")) for a in acciones}
    if tipos & set(_CATALOGO_ENVIADO) or any(_CATALOGO_ACCION.match(t) for t in tipos):
        return acciones
    if any(nombre in texto for texto in enviados for nombre in _CATALOGO_ENVIADO.values()):
        return acciones
    if any(texto.startswith("[document]") for texto in enviados):
        return acciones  # el equipo ya mandó un PDF a mano
    leido = " ".join([str(t.get("text") or "") for t in history if t.get("role") == "lead"] + [message or ""])
    tipo = ("catalogo_pastelones" if _PASTELONES.search(leido) and
            not re.search(r"\bbordes?\b|\bpiscina\b", leido, re.IGNORECASE) else "catalogo_bordes")
    return acciones + [{"tipo": tipo}]


_PIDE_VALORES = re.compile(
    r"\W*(?:(?:hola|buen(?:os\s+d[ií]as|as\s+tardes|as\s+noches))\W+)*(?:y\W+)?"
    r"(?:(?:me\s+(?:da|dan|puede\s+dar|env[ií]a|manda)|quiero(?:\s+saber)?|quisiera(?:\s+saber)?|necesito)\s+)?"
    r"(?:(?:(?:qu[eé]|cu[aá]l(?:es)?)\s+(?:es|son)\s+)?(?:(?:el|los|qu[eé]|sus)\s+)?(?:precios?|valor(?:es)?)"
    r"(?:\s+tienen?)?|(?:a\s+)?cu[aá]nto\s+(?:valen?|cuestan?|salen?|est[aá]n?))"
    r"(?:\s+(?:de\s+)?(?:el|la|los|las|cada)?\s*"
    r"(?:bordes?(?:\s+(?:de\s+piscina|ballena|recto(?:\s+con\s+nariz)?))?|pastelon(?:es)?|pastel[oó]n|uno|unidad))?"
    r"(?:\W+(?:por\s+favor|gracias))?\W*", re.IGNORECASE)
_ORACION = re.compile(r"(?<=[.!?])\s+")
_NO_ES_PRODUCTO = re.compile(r"\babono\b|\bm[ií]nim[ao]\b|\btotal\b|\bsaldo\b|\bpresupuesto\b", re.IGNORECASE)


def _sin_precios(reply: str, pricing: Dict[str, Any]) -> str:
    """Red de seguridad: la oración con el precio de un producto se cambia por el aviso del catálogo."""
    precios = {round(item["unit_price"]) for item in pricing.get("items", []) if item.get("unit_price")}
    parrafos, avisado = [], LOSETASCHILE_VALORES_EN_CATALOGO in reply
    for parrafo in reply.split("\n\n"):
        lineas = []
        for linea in parrafo.split("\n"):
            oraciones = []
            for oracion in _ORACION.split(linea):
                montos = {int(re.sub(r"\D", "", m.group(1))) for m in _MONTO.finditer(oracion)}
                if not montos & precios or _NO_ES_PRODUCTO.search(oracion):
                    oraciones.append(oracion)
                elif not avisado:
                    oraciones.append(LOSETASCHILE_VALORES_EN_CATALOGO)
                    avisado = True
            if oraciones:
                lineas.append(" ".join(oraciones))
        if lineas:
            parrafos.append("\n".join(lineas))
    return "\n\n".join(parrafos).strip()


def _asegura_catalogo(acciones: List[Dict[str, Any]], enviados: set, history: List[Dict[str, Any]],
                      message: str) -> List[Dict[str, Any]]:
    """Decir «el catálogo que le envié» exige que el de ese producto haya salido."""
    if any(texto.startswith("[document]") for texto in enviados):
        return acciones  # el equipo ya mandó un PDF a mano
    pasado = " ".join(str(t.get("text") or "") for t in history if t.get("role") == "lead")
    # Manda lo que nombra esta pregunta; si no nombra producto, lo conversado antes.
    leido = message if re.search(r"\bbordes?\b|\bpiscina\b", message, re.IGNORECASE) or \
        _PASTELONES.search(message) else pasado
    tipo = ("catalogo_pastelones" if _PASTELONES.search(leido) and
            not re.search(r"\bbordes?\b|\bpiscina\b", leido, re.IGNORECASE) else "catalogo_bordes")
    if (_CATALOGO_ENVIADO[tipo] in enviados or
            any(str(a.get("tipo")) in _CATALOGO_ENVIADO for a in acciones)):
        return acciones
    return acciones + [{"tipo": tipo}]


def _a_res(salida: Dict[str, Any], pricing: Dict[str, Any],
           history: Optional[List[Dict[str, Any]]] = None, message: str = "") -> Dict[str, Any]:
    reply = _sin_precios(str(salida.get("mensaje") or "").strip(), pricing)
    acciones = [a for a in salida.get("acciones") or [] if isinstance(a, dict)]
    enviados = {str(t.get("text") or "").strip() for t in (history or [])[-40:]
                if t.get("role") != "lead"}
    pide_catalogo = re.search(r"cat[aá]logo", message or "", re.IGNORECASE)
    # El mismo catálogo dos veces en un chat aburre; se repite solo si el cliente lo pide.
    acciones = [a for a in acciones if pide_catalogo or
                _CATALOGO_ENVIADO.get(str(a.get("tipo"))) not in enviados]
    if LOSETASCHILE_VALORES_EN_CATALOGO in reply:
        acciones = _asegura_catalogo(acciones, enviados, history or [], message or "")
    acciones = _catalogo_pronto(acciones, enviados, history or [], message)
    tipos = [str(a.get("tipo")) for a in acciones]
    res: Dict[str, Any] = {"intent": "general", "agent_led": True}
    derivar = next((a for a in acciones if a.get("tipo") == "derivar"), None)

    for accion in acciones:
        if accion.get("tipo") == "presupuesto_bordes":
            calculo = presupuesto_bordes(accion, pricing)
            if calculo is None:
                derivar = derivar or {"motivo": motivo_sin_presupuesto(accion, pricing)}
                continue
            res.update(intent="pricing", quote=calculo["quote"],
                       selected_tone=(accion.get("color") or None))
        elif accion.get("tipo") == "presupuesto_pastelones":
            pedido = presupuesto_pastelones(accion, pricing)
            if pedido is None:
                derivar = derivar or {"motivo": "Datos de presupuesto de pastelones incompletos"}
                continue
            res.update(intent="pricing", paver_order=pedido)

    total = (res.get("quote") or {}).get("total") or 0
    if total >= COMPRA_MINIMA_REGIONES and _MINIMO.search(reply):
        # Diego, 2026-11-21: si el pedido ya supera el mínimo, decirlo sobra.
        reply = "\n\n".join(p for p in (
            " ".join(f for f in re.split(r"(?<=[.!?])\s+", parrafo) if not _MINIMO.search(f))
            for parrafo in reply.split("\n\n")) if p.strip()).strip()
    # La dirección se manda una vez por chat: repetirla suena a máquina (Diego, 2026-12-19).
    ya_dada = any(FACTORY_ADDRESS in texto for texto in enviados)
    if "ubicacion" in tipos and FACTORY_ADDRESS not in reply and not ya_dada:
        parrafos = [p for p in separate_agent_question(reply).split("\n\n") if p.strip()]
        # Como Diego: primero la ubicación y después la pregunta que sigue.
        cola = [parrafos.pop()] if parrafos and parrafos[-1].rstrip().endswith("?") else []
        reply = "\n\n".join(parrafos + [UBICACION] + cola)
    catalogo = ("bordes" if "catalogo_bordes" in tipos else
                "pastelones" if "catalogo_pastelones" in tipos else None)
    if catalogo:
        res["catalog_document"] = {"category": catalogo, "pricing": pricing}
    if "gama_colores" in tipos:
        res["media_asset"] = COLOR_CATALOG_IMAGE_PATH
    if catalogo and reply and not res.get("media_asset"):
        res["reply_after_document"] = True

    if derivar is not None:
        motivo = " ".join(str(derivar.get("motivo") or "Consulta para el equipo").split())[:180]
        if reply or res.get("quote") or res.get("paver_order") or catalogo:
            res["attention"] = motivo  # se responde lo que se puede y el equipo ve el resto
        else:
            return {"reply": "", "intent": "handoff", "review_reason": motivo, "agent_led": True}
    if not reply and (res.get("quote") or res.get("paver_order")):
        reply = "."  # el orquestador manda el borrador al grupo; al cliente no le llega texto
    if not reply and (catalogo or res.get("media_asset")):
        reply = "Le comparto el catálogo." if catalogo else "Le comparto la gama de colores."
    res["reply"] = reply
    return res
