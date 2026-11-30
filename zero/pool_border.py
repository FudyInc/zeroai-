"""Verified item quantities for LosetasChile rectangular pool borders.

The business rule was confirmed by its owner on 2026-10-07: straight 50 cm
borders cover the full perimeter and four corner pieces are added separately.
On 2026-10-26 the owner confirmed the whale border follows the same rule; only
a Roman (or otherwise non-rectangular) pool changes it: the customer sends a
photo and the owner reviews it.
"""
from __future__ import annotations

import re
from decimal import ROUND_CEILING, Decimal

from .customer_text import normalize as normalize_customer_input
from typing import Any, Optional

from .client_data import regla_de
from .config import (LOSETASCHILE_PAVER_PRICE_ID,
                     LOSETASCHILE_PAVER_PRICE_IDS,
                     LOSETASCHILE_PRICE_ID_DURMIENTE, LOSETASCHILE_PRICE_ID_PASTELON_50,
                     LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE,
                     LOSETASCHILE_WHATSAPP_CATALOG_URL)
from .losetas_polls import (BORDER_MODEL_OPTIONS, BORDER_MODEL_QUESTION, POOL_SHAPE_OPTIONS, POOL_SHAPE_QUESTION,
                            _PAVER_MODELS)


_COUNT = re.compile(r"\b(?:cu[aá]nt[oa]s|cantidad)\b", re.IGNORECASE)
_PIECES = re.compile(r"\b(?:pastelones?|bordes?|bordea|piezas?)\b", re.IGNORECASE)
_GENERIC_PASTELON_REQUEST = re.compile(
    r"\b(?:necesito|quiero|busco|me interesan)\b.{0,100}\bpastelones?\b",
    re.IGNORECASE,
)
_POOL_BORDER_REQUEST = re.compile(
    r"\b(?:necesito|quiero|busco|me interesan)\b.{0,100}"
    r"\bbordes?\s+(?:de|para)\s+(?:la|mi|una|nuestra|el)?\s*piscina\b",
    re.IGNORECASE,
)
_MEASUREMENT_QUESTION_MARKER = "medidas de su piscina"
_MEASUREMENT_QUESTION = (
    "¿Cuáles son las medidas de su piscina? "
    "Necesito largo y ancho en metros (por ejemplo, 6 × 3 m)."
)
_MODEL_QUESTION = re.compile(
    r"\b(?:qu[eé]|cu[aá]les?)\s+(?:modelos?|tipos?)\b|"
    r"\b(?:modelos?|tipos?)\s+(?:hay|tienen|disponibles?)\b|"
    r"\b(?:qu[eé]|cu[aá]les?)\s+bordes?\b|"
    r"\b(?:tienen|hay)\s+(?:otros?\s+)?bordes?\b",
    re.IGNORECASE,
)
_CATALOG_REQUEST = re.compile(
    r"\b(?:tien(?:e|es|en)|hay)\s+(?:(?:un|el|alg[uú]n)\s+)?cat[aá]logos?\b|"
    r"\b(?:solo\s+)?(?:env[ií]a|manda|pasa|comparte|muestra)\s+"
    r"(?:el\s+)?cat[aá]logos?\b|"
    r"\bsolo\s+(?:el\s+)?cat[aá]logos?\b|"
    r"\b(?:env[ií]ame|m[aá]ndame|p[aá]same|comp[aá]rteme|mu[eé]strame|"
    r"me\s+(?:env[ií]as|mandas|pasas|compartes|muestras)|"
    r"me\s+(?:puedes|podr[ií]as?)\s+(?:mandar|enviar|pasar|compartir|mostrar)|"
    r"(?:puedes|podr[ií]as?)\s+(?:mandarme|enviarme|pasarme|compartirme|mostrarme)|"
    r"(?:quiero|quisiera|puedo|podr[ií]a)\s+(?:ver|recibir|revisar))"
    r"\b.{0,60}\b(?:(?:el|un)\s+)?cat[aá]logos?\b|"
    r"^\s*¿?\s*(?:el\s+)?cat[aá]logos?\s*(?:[?!.]|por\s+favor[.!]?)?\s*$",
    re.IGNORECASE,
)
_CATALOG_NEGATION = re.compile(
    r"\b(?:no|sin)\s+(?:(?:quiero|quisiera)\s+ver\s+|"
    r"me\s+(?:mandes|env[ií]es|pases|compartas)\s+|"
    r"(?:quiero|necesito)\s+)?(?:el\s+)?cat[aá]logos?\b"
    r"|\bno\s+(?:tienen|tiene|hay)\s+"
    r"(?:(?:un|el|alg[uú]n)\s+)?cat[aá]logos?\b",
    re.IGNORECASE,
)
_CATALOG_SEND_NEGATION = re.compile(
    r"\bno\s+me\s+(?:mandes|env[ií]es|pases|compartas)\s+"
    r"(?:(?:el|un)\s+)?(?:cat[aá]logos?|enlace|link|nada)\b|"
    r"\bcat[aá]logos?\b.{0,60}\b(?:pero\s+)?no\s+ahora\b|"
    r"\bcat[aá]logos?\b.{0,60}\b(?:pero\s+)?no\s+me\s+lo\s+"
    r"(?:mandes|env[ií]es|pases|compartas)\b|"
    r"\b(?:todav[ií]a|a[uú]n)\s+no\s+(?:lo\s+)?"
    r"(?:mandes|env[ií]es|pases|compartas)\b|"
    r"\bmejor\s+(?:despu[eé]s|m[aá]s\s+tarde)\b"
    r"|\bcat[aá]logos?\b.{0,80}\b(?:ma[nñ]ana|m[aá]s\s+tarde|despu[eé]s)\b"
    r"|\bno\s+me\s+lo\s+(?:manden|env[ií]en|pasen|compartan)\b",
    re.IGNORECASE,
)
_POOL_MEASUREMENTS = re.compile(
    r"\b(?:mi|la|nuestra|una)\s+piscina\b.{0,55}\b(?:mide|medidas?|tiene)\b"
    r"|\b(?:mide|medidas?)\b.{0,55}\bpiscina\b",
    re.IGNORECASE,
)
_SIZE = re.compile(
    # Decimal boundary prevents «7,25» being misread as 25; accept 1–2 decimals.
    r"(?<![\d.,])(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:m(?:ts?|trs?|etros?)?\.?\s*)?"
    r"(?:x|×|por)\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:m(?:ts?|trs?|etros?)?)?\b",
    re.IGNORECASE,
)
# «Borde ballena 50×40» names the piece, not the pool: reading it as the pool
# once quoted 360 borders for an 8×4 pool, and «Borde con nariz de 50x50» 400
# for a 7×3,5 one. A product word, then up to four words that are not the pool
# («con nariz», «gris», «color»), then the size.
_ITEM_SIZE_PREFIX = re.compile(
    r"\b(?:pastelones?|esquinas?|bordes?|nariz|ballena)\b"
    r"(?:[\s,]+(?!(?:piscinas?|piletas?)\b)[^\W\d]+){0,4}[\s,]+(?:de\s+)?$", re.IGNORECASE)
