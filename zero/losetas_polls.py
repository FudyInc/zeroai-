"""Poll definitions and answer parsing for the LosetasChile WhatsApp flow."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from .client_data import regla_de
from .config import WHATSAPP_REVIEW_NOTICES
from .customer_text import normalize as normalize_customer_input
from .losetas_text import closest, normalize_customer_text, plain


PRODUCT_POLL_QUESTION = "¿Qué producto está buscando?"
PRODUCT_POLL_BORDERS = "Bordes de piscina"
PRODUCT_POLL_PASTELONES = "Pastelones"
PRODUCT_POLL_OPTIONS = (PRODUCT_POLL_BORDERS, PRODUCT_POLL_PASTELONES)

COLOR_POLL_QUESTION = "¿Qué color prefiere?"
COLOR_POLL_OPTIONS = ("Anaranjado", "Blanco", "Rojo", "Crema", "Beige", "Gris", "Amarillo")

DELIVERY_POLL_QUESTION = "¿Cómo prefiere recibir su pedido?"
DELIVERY_POLL_DELIVERY_LOCATION = "📍 Despacho · compartir ubicación"
DELIVERY_POLL_DELIVERY_ADDRESS = "✍️ Despacho · escribir dirección"
DELIVERY_POLL_FACTORY_PICKUP = "🏭 Retiro en fábrica"
DELIVERY_POLL_OPTIONS = (DELIVERY_POLL_DELIVERY_LOCATION, DELIVERY_POLL_DELIVERY_ADDRESS,
                         DELIVERY_POLL_FACTORY_PICKUP)

FACTORY_ADDRESS = "Los Granados 029, La Pintana"
# Same location PoolEdge shares with customers (docs/ficha-pooledge.md).
FACTORY_MAP_URL = "https://maps.app.goo.gl/yd4CKEr1bqi7RwsZA"


BORDER_MODEL_QUESTION = "¿Qué modelo de borde le interesó más?"
BORDER_MODEL_STRAIGHT = "Borde recto con nariz 50×50"
BORDER_MODEL_WHALE = "Borde ballena 50×40"
BORDER_MODEL_OPTIONS = (BORDER_MODEL_STRAIGHT, BORDER_MODEL_WHALE)

PAVER_AREA_QUESTION = "¿Cuántos m² necesita cubrir con pastelones?"
PAVER_MODEL_QUESTION = "¿Qué pastelón del catálogo le interesó más?"
# Octagonal Piedra salió del menú el 2026-11-03 (Diego). Los modelos 6 a 11 se sumaron
# el 2026-11-09 al final, para que 1–5 sigan significando lo mismo en chats abiertos.
PAVER_MODEL_OPTIONS = ("Laja española", "Ladrillo cruzado", "Sol", "Sol rústico",
                       "Gregoriano", "Adoquín", "Flor de lis", "Corrugado 50×50",
                       "Liso 50×50", "Deck madera 50×50", "Extensión piscina 50×50")

PAVER_REVIEW_SUFFIX = " está en revisión del equipo; le escribimos por este chat."
_PAVER_REVIEW_SENTENCE = re.compile(r"Su presupuesto de .*?" + re.escape(PAVER_REVIEW_SUFFIX))


def paver_review_sentence(order: dict[str, Any]) -> str:
    """The status of a complete paver order, in the customer's own terms."""
    color = f" {str(order['color']).casefold()}" if order.get("color") else ""
    detail = str(order.get("delivery_detail") or "")
    delivery = (" con retiro en fábrica" if detail.startswith("Retiro en fábrica")
                else " con despacho" if detail else "")
    return f"Su presupuesto de {order['area_m2']} m² de {order['model']}{color}{delivery}" \
        + PAVER_REVIEW_SUFFIX


def border_review_sentence(color: str | None = None, delivery_detail: str | None = None) -> str:
    """The same review sentence for a border budget, so the review state covers it too.

    It used to say «pendiente de revisión por nuestro equipo», which nothing read:
    a «1» right after it went to the model, which asked what «1» meant (live 2026-11-09)."""
    tone = f" {str(color).casefold()}" if color else ""
    detail = str(delivery_detail or "")
    delivery = (" con retiro en fábrica" if detail.startswith("Retiro en fábrica")
                else " con despacho" if detail else "")
    return f"Su presupuesto de bordes de piscina{tone}{delivery}" + PAVER_REVIEW_SUFFIX


def paver_review_status(history: list[dict[str, Any]], now: datetime | None = None,
                        pending: dict[str, Any] | None = None, data: Any = None) -> str | None:
    """The sentence we gave for a paver order in review, while the state has not expired.

    A turn without a readable timestamp counts as expired: never trap the chat."""
    now = now or datetime.now(timezone.utc)
    # A silent review is durable metadata, never a fabricated sent turn.
    if isinstance(pending, dict):
        history = [*history, {**pending, "role": "agent"}]
    for turn in reversed(history):
        if turn.get("role") != "agent":
            continue
        found = _PAVER_REVIEW_SENTENCE.search(str(turn.get("text") or ""))
        if not found:
            continue
        try:
            at = datetime.fromisoformat(str(turn.get("at")))
        except ValueError:
            return None
        if at.tzinfo is None:
            return None
        if now - at > timedelta(hours=regla_de(data, "horas_estado_revision")):
            return None
        return found.group(0)
    return None


_REVIEW_THANKS = (r"(?:muchas\s+)?gracias|ok|okey|okay|oka|listo|dale|perfecto|vale|genial|bacan|bkn"
                  r"|excelente|super|fantastico|buenisimo|buena|ya\s+po|de\s+una")
