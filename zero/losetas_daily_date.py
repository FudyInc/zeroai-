"""Fecha del día para los presupuestos de PoolEdge (Diego, 2026-12-19).

La fábrica da la fecha de entrega en el grupo «Losetas Diego» y esa respuesta vale para
todos los presupuestos del día: el borrador de revisión ya trae la fecha y Diego solo
confirma el despacho.

- Sin pregunta suelta a una hora fija (Diego, 2026-12-21: «aprovecha para disimularlo en
  el primer presupuesto que tengas»). El primer presupuesto del día va a «Losetas Diego»
  con «¿Para cuándo estamos dando fecha para este?». Si va por empresa de transporte, la
  pregunta de fecha se suma a la del flete en el mismo mensaje.
- La respuesta también completa la fecha del borrador que llevó la pregunta.
- Cuenta como respuesta un texto que cita la pregunta. Un audio no se puede leer: la
  fecha sigue pendiente en el borrador, como siempre.
- Nada de esto llega a un cliente.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

from . import config

CLIENT_ID = "losetaschile"


def _now() -> datetime:
    return datetime.now(ZoneInfo(config.WHATSAPP_TIME_ZONE))


def _state(memory: Any) -> dict[str, Any]:
    return memory.clients.setdefault(CLIENT_ID, {}).setdefault("daily_date", {})


def needs_question(memory: Any, now: Optional[datetime] = None) -> bool:
    """¿Este presupuesto es el primero del día? Entonces lleva la pregunta de fecha."""
    state = memory.clients.get(CLIENT_ID, {}).get("daily_date") or {}
    return state.get("day") != (now or _now()).date().isoformat()


_FACTORY_DROP = ("Número:", "Fecha de entrega: pendiente", "Costo de envío: pendiente")
_REVIEW_BLOCK = ("*¿Fecha de retiro?*", "*¿Costo y fecha de despacho?*")


def factory_copy(internal_budget: str) -> str:
    """El presupuesto como lo ve la fábrica: sin el número del cliente ni las
    instrucciones para Diego (eso es del grupo de revisión)."""
    lines = []
    for line in internal_budget.splitlines():
        if line.strip() in _REVIEW_BLOCK:
            break
        if not line.startswith(_FACTORY_DROP):
            lines.append(line)
    text = "\n".join(lines).strip()
    return text.replace("*PRESUPUESTO POOLEDGE · REVISIÓN INTERNA*", "*PRESUPUESTO POOLEDGE*", 1)


def with_question(text: str) -> str:
    """El presupuesto con la pregunta de fecha al final, como lo haría Diego."""
    return f"{text.rstrip()}\n\n{config.LOSETASCHILE_DAILY_DATE_QUESTION}"


def with_transport_question(factory_text: str) -> str:
    """La pregunta del flete y la de fecha en un solo mensaje."""
    return f"{factory_text.rstrip()} {config.LOSETASCHILE_DAILY_DATE_QUESTION_TRANSPORT}"


def mark_asked(memory: Any, question_id: str, draft_id: str = "",
               now: Optional[datetime] = None, transport: bool = False) -> None:
    """Deja anotado que hoy ya se preguntó (y en qué mensaje), para no repetirlo."""
    now = now or _now()
    state = _state(memory)
    state.clear()
    state.update(day=now.date().isoformat(), asked_at=now.isoformat(), status="waiting",
                 question_id=question_id or "", draft_id=draft_id or "", transport=transport)
    memory.log("daily_date_question", client=CLIENT_ID)


def ask_with_budget(memory: Any, account: str, internal_budget: str, draft_id: str) -> Optional[str]:
    """Primer presupuesto del día (sin empresa de transporte): se publica también en
    «Losetas Diego» con la pregunta de fecha. Si el envío falla, el próximo presupuesto
    vuelve a intentarlo. Nunca levanta: el borrador ya está en revisión."""
    from . import whatsapp_web
    try:
        result = whatsapp_web.send_group_text(CLIENT_ID, account, config.LOSETASCHILE_FACTORY_GROUP_ID,
                                              with_question(factory_copy(internal_budget)))
    except (RuntimeError, ValueError) as exc:
        logging.warning("Pregunta de fecha con presupuesto no enviada: %s", exc)
        memory.log("daily_date_question_failed", client=CLIENT_ID, error=str(exc)[:200])
        return None
    mark_asked(memory, result.get("id") or "", draft_id)
    return result.get("id") or ""


def handle_reply(memory: Any, message: dict[str, Any]) -> bool:
    """Una respuesta en «Losetas Diego» que cita la pregunta de hoy. True si la tomó."""
    from .losetas_review import _stanza, _dates
    state = _state(memory)
    quoted = str(message.get("quoted_id") or "")
    asked = str(state.get("question_id") or "")
    answer = " ".join(str(message.get("text") or "").split())[:200]
    if (not asked or not quoted or not answer or state.get("day") != _now().date().isoformat()
            or (quoted != asked and (not _stanza(quoted) or _stanza(quoted) != _stanza(asked)))):
        return False
    problems: list[str] = []
    days = _dates(answer, _now().date(), problems)
    if state.get("transport") and not days:
        return False  # respondió solo el flete («Aprx 200 mil»): la fecha sigue pendiente
    state.update(status="answered", answer=answer, dates=[d.isoformat() for d in days],
                 answered_at=_now().isoformat())
    # Los borradores de hoy que esperaban la fecha (el que preguntó y los que llegaron antes
    # de la respuesta) quedan con ella, como los siguientes del día: basta el «ok» de Diego.
    if days:
        drafts = memory.clients.get(CLIENT_ID, {}).get("review_drafts") or {}
        for draft in drafts.values():
            if (draft.get("status") == "pending" and draft.get("issued") == state["day"]
                    and not (draft.get("partial") or {}).get("delivery")):
                draft["partial"] = dict(draft.get("partial") or {}, delivery=state["dates"])
    memory.log("daily_date_answered", client=CLIENT_ID, dates=len(days))
    memory.save()
    return True


def today_answer(memory: Any, today_iso: str) -> Optional[dict[str, Any]]:
    """La fecha que dio la fábrica hoy, o None."""
    state = memory.clients.get(CLIENT_ID, {}).get("daily_date") or {}
    if state.get("day") == today_iso and state.get("status") == "answered" and state.get("answer"):
        return {"answer": state["answer"], "dates": list(state.get("dates") or [])}
    return None


def apply_to_draft(text: str, draft: dict[str, Any], answer: Optional[dict[str, Any]]) -> str:
    """Pone la fecha del día en el borrador de revisión. Si la respuesta trae días que el
    código entiende, quedan como dato ya dado: Diego solo responde el despacho."""
    if not answer or text.find(config.LOSETASCHILE_DAILY_DATE_PENDING_LINE) < 0:
        return text
    line = config.LOSETASCHILE_DAILY_DATE_LINE.format(respuesta=answer["answer"])
    text = text.replace(config.LOSETASCHILE_DAILY_DATE_PENDING_LINE, line, 1)
    if answer["dates"]:
        draft["partial"] = dict(draft.get("partial") or {}, delivery=list(answer["dates"]))
        # La pregunta del borrador ya no pide la fecha.
        pickup_ask = "*¿Fecha de retiro?*\nResponde citando este mensaje, por ejemplo: «Fecha: 3/12».\n"
        if pickup_ask in text:
            return text.replace(pickup_ask, config.LOSETASCHILE_DAILY_DATE_HINT_PICKUP + "\n", 1)
        text = (text.replace("*¿Costo y fecha de despacho?*", "*¿Costo de despacho?*", 1)
                    .replace("«Despacho $20.000» y «Fecha: 3/12»", "«Despacho $20.000»", 1))
        text += "\n" + config.LOSETASCHILE_DAILY_DATE_HINT
    return text