# Piece sizes are in centimetres (50×40, 23×40); a pool side is at most 50 m,
# so «bordes recto 8x4» is still the pool.
_PIECE_SIDE_MIN = 20
_REJECT_PASTELON = re.compile(
    r"\b(?:ya\s+)?no\s+(?:quiero|necesito|busco)\s+"
    r"(?:(?:los|unos?|algunos)\s+)?pastelones?\b", re.IGNORECASE)
_WHALE = re.compile(r"\bbordes?\s+ballena\b", re.IGNORECASE)
# Customers call the straight border with nose «rompeolas» or «borde con nariz»
# (clientes del anuncio, 2026-11-10). «ballena sin nariz» stays a whale border.
_PRODUCT = re.compile(r"\bbordes? rectos?(?: con nariz)?\b|"
                      r"\bbordes?\s+(?:con\s+)?(?:rompeolas|nariz)\b|\brompeolas\b",
                      re.IGNORECASE)
# Same piece rule for both models; only the priced item changes.
BORDER_ITEM_IDS = {"recto": "borde-recto-nariz-50x50", "ballena": "borde-ballena-50x40"}
_OTHER_PRODUCT = re.compile(
    r"\bpastel[oó]n(?:es)?\s+(?:sol|adoqu[ií]n|laja|ladrillo)\b"
    r"|\b40\s*[x×]\s*40\b", re.IGNORECASE)
_REJECT_PRODUCT = re.compile(
    r"\b(?:ya\s+)?no\s+(?:quiero|necesito|uso|usar[eé]|me interesa)\b"
    r".{0,50}\bbordes? rectos?\b",
    re.IGNORECASE)