_REVIEW_STATUS_MESSAGE = re.compile(
    rf"(?:{_REVIEW_THANKS})(?:\s+(?:{_REVIEW_THANKS}))*|y|ya|entendido|de acuerdo"
    r"|cuando\s+(?:me\s+)?(?:llega|mandan|envian|enviaran|mandaran|estara)\s+(?:el\s+)?"
    r"(?:presupuesto|cotizacion)|como\s+(?:va|vamos)\s+(?:mi\s+)?(?:pedido|presupuesto)"
    # While the budget is with the team, a stray digit, «alo?», «no entendí» or
    # «estábamos en un presupuesto» is the customer asking where things are (live 2026-11-09).
    r"|\d{1,2}|no|si|alo+|hola+\s+alo+|sigues?\s+ahi|hay\s+alguien(?:\s+ahi)?"
    r"|no\s+entend\w*(?:\s+nada)?|que\s+paso|y\s+(?:el|mi)\s+(?:presupuesto|cotizacion|pedido)"
    r"|(?:est[a-z]+\s+)?(?:en|con)\s+(?:un|el|mi)\s+(?:presupuesto|cotizacion|pedido)")
_ACK_EMOJI = set("\U0001F44D\U0001F44C\U0001F64F\u2705\U0001F91D\U0001F3FB\U0001F3FC"
                 "\U0001F3FD\U0001F3FE\U0001F3FF \ufe0f")


def review_thanks(message: str) -> bool:
    """Only thanks or an acknowledgement: «ok gracias», «bkn», «fantástico», 👍."""
    value = " ".join((message or "").split())
    return bool(value) and (bool(re.fullmatch(rf"(?:{_REVIEW_THANKS})(?:\s+(?:{_REVIEW_THANKS}))*",
                                              plain(value)))
                            or all(char in _ACK_EMOJI for char in value))


def paver_review_reply(message: str, history: list[dict[str, Any]],
                       is_greeting: bool = False, status: str | None = None,
                       data: Any = None) -> str | None:
    """The status sentence when the message only acknowledges, asks for the status,
    or repeats a message the order already answered; None for anything else."""
    status = status or paver_review_status(history, data=data)
    value = " ".join((message or "").split())
    if not status or not value:
        return None
    if is_greeting:  # «hola» mid-review: the status, not the product menu again
        return status
    repeat = any(turn.get("role") == "lead" and
                 " ".join(str(turn.get("text") or "").split()).casefold() == value.casefold()
                 for turn in history)
    if (repeat or _REVIEW_STATUS_MESSAGE.fullmatch(plain(value)) or
            all(char in _ACK_EMOJI for char in value)):
        return status
    return None


POOL_SHAPE_QUESTION = "¿La piscina es rectangular?"
POOL_SHAPE_OPTIONS = ("Sí, es rectangular", "No es rectangular")

CHOICE_PROMPTS = {
    "shape": (POOL_SHAPE_QUESTION, POOL_SHAPE_OPTIONS),
    "paver_model": (PAVER_MODEL_QUESTION, PAVER_MODEL_OPTIONS),
    "border_model": (BORDER_MODEL_QUESTION, BORDER_MODEL_OPTIONS),
    "product": (PRODUCT_POLL_QUESTION, PRODUCT_POLL_OPTIONS),
    "color": (COLOR_POLL_QUESTION, COLOR_POLL_OPTIONS),
    "delivery": (DELIVERY_POLL_QUESTION, DELIVERY_POLL_OPTIONS),
}
# Questions the WhatsApp Web bridge can send as a poll (poll-definitions.js).
WHATSAPP_WEB_POLL_KEYS = frozenset({"product", "color", "delivery"})
def numbered_choices(key: str, reply: str = "") -> str:
    """Keep the flow open-ended; categorical options live in the wording only."""
    question, _options = CHOICE_PROMPTS[key]
    return "" if question.casefold() in (reply or "").casefold() else question


_plain = plain

_KEYCAP_RE = re.compile("([0-9])\ufe0f?\u20e3")


def _without_keycaps(message: str) -> str:
    """«9️⃣» as «9»: every keycap digit, not only the ones a list offers."""
    return _KEYCAP_RE.sub(r"\1", (message or "").strip())


_ORDINALS = {"uno": 1, "una": 1, "primero": 1, "primera": 1, "dos": 2, "segundo": 2,
             "segunda": 2, "tres": 3, "tercero": 3, "tercera": 3, "cuatro": 4, "cuarto": 4,
             "cuarta": 4, "cinco": 5, "quinto": 5, "quinta": 5, "seis": 6, "sexto": 6,
             "sexta": 6, "siete": 7, "septimo": 7, "septima": 7}
# Words around a menu answer that carry no choice of their own: «quiero el 2 porfa».
_FILLER = frozenset("el la lo opcion numero nro n quiero prefiero elijo escojo me "
                    "quedo con porfa por favor gracias ok oka okey ya esa ese esta este "
                    "de seria sera mejor va dale bueno a al te mando paso yo voy "
                    # «6 perdón»: a corrected pick is still a pick (seen live 2026-10-28).
                    "perdon disculpa disculpe sorry era es".split())
