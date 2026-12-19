"""Planes del agente de WhatsApp: cupos mensuales y tope diario de gasto por cliente.

La política (precios, cupos, topes, ventana, umbral) vive en `config.PLANES_WHATSAPP`; aquí
solo se aplica. El contador vive en la memoria del cliente (`clients[c]["uso_whatsapp"]`), que
se guarda con `memory.save()` igual que el resto del estado: en archivo local o, con Supabase
activo, en la nube. Por eso sobrevive a reinicios y es el mismo para todos los procesos.

Definiciones (Diego, 2026-12-19): conversación = ventana de 24 h por contacto desde su primer
mensaje atendido; respuesta = un turno enviado por el agente (no cada burbuja); el mes es
calendario en hora de Chile. Al agotar el cupo o el tope diario el agente no llama al modelo y
el mensaje pasa a atención humana; no hay cobro automático de excedentes.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from . import consumo
from .alerts import notify_owner
from .config import (PLAN_WHATSAPP_CAMPOS_OVERRIDE, PLAN_WHATSAPP_CLIENTES, PLAN_WHATSAPP_DEFAULT,
                     PLANES_WHATSAPP, WHATSAPP_AVISO_CUPO_THROTTLE_MIN, WHATSAPP_CUPO_UMBRAL_AVISO,
                     WHATSAPP_TIME_ZONE, WHATSAPP_VENTANA_CONVERSACION_H)


class TopeDiarioAlcanzado(RuntimeError):
    """El cliente ya gastó hoy el tope diario de su plan."""


def _ahora(ahora: Optional[datetime]) -> datetime:
    return (ahora or datetime.now(timezone.utc)).astimezone(timezone.utc)


def _numero(valor: Any) -> Optional[float]:
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def plan_efectivo(memory: Any, cliente: str) -> Dict[str, Any]:
    """El plan del cliente con cupos y tope ya resueltos.

    Orden: plan fijado en config (PoolEdge) > `plan` del perfil del agente > default. Los
    overrides de cupo y tope solo valen en `a_medida`; un plan desconocido cae al default.
    """
    fijo = PLAN_WHATSAPP_CLIENTES.get(cliente) or {}
    perfil = memory.get_client_agent_profile(cliente) if memory is not None else {}
    nombre = fijo.get("plan") or perfil.get("plan")
    if nombre not in PLANES_WHATSAPP:
        nombre = PLAN_WHATSAPP_DEFAULT
    plan = {"plan": nombre, **PLANES_WHATSAPP[nombre]}
    if nombre == "a_medida":
        override = {**(perfil.get("plan_override") or {}), **fijo}
        for campo in PLAN_WHATSAPP_CAMPOS_OVERRIDE:
            if campo in override:
                valor = override[campo]
                plan[campo] = None if valor is None else _numero(valor)
    return plan


def tope_diario_usd(cliente: str, memory: Any = None) -> Optional[float]:
    return plan_efectivo(memory, cliente).get("tope_diario_usd")


def verificar_tope(cliente: str, memory: Any = None, *, ahora: Optional[datetime] = None) -> None:
    """Levanta `TopeDiarioAlcanzado` si el gasto de hoy (hora de Chile) llegó al tope del plan."""
    tope = tope_diario_usd(cliente, memory)
    if tope is not None and consumo.gasto_hoy(cliente, ahora=ahora) >= float(tope):
        raise TopeDiarioAlcanzado(f"Tope diario de USD {float(tope):.2f} alcanzado")


def _mes(ahora: datetime) -> str:
    return ahora.astimezone(ZoneInfo(WHATSAPP_TIME_ZONE)).strftime("%Y-%m")


def inicio_de_mes(ahora: datetime) -> datetime:
    """Primer instante del mes calendario de Chile, en UTC."""
    local = ahora.astimezone(ZoneInfo(WHATSAPP_TIME_ZONE))
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def _uso(memory: Any, cliente: str, ahora: datetime, *, crear: bool = True) -> Dict[str, Any]:
    """El contador del mes en curso. Al cambiar de mes (Chile) arranca de cero; las ventanas de
    24 h aún abiertas se conservan, porque ya se contaron en el mes anterior."""
    mes = _mes(ahora)
    estado = memory.clients.setdefault(cliente, {}) if crear else memory.clients.get(cliente, {})
    uso = estado.get("uso_whatsapp")
    if not isinstance(uso, dict):
        uso = {}
    if uso.get("mes") != mes:
        uso = {"mes": mes, "conversaciones": 0, "respuestas": 0, "avisos": [],
               "ventanas": uso.get("ventanas") or {}}
    corte = ahora - timedelta(hours=WHATSAPP_VENTANA_CONVERSACION_H)
    uso["ventanas"] = {c: t for c, t in uso["ventanas"].items() if _iso(t) > corte}
    if crear:
        estado["uso_whatsapp"] = uso
    return uso


def _iso(valor: Any) -> datetime:
    try:
        return datetime.fromisoformat(str(valor))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def _avisar_umbral(cliente: str, plan: Dict[str, Any], uso: Dict[str, Any]) -> None:
    """Al llegar al 80% de un cupo, avisa al dueño: una vez por mes, por cliente y por umbral."""
    for tipo, cupo in (("conversaciones", plan.get("cupo_conversaciones")),
                       ("respuestas", plan.get("cupo_respuestas"))):
        marca = f"{tipo}_{int(WHATSAPP_CUPO_UMBRAL_AVISO * 100)}"
        if not cupo or marca in uso["avisos"] or uso[tipo] < math.ceil(cupo * WHATSAPP_CUPO_UMBRAL_AVISO):
            continue
        res = notify_owner(
            f"⚠️ El agente de {cliente} lleva {uso[tipo]} de {int(cupo)} {tipo} del mes "
            f"(plan {plan['nombre']}, {int(WHATSAPP_CUPO_UMBRAL_AVISO * 100)}% del cupo). "
            "Al agotarse, los mensajes nuevos pasan a atención humana.",
            kind=f"cupo_{marca}_{cliente}_{uso['mes']}", throttle_minutes=0)
        if res.get("status") == "sent":
            uso["avisos"].append(marca)


def _bloqueo(cliente: str, plan: Dict[str, Any], motivo: str, kind: str) -> str:
    notify_owner(f"⚠️ El agente de {cliente}: {motivo}. Los mensajes nuevos quedan en atención "
                 "humana (sin cobro automático de excedentes).", kind=f"{kind}_{cliente}",
                 throttle_minutes=WHATSAPP_AVISO_CUPO_THROTTLE_MIN)
    return motivo


def admitir(memory: Any, cliente: str, contacto: str, *, controlar_tope: bool = True,
            ahora: Optional[datetime] = None) -> Optional[str]:
    """¿Puede el agente atender este mensaje? None = sí (y se anota la conversación si abre
    una ventana nueva); un texto = no: el motivo, para mandar el mensaje a atención humana sin
    llamar al modelo. El que llama guarda la memoria. `controlar_tope=False` para agentes que
    ya revisan su tope (PoolEdge, en `losetas_agent`)."""
    ahora = _ahora(ahora)
    plan = plan_efectivo(memory, cliente)
    uso = _uso(memory, cliente, ahora)
    if controlar_tope:
        try:
            verificar_tope(cliente, memory, ahora=ahora)
        except TopeDiarioAlcanzado:
            return _bloqueo(cliente, plan, "Tope diario de gasto del agente alcanzado",
                            "tope_diario_plan")
    cupo_r, cupo_c = plan.get("cupo_respuestas"), plan.get("cupo_conversaciones")
    if cupo_r is not None and uso["respuestas"] >= cupo_r:
        return _bloqueo(cliente, plan, f"Cupo mensual de respuestas agotado ({uso['respuestas']} "
                        f"de {int(cupo_r)})", "cupo_agotado")
    if contacto in uso["ventanas"]:
        return None
    if cupo_c is not None and uso["conversaciones"] >= cupo_c:
        return _bloqueo(cliente, plan, f"Cupo mensual de conversaciones agotado "
                        f"({uso['conversaciones']} de {int(cupo_c)})", "cupo_agotado")
    uso["ventanas"][contacto] = ahora.isoformat()
    uso["conversaciones"] += 1
    _avisar_umbral(cliente, plan, uso)
    return None


def registrar_respuesta(memory: Any, cliente: str, *, ahora: Optional[datetime] = None) -> None:
    """Anota un turno enviado por el agente. El que llama guarda la memoria."""
    ahora = _ahora(ahora)
    uso = _uso(memory, cliente, ahora)
    uso["respuestas"] += 1
    _avisar_umbral(cliente, plan_efectivo(memory, cliente), uso)


def estado(memory: Any, cliente: str, *, ahora: Optional[datetime] = None) -> Dict[str, Any]:
    """Plan y consumo del mes, para el dashboard. Solo lee: no modifica la memoria."""
    ahora = _ahora(ahora)
    plan = plan_efectivo(memory, cliente)
    uso = _uso(memory, cliente, ahora, crear=False)

    def pct(usado: int, cupo: Any) -> Optional[float]:
        return round(100.0 * usado / cupo, 1) if cupo else None

    return {
        "client": cliente, "mes": uso["mes"], "plan": plan,
        "conversaciones": {"usadas": uso["conversaciones"], "cupo": plan.get("cupo_conversaciones"),
                           "porcentaje": pct(uso["conversaciones"], plan.get("cupo_conversaciones"))},
        "respuestas": {"usadas": uso["respuestas"], "cupo": plan.get("cupo_respuestas"),
                       "porcentaje": pct(uso["respuestas"], plan.get("cupo_respuestas"))},
        "gasto_mes_usd": round(consumo.gasto_desde(cliente, inicio_de_mes(ahora)), 4),
        "gasto_hoy_usd": round(consumo.gasto_hoy(cliente, ahora=ahora), 4),
        "tope_diario_usd": plan.get("tope_diario_usd"),
        "avisos": list(uso["avisos"]),
    }