_RECTANGULAR = re.compile(r"\brectangular?\b|\brect[aá]ngulo\b", re.IGNORECASE)
_OTHER_SHAPE = re.compile(r"\b(?:ovalad[ao]|circular|redond[ao]|irregular)\b", re.IGNORECASE)
_ROMAN = re.compile(r"\bromanas?\b", re.IGNORECASE)
_NOT_ROMAN = re.compile(
    r"\bno\s+(?:es\s+)?(?:una\s+)?romana|"
    r"\b(?:plaza|calle|avenida|av|villa|pasaje|poblaci[oó]n|lechugas?)\.?\s+romana",
    re.IGNORECASE)
_ROMAN_POOL = re.compile(r"\bpiscinas?\b.{0,25}\bromanas?\b|\bromanas?\b.{0,15}\bpiscinas?\b",
                         re.IGNORECASE)
POOL_PHOTO_REQUEST = ("Para calcular los bordes de una piscina que no es rectangular necesito "
                      "ver su forma. ¿Me envía una foto de la piscina por este chat? "
                      "La revisamos y le respondemos.")
POOL_PHOTO_MARKER = "foto de la piscina"
POOL_SIZE_CONFIRMATION = ("Las medidas indicadas necesitan confirmación. "
                          "¿Puede confirmar el largo y ancho de su piscina en metros?")
_OTHER_UNITS = re.compile(
    r"\b(?:cm|cent[ií]metros?|pies?|ft|pulgadas?|inches|yardas?|yd)\b",
    re.IGNORECASE,
)
_METRES_AT_END = re.compile(r"\d\s*(?:m|mts?|mtrs?|metros?)\b\.?", re.IGNORECASE)
_CALCULATION_ADVICE = re.compile(
    r"\bpara calcular\b.{0,90}\b(?:divide|dividir|multiplica|suma|per[ií]metro)\b"
    r"|\b(?:divide|divid[ae]|calcula|calcul[ae])\b.{0,90}"
    r"\b(?:per[ií]metro|metros lineales|largo del borde)\b",
    re.IGNORECASE,
)
_UNQUOTED_PIECE_COUNT = re.compile(
    r"\b(?:\d{1,4}|un(?:o|a|os|as)?|dos|tres|cuatro|cinco|seis|siete|"
    r"ocho|nueve|diez|once|doce|trece|catorce|quince|diecis[eé]is|"
    r"diecisiete|dieciocho|diecinueve|veinte|veinti\w+|treinta(?:\s+y\s+\w+)?|"
    r"cuarenta(?:\s+y\s+\w+)?|cincuenta|cien|ciento)\s+"
    r"(?:pastelones?|bordes?|esquinas?|piezas?|unidades?)\b",
    re.IGNORECASE,
)
_PRICE_REQUEST = re.compile(
    r"\b(?:precios?|presupuesto|cotiz\w*|total|valor|"
    r"cu[aá]nto\s+(?:sale\w*|cuesta\w*|vale\w*|ser[ií]a\w*))\b",
    re.IGNORECASE,
)
_SHIPPING_PRICE = re.compile(
    r"\b(?:precio|valor|costo|cu[aá]nto\s+(?:sale|cuesta|vale))\b"
    r".{0,35}\b(?:despacho|env[ií]o|flete)\b"
    r"|\b(?:despacho|env[ií]o|flete)\b.{0,35}"
    r"\b(?:precio|valor|costo|cu[aá]nto|sale|cuesta|vale)\b",
    re.IGNORECASE,
)
_DIRECT_SHIPPING_PRICE = re.compile(
    r"\b(?:precio|valor|costo|total)\s+(?:de(?:l| la)?\s+)?(?:despacho|env[ií]o|flete)\b"
    r"|\bcu[aá]nto\s+(?:sale|cuesta|vale)\s+(?:el|la)?\s*"
    r"(?:despacho|env[ií]o|flete)\b"
    r"|\bcotiz\w*\s+(?:el|la)?\s*(?:despacho|env[ií]o|flete)\b"
    r"|\b(?:despacho|env[ií]o|flete)\b\s*,?\s*"
    r"(?:cu[aá]nto\s+(?:sale|cuesta|vale)|qu[eé]\s+(?:precio|valor|costo))\b",
    re.IGNORECASE,
)
# Every paver model by name (not the bare 40x40 / 50x50 sizes, which a border can carry).
_PAVER_MODEL_NAMES = tuple((label, pattern) for label, pattern in _PAVER_MODELS
                           if not label[0].isdigit())