# Joiners that only matter in the product question: «bordes y extensión».
_PRODUCT_FILLER = frozenset("y e con para de mi la piscina".split())
# Loose words that point to one option, per question («retiro», «el recto»).
_ALIASES = {
    # La extensión y el rompeolas (borde con nariz) son piezas de la línea de bordes.
    "product": {"bordes": 0, "borde": 0, "piscina": 0, "pastelones": 1, "pastelon": 1,
                "extension": 0, "extensiones": 0, "rompeolas": 0, "nariz": 0},
    "delivery": {"retiro": 2, "retirar": 2, "retiramos": 2, "fabrica": 2, "buscar": 2,
                 "direccion": 1, "escribo": 1, "escribir": 1,
                 "ubicacion": 0, "despacho": 0, "domicilio": 0, "envio": 0, "enviar": 0,
                 "despachen": 0, "traigan": 0},
    "border_model": {"recto": 0, "nariz": 0, "rompeolas": 0, "ballena": 1},
    "paver_model": {"laja": 0, "espanola": 0, "ladrillo": 1, "cruzado": 1, "rustico": 3,
                    "gregoriano": 4, "gregioriano": 4, "adoquin": 5, "flor": 6, "lis": 6,
                    "liz": 6, "corrugado": 7, "liso": 8, "deck": 9, "madera": 9,
                    "extension": 10},
    "shape": {"si": 0, "s": 0, "sip": 0, "rectangular": 0, "correcto": 0,
              "redonda": 1, "ovalada": 1, "irregular": 1, "circular": 1},
}


# «¿hacen despacho a Rancagua?» names an option but asks about it.
_QUESTION = re.compile(r"\?|^\s*¿|\b(?:cu[aá]nto|cuesta|cu[aá]l|qu[eé]|c[oó]mo|d[oó]nde|"
                       r"hacen|tienen|hay|puedo|pueden|sirve|precio|valor)\b", re.IGNORECASE)
# A message that asks: «?», «¿», or a question opening without the marks, as
# WhatsApp often goes («aparte de laja que otros tienen», «tienen adoquín»).
_ASKS = re.compile(r"\?|¿|^\s*(?:aparte\s+del?|adem[aá]s\s+del?|qu[eé]|cu[aá]l(?:es)?|"
                   r"cu[aá]nto|c[oó]mo|d[oó]nde|tienen|tiene|hay|hacen|venden|sirve|"
                   r"se\s+puede|pueden|puedo)\b", re.IGNORECASE)


def asks_question(message: str) -> bool:
    """True when the customer asks something; a named product there is not a pick."""
    return bool(_ASKS.search(message or ""))


_NEGATION = frozenset({"no", "sin", "pero", "nunca", "ninguno", "ninguna", "tampoco"})
# «ya», «yapo», «sipo»: un sí en Chile («Yapon» no se entendió, cliente real 2026-11-11).
CHILEAN_YES = frozenset({"si", "s", "sip", "sii", "sipo", "si po", "ya", "yapo", "ya po",
                         "yapon", "ya pon", "dale", "ok", "oka", "okey", "okay", "claro",
                         "claro que si", "obvio", "exacto", "correcto", "si es", "eso"})
_UNSURE = re.compile(r"\b(?:no se|nose|ni idea|no estoy segur[oa]|los dos|las dos|"
                     r"ambos|ambas|todos|todas)\b")


def _menu_number(typed: str, size: int) -> int | None:
    """«2», «el 2», «quiero la dos»: one number and nothing else meaningful."""
    words = typed.split()
    numbers = [int(w) if w.isdigit() else _ORDINALS[w] for w in words
               if w.isdigit() or w in _ORDINALS]
    rest = [w for w in words if not (w.isdigit() or w in _ORDINALS) and w not in _FILLER]
    if len(numbers) == 1 and not rest and 1 <= numbers[0] <= size:
        return numbers[0]
    return None


def _option_from_words(key: str, typed: str, options) -> str | None:
    """An option named loosely: exact name, a distinctive word, or a near spelling."""
    core = [w for w in typed.split() if w not in _FILLER and
            not (key == "product" and w in _PRODUCT_FILLER)]
    text = " ".join(core)
    by_plain = {_plain(option): option for option in options}
    if text in by_plain:
        return by_plain[text]
    # A keyword only answers the list when it is (almost) the whole message:
    # «no me gusta el recto» or «si pero tiene forma de L» must not pick it.
    if len(core) > 2 or _NEGATION & set(core):
        return None
    aliases = _ALIASES.get(key, {})
    hits = set()
    for word in core:
        if word in aliases:
            hits.add(aliases[word])
        elif len(word) >= 5 and (near := closest(word, aliases, cutoff=0.85)):
            hits.add(aliases[near])  # «octogonal», «retiramo»
    # «sol rústico» names option 4, but «sol» alone is option 3.
    if key == "paver_model" and "sol" in core and not hits:
        hits = {2}
    if len(hits) == 1:
        return options[hits.pop()]
    if text and len(core) <= 3:
        near = closest(text, by_plain, cutoff=0.8)
        if near:
            return by_plain[near]
    return None


# What each menu is about, to recognise the model asking it again in its own words:
# «Elige un color entre 1 y 7» (seen live 2026-11-07, then «7» went to the delivery menu).
_REASK_TOPIC = {"color": r"colou?r(?:es)?", "border_model": r"modelo|borde",
                "paver_model": r"modelo|pastel", "product": r"producto",
                "delivery": r"entrega|despacho|retiro|recib", "shape": r"rectangular|forma"}
_REASK_RANGE = re.compile(r"\b(?:entre\s+(?:el\s+)?1\s+y|del\s+1\s+al)\s+(\d+)|\belige\b",
                          re.IGNORECASE)


