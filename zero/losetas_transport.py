"""Despacho por empresa de transporte para LosetasChile (Diego, 2026-12-19).

Si el destino queda fuera de la zona de despacho propio (Catapilco–Talca), el
presupuesto interno se publica primero en el grupo «Losetas Diego» con la pregunta
por el flete. La respuesta de la fábrica, citando ese mensaje, se copia tal cual en
el borrador, que recién entonces va al grupo de revisión. El código no interpreta
el monto: lo revisa Diego, como siempre."""
from __future__ import annotations

import logging
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Optional

from . import config

_MAP_COORDS = re.compile(r"maps\?q=(-?\d{1,2}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)")
_KM_PER_DEGREE_LAT = 111.0


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def outside_own_zone(latitude: float) -> bool:
    north = (config.LOSETASCHILE_OWN_DISPATCH_NORTH_LAT +
             config.LOSETASCHILE_OWN_DISPATCH_NORTH_MARGIN_KM / _KM_PER_DEGREE_LAT)
    south = (config.LOSETASCHILE_OWN_DISPATCH_SOUTH_LAT -
             config.LOSETASCHILE_OWN_DISPATCH_SOUTH_MARGIN_KM / _KM_PER_DEGREE_LAT)
    return latitude > north or latitude < south


def transport_destination(delivery_detail: Any) -> Optional[str]:
    """Etiqueta del destino si queda fuera de la zona propia; None si está dentro,
    es retiro o no se reconoce (entonces sigue el flujo de siempre)."""
    detail = " ".join(str(delivery_detail or "").split())
    if not detail or detail.startswith("Retiro en fábrica"):
        return None
    coords = _MAP_COORDS.search(detail)
    if coords:
        lat, lng = float(coords.group(1)), float(coords.group(2))
        # Solo Chile continental: otra cosa es un enlace raro y lo ve una persona.
        if -56 <= lat <= -17 and -76 <= lng <= -66 and outside_own_zone(lat):
            return f"la ubicación compartida ({coords.group(0).split('?q=')[1]})"
        return None
    text = detail.split(":", 1)[1] if ":" in detail else detail
    # En «calle 123, comuna» la comuna va al final: una calle «Concepción» no cuenta.
    segment = _plain(text.rsplit(",", 1)[-1])
    for place in config.LOSETASCHILE_TRANSPORT_PLACES:
        if re.search(rf"(?:^| ){re.escape(_plain(place))}(?: |$)", segment):
            return place
    return None


def factory_question(internal_budget: str, destination: str) -> str:
    question = config.LOSETASCHILE_TRANSPORT_QUESTION.format(destino=destination)
    return f"{internal_budget.rstrip()}\n\n{question}"


def hold_for_transport(memory: Any, client_id: str, message_id: str,
                       draft: dict[str, Any], destination: str) -> None:
    """Guarda el borrador hasta que la fábrica responda el flete en «Losetas Diego»."""
    pending = memory.clients.setdefault(client_id, {}).setdefault("transport_pending", {})
    pending[message_id] = dict(draft, destination=destination, status="waiting",
                               asked_at=datetime.now(timezone.utc).isoformat())
    for old in list(pending)[:-50]:
        pending.pop(old, None)


def _find_pending(pending: dict[str, Any], quoted_id: str) -> Optional[str]:
    from .losetas_review import _stanza
    if not quoted_id:
        return None
    if quoted_id in pending:
        return quoted_id
    stanza = _stanza(quoted_id)
    return next((key for key in pending if stanza and _stanza(key) == stanza), None)


def handle_factory_reply(memory: Any, message: dict[str, Any]) -> dict[str, Any]:
    """Una respuesta en «Losetas Diego» que cita una pregunta de flete pendiente:
    el borrador sale al grupo de revisión con esa respuesta. Todo lo demás se ignora."""
    from . import whatsapp_web
    from .client_data import client_data
    from .losetas_review import store_review_draft
    out: dict[str, Any] = {"matched": True, "manual_review": True, "factory_group": True}
    client_id = message.get("client") or ""
    answer = " ".join(str(message.get("text") or "").split())[:300]
    pending = memory.clients.get(client_id, {}).get("transport_pending") or {}
    key = _find_pending(pending, str(message.get("quoted_id") or ""))
    if not key or not answer or pending[key].get("status") != "waiting":
        return out
    held = pending[key]
    group_id = client_data(memory, client_id).review_group_id()
    text = held.get("text") or ""
    line = config.LOSETASCHILE_TRANSPORT_ANSWER_LINE.format(respuesta=answer)
    text = (text.replace(config.LOSETASCHILE_TRANSPORT_PENDING_LINE, line, 1)
            if config.LOSETASCHILE_TRANSPORT_PENDING_LINE in text else f"{text}\n{line}")
    held["status"] = "answered"
    held["answer"] = answer
    # Se marca antes de enviar: un envío incierto nunca se repite solo.
    memory.save()
    try:
        if not group_id:
            raise RuntimeError("Falta el grupo de revisión")
        result = whatsapp_web.send_group_text(client_id, message.get("to_phone_id", ""),
                                              group_id, text)
    except (RuntimeError, ValueError) as exc:
        held["status"] = "error"
        logging.warning("Borrador con flete no publicado en revisión: %s", exc)
        memory.log("transport_review_failed", client=client_id, lead=held.get("lead"), error=str(exc)[:200])
        memory.add_knowledge_gap(client_id, answer, "Publicar en revisión el borrador con el flete "
                                 "respondido en Losetas Diego", chat_id=held.get("chat_id") or "",
                                 lead_key=held.get("lead") or "", tipo="pedido")
        memory.save()
        return dict(out, error=str(exc))
    draft = {k: v for k, v in held.items()
             if k not in ("destination", "status", "asked_at", "answer")}
    store_review_draft(memory, client_id, result["id"], dict(draft, text=text))
    memory.log("transport_review_posted", client=client_id, lead=held.get("lead"))
    memory.save()
    return dict(out, posted=result["id"])