_DURMIENTE = re.compile(r"\bd[ou]rmientes?\b", re.IGNORECASE)
_OTHER_QUOTED_PRODUCT = re.compile(
    r"\b(?:deck|dormiente|flor de lis|pastel[oó]n|borde ballena|instalaci[oó]n)\b|"
    + "|".join(pattern.pattern for _, pattern in _PAVER_MODEL_NAMES)
    + "|" + _DURMIENTE.pattern,
    re.IGNORECASE,
)
_ORDER_TOPIC = re.compile(r"\b(?:bordes?|esquinas?|productos?|pedido)\b", re.IGNORECASE)
_MIXED_SHIPPING_AND_PRODUCTS = re.compile(
    r"\b(?:despacho|env[ií]o|flete)\s+(?:y|,)\s+(?:(?:de(?:l| los| las)?|los|las|el|la)\s+)?"
    r"(?:bordes?|esquinas?|productos?|pedido)\b"
    r"|\b(?:bordes?|esquinas?|productos?|pedido)\s+(?:y|,)\s+"
    r"(?:de(?:l| la)?\s+)?(?:despacho|env[ií]o|flete)\b",
    re.IGNORECASE,
)
_WITHOUT_INSTALLATION = re.compile(r"\bsin\s+instalaci[oó]n\b", re.IGNORECASE)
_DELIVERY_DETAIL = re.compile(
    r"^\[location\](?:\s+https://www\.google\.com/maps\?q=[-\d.]+,[-\d.]+)?$"
    r"|^(?:mi direcci[oó]n es|la direcci[oó]n es|mi comuna es|estoy en|vivo en)\b",
    re.IGNORECASE,
)


def _one_edit_away(value: str, target: str) -> bool:
    """Recognize one dropped, added or substituted letter in a product word."""
    if abs(len(value) - len(target)) > 1:
        return False
    if len(value) == len(target):
        return sum(left != right for left, right in zip(value, target)) == 1
    shorter, longer = sorted((value, target), key=len)
    return any(shorter == longer[:skip] + longer[skip + 1:]
               for skip in range(len(longer)))


def normalize_pool_border_terms(message: str) -> str:
    """Correct a single typo in 'borde(s)' when the lead mentions a pool."""
    if not re.search(r"\bpiscinas?\b", message or "", re.IGNORECASE):
        return message or ""

    def correct(match: re.Match[str]) -> str:
        word = match.group()
        folded = word.casefold()
        if folded in {"borde", "bordes"}:
            return word
        if _one_edit_away(folded, "bordes") or _one_edit_away(folded, "borde"):
            return "bordes"
        return word

    return re.sub(r"\b[a-záéíóúñ]{4,8}\b", correct, message, flags=re.IGNORECASE)


def pool_border_models_reply(message: str, history: list[dict[str, Any]],
                             pricing: dict[str, Any]) -> str | None:
    """List current priced border models in a pool conversation, without quoting."""
    if catalog_requested(message):
        return LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE
    if (_CATALOG_NEGATION.search(message or "") or
            _CATALOG_SEND_NEGATION.search(message or "") or
            not _MODEL_QUESTION.search(message or "")):
        return None
    if re.search(r"\b(?:pastelones?|adoquines?|lajas?|ladrillos?|deck|dormientes?|"
                 r"pago|despacho|flete|env[ií]o)\b",
                 message, re.IGNORECASE):
        return None
    lead_text = " ".join(str(turn.get("text") or "") for turn in history
                         if turn.get("role") == "lead")
    context = normalize_pool_border_terms(f"{lead_text} {message}")
    if not re.search(r"\b(?:piscinas?|bordes?)\b", context, re.IGNORECASE):
        return ("Puede ver nuestros modelos en el catálogo de WhatsApp: "
                f"{LOSETASCHILE_WHATSAPP_CATALOG_URL} ¿Qué producto busca?")
    models = [str(item["name"]).strip() for item in pricing.get("items", [])
              if str(item.get("id") or "").startswith("borde-") and item.get("name")]
    if not models:
        return ("Puede ver nuestros modelos en el catálogo de WhatsApp: "
                f"{LOSETASCHILE_WHATSAPP_CATALOG_URL} ¿Cuál le interesa?")
    corner = any(str(item.get("id") or "").startswith("esquina-piscina")
                 for item in pricing.get("items", []))
    return ("En la lista de precios figuran estos bordes: " + "; ".join(models) + "." +
            (" También figura la esquina para piscina." if corner else "") +
            f" Vea el catálogo de WhatsApp: {LOSETASCHILE_WHATSAPP_CATALOG_URL} "
            "¿Cuál modelo le interesa?")