def _menu_of(prompt: str) -> str | None:
    """The menu a single agent turn leaves open: its own question, or a re-ask of one."""
    text = prompt.casefold()
    for key, (question, _) in CHOICE_PROMPTS.items():
        if question.casefold() in text:
            return key
    asked = _REASK_RANGE.search(text)
    if not asked:
        return None
    count = int(asked.group(1)) if asked.group(1) else None
    found = [key for key, topic in _REASK_TOPIC.items()
             if re.search(rf"\b(?:{topic})", text) and
             count in (None, len(CHOICE_PROMPTS[key][1]))]
    return found[0] if len(found) == 1 else None


def canonical_choice(message: str, history: list[dict[str, Any]]) -> str | None:
    """Turn «2», «opción 2» or a typed option name into the exact option text.

    Only an answer to the latest agent prompt counts: a later agent message
    closes the question, as with poll votes.
    """
    value = _without_keycaps(message)
    answered = set()
    for turn in reversed(history):
        if turn.get("role") != "agent":
            answered.add(str(turn.get("text") or "").strip().casefold())
            continue
        key = _menu_of(str(turn.get("text") or ""))
        if key:
            options = CHOICE_PROMPTS[key][1]
            if answered & {option.casefold() for option in options}:
                # Already answered: a later «2» belongs to a question we failed
                # to record (the color image), not to this one.
                return None
            typed = _plain(normalize_customer_text(value))
            if len(typed.split()) > 8 or _QUESTION.search(value) or _UNSURE.search(typed):
                return None  # a question or a doubt, not an answer to the list
            if key == "shape" and typed in ("no", "nop", "no es", "nopo"):
                return options[1]
            if key == "shape" and typed in CHILEAN_YES:
                return options[0]
            number = _menu_number(typed, len(options))
            if number:
                return options[number - 1]
            return _option_from_words(key, typed, options)
        return None
    return None


def invalid_choice(message: str, history: list[dict[str, Any]]) -> str | None:
    """The open numbered question when the reply is a bare number outside it.

    «8» to a seven-colour list went to the model, which improvised a reply that
    then hid the question from every later step (seen live 2026-10-27).
    """
    # One digit only: «20» or «14» is more likely m² or a quantity than a menu slip.
    # Filler words may surround it: «6 perdón», «el 6», «opción 7».
    words = _plain(_without_keycaps(message)).split()
    digits = [word for word in words if re.fullmatch(r"\d", word)]
    if len(digits) != 1 or any(word != digits[0] and word not in _FILLER for word in words):
        return None
    key = open_choice(history)
    if key is None:
        return None
    return None if 1 <= int(digits[0]) <= len(CHOICE_PROMPTS[key][1]) else key


def open_choice(history: list[dict[str, Any]]) -> str | None:
    """The numbered question the latest agent turn left open, if any."""
    answered = set()
    for turn in reversed(history):
        if turn.get("role") != "agent":
            answered.add(str(turn.get("text") or "").strip().casefold())
            continue
        key = _menu_of(str(turn.get("text") or ""))
        if key and answered & {option.casefold() for option in CHOICE_PROMPTS[key][1]}:
            return None  # same guard as canonical_choice
        return key
    return None


def reasks_open_choice(result: dict[str, Any], message: str,
                       history: list[dict[str, Any]]) -> str | None:
    """The open menu when a step would send it again for a message that is not
    an option: «¿Tiene otros modelos?» got the same list three times (live,
    2026-10-27). That message is a question to answer, not a missing choice."""
    key = open_choice(history)
    if key is None or canonical_choice(message, history):
        return None
    last = next((str(turn.get("text") or "") for turn in reversed(history)
                 if turn.get("role") == "agent"), "")
    # Only the very same message again: a step that answers something (the
    # shipping price, a typed size) and re-attaches the menu is doing its job.
    # The stored turn also carries the numbered options the sender appended.
    reply = " ".join(str(result.get("reply") or "").split())
    return key if reply and " ".join(last.split()).startswith(reply) else None


# «me gustó el bullnose» to the border list: the model answered «Perfecto, el
# bullnose queda muy bien» and moved on (ensayo 2026-11-09). A named preference
# that is not an option is a slip, said plainly.
_NAMED_PREFERENCE = re.compile(
    r"(?:me\s+gusto|me\s+gustaria|me\s+interesa|prefiero|quiero|me\s+quedo\s+con|elijo)"
    r"\s+(?:mas\s+)?(?:el|la|los|las|un|una)\s+([a-z]+(?:\s+[a-z]+)?)")
_NOT_A_NAME = {"mas", "otro", "otra", "mismo", "misma", "primero", "segundo", "barato",
               "barata", "economico", "caro", "mejor", "que", "de", "modelo", "borde",
               "bordes", "catalogo", "presupuesto", "cotizacion", "precio",
               # Attributes and pieces, not models: «quiero el pulido», «la esquina».
               "redondeado", "redondo", "pulido", "liso", "rugoso", "antideslizante",
               "esquina", "esquinas", "grande", "chico", "ancho", "angosto", "blanco",
               "gris", "negro", "azul", "celeste", "verde", "cafe", "rosado", "terracota",
               "natural", "claro", "oscuro", "color", "tono"}


def unknown_option_named(message: str, key: str) -> str | None:
    """The name a customer prefers when it is none of the open menu's options."""
    found = _NAMED_PREFERENCE.fullmatch(_plain(message))
    if not found:
        return None
    name = found.group(1)
    if set(name.split()) & _NOT_A_NAME:
        return None
    if any(set(name.split()) & set(_plain(option).split())
           for option in CHOICE_PROMPTS[key][1]):
        return None
    return name


CHOICE_SLIP_MARK = "no está entre las opciones"


