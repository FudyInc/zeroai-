"""Consumo y costo del LLM de pago: un registro JSONL por llamada.

Sirve para saber cuánto cuesta el agente (por día y por mes) y para descontar el gasto
del saldo anotado a mano. Los precios viven en `config.LLM_PRECIOS_USD_POR_MTOK`.
Registrar nunca levanta: un fallo aquí no puede tumbar la respuesta al cliente.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from .config import (CAMPAIGNS_CONSUMO_SUFIJO, CONSUMO_LLM_ARCHIVO, LLM_PRECIOS_USD_POR_MTOK,
                     LLM_SIN_SALDO_MARCAS_400, LLM_SIN_SALDO_MARCAS_429, WHATSAPP_TIME_ZONE)

_RAIZ = Path(__file__).resolve().parents[1]
_lock = threading.Lock()
_CONTADORES = ("input_tokens", "cache_creation_input_tokens",
               "cache_read_input_tokens", "output_tokens")


# A nombre de quién se anota la llamada en curso. El agente general comparte un solo backend
# entre todos los clientes: sin esto todo el gasto caería en `whatsapp-general` y el tope
# diario y el consumo por plan no podrían medir a cada cliente.
_cliente_actual: contextvars.ContextVar = contextvars.ContextVar("consumo_cliente", default=None)


@contextlib.contextmanager
def a_nombre_de(cliente: Optional[str]):
    """Las llamadas al LLM dentro del bloque se anotan a nombre de `cliente` (si lo hay)."""
    token = _cliente_actual.set(cliente or None)
    try:
        yield
    finally:
        _cliente_actual.reset(token)


def cliente_actual() -> Optional[str]:
    return _cliente_actual.get()


def _ruta(ruta: Optional[Any] = None) -> Path:
    if ruta:
        return Path(ruta)
    # La suite apunta aquí a un temporal (tests/__init__.py): no escribe en producción.
    return Path(os.environ.get("ZERO_CONSUMO_LLM_PATH") or _RAIZ / CONSUMO_LLM_ARCHIVO)


def _contadores(usage: Any) -> Dict[str, int]:
    c = {k: int(getattr(usage, k, 0) or 0) for k in _CONTADORES}
    # La caché de 1 hora se cobra distinto: la API la desglosa en usage.cache_creation.
    detalle = getattr(usage, "cache_creation", None)
    una_hora = getattr(detalle, "ephemeral_1h_input_tokens", None) if detalle is not None else None
    if una_hora is None and isinstance(detalle, dict):
        una_hora = detalle.get("ephemeral_1h_input_tokens")
    c["cache_creation_1h_input_tokens"] = min(int(una_hora or 0), c["cache_creation_input_tokens"])
    return c


def costo_usd(model: str, usage: Any) -> Optional[float]:
    """Costo en USD de una llamada, o None si el modelo no tiene precio en config."""
    precios = LLM_PRECIOS_USD_POR_MTOK.get(model)
    if not precios:
        return None
    c = _contadores(usage)
    una_hora = c["cache_creation_1h_input_tokens"]
    total = (c["input_tokens"] * precios["input"]
             + (c["cache_creation_input_tokens"] - una_hora) * precios["cache_write"]
             + una_hora * precios.get("cache_write_1h", 2 * precios["input"])
             + c["cache_read_input_tokens"] * precios["cache_read"]
             + c["output_tokens"] * precios["output"]) / 1_000_000
    return round(total, 8)


def registrar(cliente: str, model: str, usage: Any, *, ruta: Optional[Any] = None,
              ahora: Optional[datetime] = None) -> None:
    """Agrega una línea al registro. Nunca levanta."""
    try:
        fila = {"ts": (ahora or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(),
                "cliente": cliente, "model": model, **_contadores(usage),
                "costo_usd": costo_usd(model, usage)}
        if fila["costo_usd"] is None:
            fila["aviso"] = "modelo sin precio en config.LLM_PRECIOS_USD_POR_MTOK"
        destino = _ruta(ruta)
        with _lock:
            destino.parent.mkdir(parents=True, exist_ok=True)
            with destino.open("a", encoding="utf-8") as f:
                f.write(json.dumps(fila, ensure_ascii=False) + "\n")
    except Exception as exc:  # noqa: BLE001 — registrar no puede tumbar la respuesta
        logging.warning("no se pudo registrar el consumo del LLM: %s", exc)


def _filas(cliente: Optional[str], ruta: Optional[Any]):
    try:
        lineas = _ruta(ruta).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    for linea in lineas:
        try:
            fila = json.loads(linea)
            fila["_ts"] = datetime.fromisoformat(fila["ts"])
        except (ValueError, KeyError, TypeError):
            continue  # una línea rota no invalida el resto
        if cliente is None or fila.get("cliente") == cliente:
            yield fila


def hay_registro(ruta: Optional[Any] = None) -> bool:
    return _ruta(ruta).exists()


def registro_desde(*, ruta: Optional[Any] = None) -> Optional[datetime]:
    """Hora de la primera llamada anotada (cualquier cliente); None si no hay registro."""
    return min((f["_ts"] for f in _filas(None, ruta)), default=None)


def gasto_desde(cliente: str, desde: datetime, *, ruta: Optional[Any] = None,
                campanas: bool = False) -> float:
    """USD gastados por `cliente` desde `desde` (las llamadas sin precio suman 0).
    `campanas` suma los análisis de Campañas de todos los clientes: salen del mismo saldo."""
    return sum(f.get("costo_usd") or 0.0 for f in _filas(None, ruta)
               if f["_ts"] >= desde and (f.get("cliente") == cliente or (
                   campanas and str(f.get("cliente")).endswith(CAMPAIGNS_CONSUMO_SUFIJO))))


def gasto_hoy(cliente: str, *, ruta: Optional[Any] = None,
              ahora: Optional[datetime] = None) -> float:
    """USD gastados hoy, según el día de Chile (el tope diario se corta a medianoche local)."""
    from zoneinfo import ZoneInfo
    local = (ahora or datetime.now(timezone.utc)).astimezone(ZoneInfo(WHATSAPP_TIME_ZONE))
    inicio = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return gasto_desde(cliente, inicio, ruta=ruta)


def resumen(cliente: Optional[str] = None, dias: int = 30, *, ruta: Optional[Any] = None,
            ahora: Optional[datetime] = None) -> Dict[str, Any]:
    """Costo, tokens y llamadas por día (últimos `dias`) y por mes (UTC)."""
    ahora = ahora or datetime.now(timezone.utc)
    corte = ahora - timedelta(days=dias)
    por_dia: Dict[str, Dict[str, Any]] = {}
    por_mes: Dict[str, Dict[str, Any]] = {}
    for f in _filas(cliente, ruta):
        dia = f["_ts"].astimezone(timezone.utc).strftime("%Y-%m-%d")
        for tabla, clave, activo in ((por_dia, dia, f["_ts"] >= corte), (por_mes, dia[:7], True)):
            if not activo:
                continue
            fila = tabla.setdefault(clave, {"llamadas": 0, "costo_usd": 0.0,
                                            **{k: 0 for k in _CONTADORES}})
            fila["llamadas"] += 1
            fila["costo_usd"] += f.get("costo_usd") or 0.0
            for k in _CONTADORES:
                fila[k] += int(f.get(k) or 0)
    return {"por_dia": dict(sorted(por_dia.items())), "por_mes": dict(sorted(por_mes.items()))}


def es_falta_de_saldo(exc: BaseException) -> bool:
    """True si la API rechazó por saldo agotado o tope de gasto (plata, no configuración)."""
    status = getattr(exc, "status_code", None)
    tipo = str(getattr(exc, "type", "") or "").lower()
    mensaje = str(getattr(exc, "message", "") or exc).lower()
    if status == 402 or tipo == "billing_error":
        return True
    if status == 400:
        return any(m in mensaje for m in LLM_SIN_SALDO_MARCAS_400)
    if status == 429:
        return any(m in mensaje for m in LLM_SIN_SALDO_MARCAS_429)
    return False