def catalog_requested(message: str) -> bool:
    """Whether the lead explicitly asks to see the WhatsApp catalog."""
    return bool(_CATALOG_REQUEST.search(message or "") and
                not _CATALOG_NEGATION.search(message or "") and
                not _CATALOG_SEND_NEGATION.search(message or ""))


def visual_catalog_category(message: str) -> str | None:
    """Category requested explicitly for the LosetasChile photo catalog."""
    value = message or ""
    if not (catalog_requested(value) or re.search(
            r"^\s*¿?\s*(?:cat[aá]logo|cagalogo)\s+(?:de\s+)?"
            r"(?:bordes?|pastelones?)\s*[?!.]?\s*$", value,
            re.IGNORECASE)):
        return None
    if _CATALOG_NEGATION.search(value) or _CATALOG_SEND_NEGATION.search(value):
        return None
    borders = bool(re.search(r"\bbordes?\b", value, re.IGNORECASE))
    pavers = bool(re.search(r"\bpastelones?\b", value, re.IGNORECASE))
    if borders == pavers:
        return None
    return "bordes" if borders else "pastelones"


_EXTENSION = re.compile(r"\bextensi[oó]n(?:es)?\b", re.IGNORECASE)


def mentions_extension(message: str) -> bool:
    """The customer asks for an extension surface («bordes y extensión»)."""
    return bool(_EXTENSION.search(message or ""))


def mixed_order_notes(message: str, history: list[dict[str, Any]],
                      notes: Optional[dict[str, Any]] = None) -> list[str]:
    """Notes for the team when a border order also asks for an extension surface.

    «Bordes y extensión» is two measures: the pool sets the borders, the extension
    is m² × 4 pieces. The agent quotes the borders only; the team adds the rest."""
    texts = [message, *(str(turn.get("text") or "") for turn in history
                        if turn.get("role") == "lead")]
    if not (notes or {}).get("extension") and not any(mentions_extension(t) for t in texts):
        return []
    return ["El cliente también pidió extensión: falta la superficie en m² "
            "(4 piezas por m²). Este borrador solo incluye bordes y esquinas."]


def has_pool_size(message: str) -> bool:
    """The message already carries a size like «7 por 3,5» or «ocho por cuatro»."""
    return bool(_SIZE.search(normalize_customer_input(message)))


def pool_measurement_message(message: str) -> bool:
    """Recognize a pool size even when an earlier reply broke the question flow."""
    normalized = normalize_customer_input(message)
    return bool(_POOL_MEASUREMENTS.search(normalized) and _SIZE.search(normalized))


def delegates_piece_calculation(question: str, reply: str) -> bool:
    """Reject instructions to make the customer calculate a requested count."""
    return bool(_COUNT.search(question) and
                re.search(r"\b(?:piscina|bord\w*|pastel\w*|pieza\w*)\b", question,
                          re.IGNORECASE) and
                not re.search(r"\bc[oó]mo\b", question, re.IGNORECASE) and
                _CALCULATION_ADVICE.search(reply))


def unquoted_piece_count(reply: str, quote: dict[str, Any] | None) -> bool:
    """Keep model-generated quantities out of replies without a structured budget."""
    return bool(not quote and _UNQUOTED_PIECE_COUNT.search(reply or ""))


def named_border_model(message: str) -> str | None:
    """The border model a customer names on its own: «bordes con rompeolas y nariz»."""
    text = normalize_customer_input(message or "")
    if "?" in text or _REJECT_PRODUCT.search(text):
        return None
    whale, straight = bool(_WHALE.search(text)), bool(_PRODUCT.search(text))
    if whale == straight:
        return None
    return BORDER_MODEL_OPTIONS[1] if whale else BORDER_MODEL_OPTIONS[0]