def choice_slip_reply(message: str, key: str) -> str:
    """Ask for a valid option without repeating the whole question."""
    count = len(CHOICE_PROMPTS[key][1])
    valid = "1 o 2" if count == 2 else f"un número del 1 al {count}"
    number = (re.search(r"\d+", _without_keycaps(message)) or [_without_keycaps(message)])[0]
    return f"El {number} {CHOICE_SLIP_MARK}. Elija {valid}."


# Closes an answer given mid-menu: the menu stays open for the next number.
# The closing repeats the open question with its options: a bare «elige una opción
# de la lista» left a customer asking «¿cuál lista?» (cliente del anuncio, 2026-11-10).
MENU_ASIDE_CLOSING = "Para seguir con su pedido:"
# Turns stored before 2026-11-11 close with this sentence; they are still asides.
_LEGACY_ASIDE_CLOSING = "Para seguir, elige una opción de la lista con su número."
MENU_ASIDE_MARKS = (MENU_ASIDE_CLOSING, _LEGACY_ASIDE_CLOSING)


def menu_aside_closing(key: str) -> str:
    """The closing of a mid-menu answer: the open question and its numbered options."""
    return f"{MENU_ASIDE_CLOSING}\n{numbered_choices(key)}"


_WHICH_LIST = re.compile(
    r"\b(?:cu[aá]l|qu[eé]|que|cual|d[oó]nde\s+(?:est[aá]|esta)\s+la)\s+"
    r"(?:lista|opci[oó]n|opciones|men[uú])\b|"
    r"\bno\s+(?:veo|me\s+lleg[oó]|aparece)\s+(?:la\s+|ninguna\s+)?(?:lista|opciones?)\b",
    re.IGNORECASE)


def asks_which_list(message: str) -> bool:
    """«¿Cuál lista?», «qué opciones», «no veo la lista»."""
    return bool(_WHICH_LIST.search(message or ""))


def without_choice_slips(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """History as the steps read it, with the open menu still the last question.

    A wrong number and our «choose a valid option» notice are dropped together.
    An answer given mid-menu, or a review notice, is dropped alone: the
    customer's message stays, since it may carry m² or measurements.
    """
    out: list[dict[str, Any]] = []
    for turn in history:
        text = str(turn.get("text") or "")
        if turn.get("role") != "agent":
            out.append(turn)
        elif CHOICE_SLIP_MARK in text:
            if out and out[-1].get("role") != "agent":
                out.pop()  # the wrong number itself, nothing older
        elif (not any(mark in text for mark in MENU_ASIDE_MARKS) and
              text.strip() not in WHATSAPP_REVIEW_NOTICES):
            out.append(turn)
    return out


def _previous_poll(message: str, history: list[dict[str, Any]]) -> str | None:
    choice = (message or "").strip()
    for turn in reversed(history):
        if turn.get("role") != "agent":
            continue
        prompt = str(turn.get("text") or "")
        for key, question, options in (("product", PRODUCT_POLL_QUESTION, PRODUCT_POLL_OPTIONS),
                                       ("color", COLOR_POLL_QUESTION, COLOR_POLL_OPTIONS),
                                       ("delivery", DELIVERY_POLL_QUESTION, DELIVERY_POLL_OPTIONS)):
            if question.casefold() in prompt.casefold():
                if any(choice.casefold() == option.casefold() for option in options):
                    return key
                return None
        return None
    return None


def category_for_poll_choice(message: str, history: list[dict[str, Any]]) -> str | None:
    """Return a PDF category only for a choice that answered our product poll."""
    if _previous_poll(message, history) != "product":
        return None
    choice = (message or "").strip().casefold()
    if choice == PRODUCT_POLL_BORDERS.casefold():
        return "bordes"
    if choice == PRODUCT_POLL_PASTELONES.casefold():
        return "pastelones"
    return None


def selected_category_from_history(history: list[dict[str, Any]]) -> str | None:
    """Find the latest category selected in text or through our product poll."""
    for index in range(len(history) - 1, -1, -1):
        turn = history[index]
        if turn.get("role") == "agent" and PAVER_AREA_QUESTION in str(turn.get("text") or ""):
            return "pastelones"  # asked after a price question: the paver flow is open
        if turn.get("role") != "lead":
            continue
        choice = str(turn.get("text") or "").strip().casefold()
        # «bordes para una piscina de 7 por 3,5» or a border model picked by name
        # is a border order too; missing them left factory pickup without a quote.
        if re.search(r"\bbordes?\s+(?:de|para)\s+(?:(?:la|una|mi)\s+)?piscinas?\b"
                     r"|\bbordes?\s+(?:rectos?|ballena)\b", choice):
            return "bordes"
        if re.search(r"\bpastelones?\b", choice):
            return "pastelones"
        if choice not in {option.casefold() for option in PRODUCT_POLL_OPTIONS}:
            continue
        if any(previous.get("role") == "agent" and
               PRODUCT_POLL_QUESTION.casefold() in str(previous.get("text") or "").casefold()
               for previous in history[:index][-4:]):
            return "bordes" if choice == PRODUCT_POLL_BORDERS.casefold() else "pastelones"
    return None


_BARE_PRODUCT = re.compile(
    r"[\s¡]*(?:(?:quiero|busco|necesito|me\s+interesan?|cotizar)\s+)?"
    r"(?:(?:los|unos|el|un)\s+)?"
    r"(?:(?P<borders>bordes?(?:\s+(?:de|para)\s+(?:la\s+)?piscinas?|\s+piscinas?)?)|"
    r"(?P<pavers>pastel[oó]n(?:es)?"
    r"(?:\s+(?:para|de)\s+(?:(?:la|mi|una)\s+)?(?:piscina|terraza|patio))?))[\s!.,]*",
    re.IGNORECASE)


def direct_product_category(message: str) -> str | None:
    """Recognize a clear category request without interpreting catalog questions."""
    value = normalize_customer_input(message).strip()
    # The product name alone answers the product question even when the lead
    # types it instead of voting. Seen live (2026-10-15): «Bordes de piscina»
    # reached the model, and no PDF or color poll was sent. A question
    # («¿Pastelones?») is not a selection and keeps its own path.
    bare = _BARE_PRODUCT.fullmatch(value)
    if bare:
        return "bordes" if bare.group("borders") else "pastelones"
    if not re.search(r"\b(?:quiero|busco|necesito|me interesan|cotizar|presupuesto)\b",
                     value, re.IGNORECASE):
        return None
    borders = bool(re.search(r"\bbordes?\s+(?:de|para)\s+(?:(?:la|mi|una|nuestra|el)\s+)?piscinas?\b",
                             value, re.IGNORECASE))
    pavers = bool(re.search(r"\bpastelones?\b", value, re.IGNORECASE))
    return "bordes" if borders and not pavers else "pastelones" if pavers and not borders else None


def poll_answer_for_history(message: str, history: list[dict[str, Any]]) -> str | None:
    """Map a vote to its prompt; unknown/free-text answers remain untouched."""
    return _previous_poll(message, history)


_PAVER_AREA = re.compile(
    r"\b(\d+(?:[.,]\d+)?)\s*(?:m\s*(?:2|²)|m(?:ts?|trs?)\s*(?:2|²)|metros?\s*(?:cuadrados?|2|²))",
    re.IGNORECASE,
)
_DIMENSIONS = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:x|×|por)\s*"
                         r"(\d{1,3}(?:[.,]\d{1,2})?)\b", re.IGNORECASE)
