"""Fecha del día para los presupuestos de PoolEdge (Diego, 2026-12-19).

«Todas las mañanas, tipo 11 de la mañana, hacer una pregunta automática al grupo de
para cuándo estamos dando fechas.» La respuesta vale para todos los presupuestos de
ese día: el borrador de revisión ya trae la fecha y Diego solo confirma el despacho.

- La pregunta sale una vez por día, desde la hora de config, al grupo «Losetas Diego».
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


def due(state: dict[str, Any], now: datetime) -> bool:
    """¿Toca preguntar? Una vez por día, entre la hora de config y el cierre."""
    return (now.weekday() in config.LOSETASCHILE_DAILY_DATE_WEEKDAYS
            and config.LOSETASCHILE_DAILY_DATE_HOUR <= now.hour < config.LOSETASCHILE_DAILY_DATE_LAST_HOUR
            and state.get("day") != now.date().isoformat())


def ask_if_due(memory: Any, now: Optional[datetime] = None) -> Optional[str]:
    """Publica la pregunta del día si corresponde. Devuelve el id del mensaje enviado."""
    from . import whatsapp_web
    now = now or _now()
    if CLIENT_ID not in memory.clients:
        return None
    state = _state(memory)
    if not due(state, now):
        return None
    account = str(memory.get_client_agent_profile(CLIENT_ID).get("whatsapp_number") or "")
    # Se marca antes de enviar: un envío incierto nunca se repite solo ese día.
    state.clear()
    state.update(day=now.date().isoformat(), asked_at=now.isoformat(), status="asking")
    memory.save()
    try:
        result = whatsapp_web.send_group_text(CLIENT_ID, account, config.LOSETASCHILE_FACTORY_GROUP_ID,
                                              config.LOSETASCHILE_DAILY_DATE_QUESTION)
    except (RuntimeError, ValueError) as exc:
        state["status"] = "error"
        logging.warning("Pregunta de fecha del día no enviada: %s", exc)
        memory.log("daily_date_question_failed", client=CLIENT_ID, error=str(exc)[:200])
        memory.save()
        return None
    state.update(status="waiting", question_id=result.get("id") or "")
    memory.log("daily_date_question", client=CLIENT_ID)
    memory.save()
    return state["question_id"]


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
    state.update(status="answered", answer=answer, dates=[d.isoformat() for d in days],
                 answered_at=_now().isoformat())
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
        text += "\n" + config.LOSETASCHILE_DAILY_DATE_HINT
    return text