def measurement_followup(message: str, history: list[dict[str, Any]]) -> bool:
    """Continue a pool order when the lead answers the measurements question."""
    for turn in reversed(history):
        if turn.get("role") == "agent":
            return (_MEASUREMENT_QUESTION_MARKER in str(turn.get("text") or "").lower()
                    and bool(_SIZE.search(normalize_customer_input(message))))
    return False


def border_model_followup(message: str, history: list[dict[str, Any]]) -> bool:
    """Continue a pool-border quote when the customer answers the model question."""
    content = (message or "").strip()
    if not content or len(content) > 100 or "?" in content:
        return False
    for turn in reversed(history):
        if turn.get("role") != "agent":
            continue
        prompt = str(turn.get("text") or "").casefold()
        if ("modelo" in prompt and ("borde" in prompt or "piscina" in prompt) and
                not re.search(r"\b(?:precio|medidas?)\b", prompt)):
            return True
        break
    # «Perdón, borde recto con nariz» after the model was already asked: the
    # customer changed their mind, and the quote continues with the new model.
    return bool((_PRODUCT.search(content) or _WHALE.search(content)) and
                any(turn.get("role") == "agent" and
                    BORDER_MODEL_QUESTION in str(turn.get("text") or "")
                    for turn in history))


def _says_roman(text: str) -> bool:
    return bool(_ROMAN.search(text or "") and not _NOT_ROMAN.search(text or ""))


def roman_pool(message: str, history: list[dict[str, Any]]) -> bool:
    """A Roman (or oval, round…) pool named in a pool conversation: ask for its photo
    right away. «es ovalada» answering the measurements question used to fall to
    manual review without the photo request."""
    other_shape = _OTHER_SHAPE.search(message or "")
    if not (_says_roman(message) or other_shape) or "?" in (message or ""):
        return False
    if _ROMAN_POOL.search(message) or (other_shape and re.search(
            r"\bpiscinas?\b.{0,25}" + re.escape(other_shape.group(0)), message,
            re.IGNORECASE)):
        return True
    # A short «es romana» counts only as an answer inside the pool flow.
    last_agent = next((str(turn.get("text") or "") for turn in reversed(history)
                       if turn.get("role") == "agent"), "")
    return (len(message.split()) <= 5 and
            bool(re.search(r"\b(?:piscinas?|bordes?)\b", last_agent, re.IGNORECASE)))


def pool_photo_followup(message: str, history: list[dict[str, Any]]) -> bool:
    """The customer sent the pool photo the agent asked for."""
    if not re.fullmatch(r"\s*\[image\]\s*", message or "", re.IGNORECASE):
        return False
    for turn in reversed(history):
        if turn.get("role") == "agent":
            return POOL_PHOTO_MARKER in str(turn.get("text") or "")
    return False


def pool_shape_followup(message: str, history: list[dict[str, Any]]) -> bool:
    """Continue when the customer answers whether the pool is rectangular."""
    answer = (message or "").strip().casefold().strip(".!¿? ")
    if answer not in {"sí", "si", "no", "rectangular", "es rectangular",
                      *(option.casefold() for option in POOL_SHAPE_OPTIONS)}:
        return False
    for turn in reversed(history):
        if turn.get("role") != "agent":
            continue
        prompt = str(turn.get("text") or "").casefold()
        return "piscina" in prompt and "rectangular" in prompt
    return False