# A paved area is metres on a side: 40x40 or 60x40 are piece sizes in centimetres.
_MAX_AREA_SIDE_M = 30


def _dimension_area(text: str) -> str | None:
    """«5 x 6» answers «¿cuántos m²?» with 30; piece sizes are not an area."""
    found = _DIMENSIONS.search(text)
    if not found:
        return None
    left, right = (float(side.replace(",", ".")) for side in found.groups())
    if not 0 < max(left, right) <= _MAX_AREA_SIDE_M or min(left, right) <= 0:
        return None
    return f"{left * right:g}"
_PAVER_MODELS = (
    ("Laja española", re.compile(r"\blaja(?:\s+espa[nñ]ola)?\b", re.I)),
    ("Ladrillo cruzado", re.compile(r"\bladrillo\s+cruzado\b", re.I)),
    ("Sol rústico", re.compile(r"\bsol\s+r[uú]stico\b", re.I)),
    ("Sol", re.compile(r"\bsol\b", re.I)),
    ("Adoquín", re.compile(r"\badoqu[ií]n(?:es)?\b", re.I)),
    ("Gregoriano", re.compile(r"\bgregi?oriano\b", re.I)),
    ("Flor de lis", re.compile(r"\bflor\s+de\s+li[sz]\b", re.I)),
    ("Corrugado 50×50", re.compile(r"\bcorrugados?\b", re.I)),
    # «liso» y «extensión» también se dicen de bordes: solo cuentan sin «borde» cerca.
    ("Liso 50×50", re.compile(r"^(?!.*\bbordes?\b).*\blisos?\b", re.I | re.S)),
    ("Deck madera 50×50", re.compile(r"\bdeck\b", re.I)),
    ("Extensión piscina 50×50", re.compile(r"^(?!.*\bbordes?\b).*\bextensi[oó]n(?:es)?\b",
                                          re.I | re.S)),
    ("40x40", re.compile(r"\b40\s*[x×]\s*40\b", re.I)),
    ("50x50", re.compile(r"\b50\s*[x×]\s*50\b", re.I)),
)


# The whole answer is the number: «30», «unos 30 metros», «aprox 30 mts». A
# longer sentence («3 metros de ancho») is a length, not the area.
# «80 metros seguramente» (cliente real, 2026-11-11) es 80 m²: la duda que acompaña
# al número no lo cambia. Va al presupuesto igual; la revisión humana lo confirma.
_AREA_HEDGE = (r"(?:unos|unas|aprox(?:imadamente)?\.?|app?rox\.?|como|son|ser[ií]an|ser[aá]n|"
               r"m[aá]s\s+o\s+menos|maso|creo\s+que|calculo\s+que|calculo|tal\s+vez|"
               r"quiz[aá]s?|seguramente|probablemente|aproximados?|redondos?|cuadrados?|"
               r"en\s+total|total|igual|como\s+mucho|m[aá]ximo|m[ií]nimo)")
_BARE_AREA = re.compile(rf"(?:{_AREA_HEDGE}[\s,]+)*"
                        r"(\d{1,4}(?:[.,]\d{1,2})?)\s*(?:m|mts?|mt|metros?)?\.?"
                        rf"(?:[\s,]+{_AREA_HEDGE})*[\s.!]*", re.IGNORECASE)


def paver_order_details(message: str, history: list[dict[str, Any]]) -> dict[str, str | None]:
    """Collect model and covered area only from answers after the paver prompt."""
    turns = list(history) + [{"role": "lead", "text": message}]
    prompt_index = -1
    for index in range(len(turns) - 1, -1, -1):
        turn = turns[index]
        prompt = str(turn.get("text") or "").casefold()
        if (turn.get("role") == "agent" and "cuántos m²" in prompt and
                "qué modelo" in prompt):
            prompt_index = index
            break
    if prompt_index < 0:
        for index in range(len(turns) - 1, -1, -1):
            turn = turns[index]
            if (turn.get("role") == "agent" and "cuántos m²" in
                    str(turn.get("text") or "").casefold()):
                prompt_index = index
                break
    answers = [str(turn.get("text") or "") for turn in turns[prompt_index + 1:]
               if turn.get("role") == "lead"] if prompt_index >= 0 else []
    candidate_text = normalize_customer_input(" ".join(answers))
    # «aparte de sol, adoquín y laja española, ¿qué material tienen?» nombra modelos
    # para preguntar, no para elegir (cliente real, 2026-11-11: quedó «Laja española»).
    chosen_text = normalize_customer_input(" ".join(a for a in answers if not asks_question(a)))
    model = next((label for label, pattern in _PAVER_MODELS if pattern.search(chosen_text)), None)
    area = _PAVER_AREA.search(candidate_text)
    # Also accept an explicit pool rectangle as a covered-area answer: «5 x 6» = 30 m².
    if not area:
        computed = _dimension_area(candidate_text)
        area = re.match(r"(.*)", computed) if computed else None
    following = turns[prompt_index + 1] if 0 <= prompt_index < len(turns) - 1 else {}
    if not area and following.get("role") == "lead":
        # «20» alone answers «¿Cuántos m²…?» only as the very next message: a
        # later «1» is a menu choice, not one square metre.
        normalized_following = normalize_customer_input(str(following.get("text") or "").strip())
        found = _BARE_AREA.fullmatch(normalized_following)
        area = found if found and float(found.group(1).replace(",", ".")) > 0 else None
    # Our own «Anoté 80 m².» is the latest word: a corrected area replaces the first.
    noted = [found.group(1) for turn in turns[prompt_index + 1:]
             if turn.get("role") == "agent"
             for found in [_NOTED_AREA.match(str(turn.get("text") or ""))] if found]
    if prompt_index >= 0 and noted:
        return {"model": model, "area_m2": noted[-1].replace(",", ".")}
    return {"model": model, "area_m2": area.group(1).replace(",", ".") if area else None}


_NOTED_AREA = re.compile(r"Anoté (\d+(?:[.,]\d+)?) m²")


def area_correction(message: str, history: list[dict[str, Any]]) -> str | None:
    """The new m² when the customer corrects the area while the model menu is open.

    «80» to the model list is not a slip: it is the area again (seen live
    2026-10-28, where it ended in human review and froze the chat).
    """
    if open_choice(history) != "paver_model":
        return None
    if canonical_choice(message, history) or any(
            pattern.search(message) for _, pattern in _PAVER_MODELS):
        return None  # «laja española, 40 m2» picks the model: the step reads both
    value = normalize_customer_input(_without_keycaps(message).strip())
    area = _PAVER_AREA.search(value)
    if area:
        rest = re.sub(r"\b(?:son|eran|mejor)\b", " ", _PAVER_AREA.sub(" ", value))
        if canonical_choice(re.sub(r"[\s,.;]+", " ", rest).strip(), history):
            return None  # «el 2, son 30 m2» picks a model too
        return area.group(1).replace(",", ".")
    # «mejor 6 x 5»: the area again, by its sides. An explicit m² above wins.
    computed = _dimension_area(value)
    if computed and float(computed) >= 10:
        return computed
    bare = re.fullmatch(r"(?:(?:mejor|son|eran|perd[oó]n|no|corrijo)[\s,]+)*"
                        r"(\d{1,4}(?:[.,]\d{1,2})?)\s*(?:m|mts?|metros?)?\.?", value,
                        re.IGNORECASE)
    # Two digits at least: a lone «7» is a slip on a six-item list, not 7 m².
    if bare and 10 <= float(bare.group(1).replace(",", ".")) <= 5000:
        return bare.group(1).replace(",", ".")
    return None