def border_plan(message: str, history: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    """Return confirmed quantities or the one missing detail to ask for."""
    message = normalize_customer_input(normalize_pool_border_terms(message))
    lead_texts = [normalize_customer_input(normalize_pool_border_terms(str(turn.get("text") or ""))) for turn in history
                  if turn.get("role") == "lead"]
    if re.search(r"\b(?:terraza|interior|fondo|piso)\b", message, re.IGNORECASE):
        return None, "¿Se refiere al borde recto con nariz de la piscina o a otro producto?"
    latest_first = [message, *reversed(lead_texts)]
    dimensions = None
    for text in latest_first:
        for match in _SIZE.finditer(text):
            if (_ITEM_SIZE_PREFIX.search(text[max(0, match.start() - 35):match.start()]) and
                    min(Decimal(v.replace(",", ".")) for v in match.groups()) >= _PIECE_SIDE_MIN):
                continue
            sides = tuple(Decimal(value.replace(",", ".")) for value in match.groups())
            unit = _OTHER_UNITS.search(text[match.end():match.end() + 18])
            # «600x300» or «600x300 cm»: a pool side is at most 50 m, so three-digit
            # sides are centimetres.
            # «200 x 150 m» says metres: not centimetres, so it stays an absurd pool.
            metres = _METRES_AT_END.search(text[match.start():match.end() + 6])
            if (unit and unit.group(0).lower().startswith(("cm", "cent"))) or \
                    (not unit and not metres and min(sides) >= 100):
                sides = tuple(side / 100 for side in sides)
            elif unit:
                return None, "¿Las medidas de la piscina están en metros?"
            dimensions = sides
            break
        if dimensions is not None:
            break
    if dimensions is None and any(re.search(r"\bpiscina\b", text, re.IGNORECASE)
                                  for text in latest_first):
        return None, _MEASUREMENT_QUESTION
    if dimensions is not None and (min(dimensions) <= 0 or max(dimensions) > 50):
        return None, POOL_SIZE_CONFIRMATION
    product = next((text for text in latest_first if
                    _REJECT_PRODUCT.search(text) or _OTHER_PRODUCT.search(text) or
                    _PRODUCT.search(text) or
                    (_WHALE.search(text) and "?" not in text)), None)
    if product and (_REJECT_PRODUCT.search(product) or _OTHER_PRODUCT.search(product)):
        return None, "¿Se refiere al borde recto con nariz de la piscina o a otro producto?"
    if product is None:
        return None, BORDER_MODEL_QUESTION
    whale = bool(_WHALE.search(product))
    # Only whale borders follow the pool's curves: a Roman pool is checked from
    # a photo because no two are alike. Straight borders go on rectangular pools.
    if whale and (roman_pool(message, history) or (
            pool_shape_followup(message, history) and
            re.fullmatch(r"\s*no(?:\s+es\s+rectangular)?[.!? ]*", message, re.IGNORECASE))):
        return None, POOL_PHOTO_REQUEST
    shape = next((text for text in latest_first if _OTHER_SHAPE.search(text) or
                  _says_roman(text) or
                  re.search(r"\bno\s+(?:es\s+)?rectangular\b", text, re.IGNORECASE) or
                  _RECTANGULAR.search(text)), None)
    if not whale:
        shape = "rectangular"
    if shape is None and pool_shape_followup(message, history) and \
            re.fullmatch(r"\s*(?:s[ií]|rectangular|es rectangular)[.!? ]*", message,
                         re.IGNORECASE):
        shape = "rectangular"
    if shape and (_OTHER_SHAPE.search(shape) or _says_roman(shape) or
                  re.search(r"\bno\s+(?:es\s+)?rectangular\b", shape, re.IGNORECASE)):
        return None, POOL_PHOTO_REQUEST
    if dimensions is None:
        return None, _MEASUREMENT_QUESTION
    if shape is None:
        return None, POOL_SHAPE_QUESTION
    notes = []
    if any((side * 2) % 1 for side in dimensions):
        # Pieces are 50 cm: «9,60 × 4» used to stop at «Necesito confirmar los cortes»
        # and the customer got no answer (2026-11-10). Each side is rounded up to the
        # next half metre and the team checks the cut in the internal draft.
        measured = dimensions
        dimensions = tuple((side * 2).to_integral_value(rounding=ROUND_CEILING) / 2
                           for side in dimensions)
        shown = lambda sides: " × ".join(_metres(side) for side in sides)
        notes.append(f"Medidas {shown(measured)} m redondeadas a {shown(dimensions)} m "
                     "para el cálculo: revisar cortes.")
    width, length = dimensions
    perimeter = 2 * (width + length)
    straight = int(perimeter * 2)
    model = "ballena" if whale else "recto"
    return {"width": width, "length": length, "straight": straight, "corners": 4,
            "border_id": BORDER_ITEM_IDS[model], "review_notes": notes}, ""


def _metres(value: Decimal) -> str:
    """«9,6» or «4»: a pool side as the team writes it."""
    text = format(value.normalize(), "f")
    return text.replace(".", ",")


def wants_border_budget(message: str) -> bool:
    """Use the structured budget for a confirmed pool-border order."""
    message = normalize_customer_input(normalize_pool_border_terms(message))
    if _REJECT_PASTELON.search(message):
        return False
    if wants_product_quote(message) or (_COUNT.search(message) and _PIECES.search(message)):
        return True
    if (re.search(r"\b(?:no\s+(?:necesito|quiero|busco)|modelo|terraza|interior|fondo|piso)\b",
                  message, re.IGNORECASE) or
            _PRODUCT.search(message) or _OTHER_PRODUCT.search(message)):
        return False
    return bool(_GENERIC_PASTELON_REQUEST.search(message) or
                _POOL_BORDER_REQUEST.search(message))


def wants_product_quote(message: str) -> bool:
    """A price request or a shared delivery detail can complete a known order."""
    message = normalize_customer_input(message)
    if shipping_price_request(message) or _OTHER_QUOTED_PRODUCT.search(
            _WITHOUT_INSTALLATION.sub("", message)):
        return False
    return bool(_PRICE_REQUEST.search(message) or _DELIVERY_DETAIL.search(message.strip()))


def _money(value: Any) -> str:
    return "$" + f"{round(value):,}".replace(",", ".")


def paver_price_reply(message: str, pricing: dict[str, Any], data: Any = None) -> str | None:
    """List price of a paver model, a paver size or the durmiente, read from the
    client's price list; None when the message asks for something else or the list
    has no price for it."""
    if (not _PRICE_REQUEST.search(message) or shipping_price_request(message) or
            re.search(r"\bbordes?\b", message, re.IGNORECASE)):
        return None
    unit = {item.get("id"): item.get("unit_price") for item in pricing.get("items", [])
            if item.get("unit_price")}
    if _DURMIENTE.search(message):
        price = unit.get(LOSETASCHILE_PRICE_ID_DURMIENTE)
        return f"El durmiente es de 16x40 y vale {_money(price)} c/u." if price else None
    model = next((label for label, pattern in _PAVER_MODEL_NAMES if pattern.search(message)), None)
    if model:
        price_id = LOSETASCHILE_PAVER_PRICE_IDS.get(model, LOSETASCHILE_PAVER_PRICE_ID)
        price, size = unit.get(price_id), regla_de(data, "tamanos_pieza").get(price_id)
        name = model.replace(" 50×50", "")
        return (f"El pastelón {name} es de {size} y vale {_money(price)} c/u."
                if price and size else None)
    if not re.search(r"\bpastel[oó]n(?:es)?\b|\b(?:40\s*[x×]\s*40|50\s*[x×]\s*50)\b",
                     message, re.IGNORECASE):
        return None
    sizes = (("40x40", unit.get(LOSETASCHILE_PAVER_PRICE_ID)),
             ("50x50", unit.get(LOSETASCHILE_PRICE_ID_PASTELON_50)))
    named = [size for size, _ in sizes if re.search(size.replace("x", r"\s*[x×]\s*"), message, re.IGNORECASE)]
    priced = [(size, price) for size, price in sizes if price and (not named or size in named)]
    if not priced:
        return None
    return "Los pastelones de " + " y ".join(
        f"{size} valen {_money(price)} c/u" if i == 0 else f"los de {size}, {_money(price)} c/u"
        for i, (size, price) in enumerate(priced)) + "."


def shipping_price_request(message: str) -> bool:
    """Shipping needs a separate human quote, even if an order is known."""
    if _MIXED_SHIPPING_AND_PRODUCTS.search(message):
        return False
    return bool(_DIRECT_SHIPPING_PRICE.search(message) or
                (_SHIPPING_PRICE.search(message) and not _ORDER_TOPIC.search(message)))


def format_product_quote(plan: dict[str, Any], quote: dict[str, Any]) -> str | None:
    """Present only the product subtotal; shipping has no verified price."""
    lines = {line["id"]: line for line in quote.get("lines", [])}
    straight = lines.get(plan.get("border_id") or BORDER_ITEM_IDS["recto"])
    corners = lines.get("esquina-piscina-50x50")
    if (quote.get("currency") != "CLP" or quote.get("iva_rate") != 0 or
            quote.get("unmatched") or not straight or not corners or
            straight["qty"] != plan["straight"] or corners["qty"] != plan["corners"]):
        return None
    money = lambda value: "$" + f"{round(value):,}".replace(",", ".")
    return ("📋 *Presupuesto de productos*\n"
            f"• {straight['name']}: {straight['qty']} × "
            f"{money(straight['unit_price'])} = {money(straight['subtotal'])}\n"
            f"• Esquina piscina 50x50: {corners['qty']} × "
            f"{money(corners['unit_price'])} = {money(corners['subtotal'])}\n"
            f"*Total productos: {money(quote['total'])}*\n"
            "Despacho: por cotizar.")