def current_order(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The turns since the latest product menu: a new order starts there.

    A «Gris» from last week's border order skipped the colour of today's
    pavers (seen live 2026-10-28).
    """
    for index in range(len(history) - 1, -1, -1):
        turn = history[index]
        if (turn.get("role") == "agent" and
                PRODUCT_POLL_QUESTION in str(turn.get("text") or "")):
            # The message that opened it stays: «hola, piscina de 4x8» carries data.
            while index and history[index - 1].get("role") != "agent":
                index -= 1
            return list(history[index:])
    return list(history)


def is_factory_pickup(message: str) -> bool:
    return (message or "").strip() == DELIVERY_POLL_FACTORY_PICKUP


# «Veo catálogo y respondo», «lo reviso y le aviso», «después te digo»: the
# customer asked for time. Repeating the question there reads as a bot.
_DEFERS = re.compile(
    r"\b(?:(?:lo |la |el |los )?(?:veo|reviso|miro|leo|chequeo|analizo)|dejame (?:ver|revisar)(?:lo|la|los|las)?|"
    r"voy a (?:ver|revisar|mirar))\b.*\b(?:y (?:te |le |les )?(?:respondo|aviso|digo|cuento|"
    r"escribo|confirmo)|luego|despues|mas (?:rato|tarde)|mañana|manana)\b"
    r"|^(?:luego|despues|mas (?:rato|tarde)) (?:te |le |les )?(?:respondo|aviso|digo|cuento|"
    r"escribo|confirmo)\b")


def customer_defers(message: str) -> bool:
    text = plain(message)
    return (bool(text) and len(text.split()) <= 10 and "?" not in (message or "") and
            not re.search(r"\d", text) and bool(_DEFERS.search(text)))


# «Gracias, luego consulto», «no quiero nada», «lo voy a pensar»: the customer closes or
# declines. Unlike a request for time, the chat gets a closing line instead of silence.
_THANKS = r"(?:muchas\s+)?gracias|ok|okey|okay|oka|listo|perfecto|vale|bueno|dale"
_CLOSES = re.compile(
    rf"(?:(?:{_THANKS})\s+)*(?:"
    r"(?:(?:luego|despues|mas\s+tarde|mas\s+rato|mañana|manana)\s+(?:te\s+|le\s+|les\s+)?"
    r"(?:consulto|veo|aviso|escribo|hablo|reviso|vuelvo|contacto|digo|miro)"
    r"|(?:te\s+|le\s+|les\s+)?(?:consulto|veo|aviso|escribo|hablo|reviso|vuelvo|miro)\s+"
    r"(?:luego|despues|mas\s+tarde|mas\s+rato|mañana|manana)"
    r"|lo\s+(?:voy\s+a\s+)?(?:pienso|pensar|pensare|ver|veo|reviso|revisar)(?:\s+(?:luego|despues|mas\s+tarde))?"
    r"|no\s+(?:quiero|necesito)\s+nada|no\s+gracias|por\s+ahora\s+no|no\s+por\s+ahora|nada\s+gracias"
    r"|ningun[oa](?:\s+(?:de\s+(?:esos|esas|los|las)|me\s+(?:gusta|sirve|interesa)))?|nada"
    r"|no\s+me\s+interesa|ya\s+no\s+(?:quiero|necesito)(?:\s+nada)?)"
    rf"|(?:{_THANKS}))(?:\s+(?:{_THANKS}))*")


_ACK_WORDS = r"ok|oka|okey|okay|dale|listo|vale|bueno|perfecto|ya|yapo|yapon|ya\s+po|sipo|si\s+po|sip"
_BARE_ACK = re.compile(rf"(?:{_ACK_WORDS})(?:\s+(?:{_ACK_WORDS}))*")


def customer_acknowledges(message: str) -> bool:
    """A bare «ok», «dale», «👍»: it agrees with nothing in particular."""
    value = " ".join((message or "").split())
    return bool(value) and (bool(_BARE_ACK.fullmatch(plain(value))) or
                            all(char in _ACK_EMOJI for char in value))


def customer_closes(message: str) -> bool:
    text = plain(message)
    return (bool(text) and len(text.split()) <= 8 and "?" not in (message or "") and
            not re.search(r"\d", text) and bool(_CLOSES.fullmatch(text)) and
            not customer_acknowledges(message))


# «45x40» a pastelones: esa medida no existe. El cliente recibe las medidas que sí
# hay, no el acuse genérico (cliente real, 2026-11-11). Lados de pieza en cm.
PAVER_SIZES = ("40×40", "50×50")
_PIECE_SIZE = re.compile(r"(?<![\d.,])(\d{2})\s*(?:x|×|por)\s*(\d{2})(?![\d.,])", re.IGNORECASE)


def unsupported_paver_size(message: str) -> str | None:
    """The piece size the customer wrote when PoolEdge does not make it."""
    found = _PIECE_SIZE.search(normalize_customer_input(message or ""))
    if not found:
        return None
    left, right = (int(side) for side in found.groups())
    if max(left, right) <= _MAX_AREA_SIDE_M or not 20 <= min(left, right) <= 100:
        return None  # «5 x 6» or «20 x 15» is the area in metres
    if {left, right} in ({40}, {50}):
        return None
    return f"{left}×{right}"


def paver_size_reply(size: str) -> str:
    return (f"Los pastelones vienen en {PAVER_SIZES[0]} y {PAVER_SIZES[1]} cm; "
            f"{size} no lo fabricamos. ¿Cuál le sirve?")


# «volver al inicio», «cargar de nuevo las medidas»: el cliente quiere rehacer el pedido
# o una parte. Se vuelve a ese punto en vez de seguir con los datos viejos.
_RESTART = re.compile(
    r"\b(?:volver|volvamos|vuelvo|partir|partamos|empezar|empecemos|comenzar|comencemos|"
    r"cargar|cargo|ingresar|reiniciar|rehacer|hacer)\b.{0,25}"
    r"\b(?:inicio|principio|cero|de\s+nuevo|otra\s+vez|denuevo|nuevamente)\b"
    r"|\b(?:de\s+nuevo|otra\s+vez|denuevo|nuevamente)\b.{0,20}\b(?:medidas?|metros?|m2)\b"
    r"|^\s*(?:reiniciar|reinicio|empezar\s+de\s+nuevo|desde\s+cero)\s*$",
    re.IGNORECASE)
_RESTART_MEASURES = re.compile(r"\b(?:medidas?|metros?|m2|m²|superficie|tama[nñ]o)\b", re.IGNORECASE)


def restart_request(message: str) -> str | None:
    """«measures» when only the measures start over, «order» for the whole order."""
    text = plain(message or "")
    if not text or len(text.split()) > 14 or not _RESTART.search(text):
        return None
    return "measures" if _RESTART_MEASURES.search(text) else "order"


# «fulget», «fullget», «full get», «fulguet», «fulgent», «fuljet»… (Diego, 2026-11-11).
_FULGET_RE = re.compile(r"\bf[uo]u?l{1,2}\s?(?:g{1,2}u?|j|y)e[nt]{1,2}h?s?\b")


def asks_for_fulget(message: str) -> bool:
    """El cliente nombra el fulget, que PoolEdge no fabrica."""
    return bool(_FULGET_RE.search(" ".join(_plain(message).split())))
