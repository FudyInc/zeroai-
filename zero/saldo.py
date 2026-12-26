"""Saldo prepagado de conversaciones, por negocio.

Hay una sola cuenta de Claude (la de ASXUM). A cada negocio se le asigna una cantidad de
conversaciones y aquí se lleva la cuenta: qué se cargó, qué se usó y qué queda. La política
(respuestas por conversación, reserva de PoolEdge, topes) vive en `config.SALDO_*`.

Vive en su propia sqlite y no en `state.json` porque esto es plata: cada descuento es una
transacción, y otro proceso que guarde el estado completo no puede devolver saldo gastado.

Reglas: se corta en cero, no se reinicia con el mes, y ante un error de lectura NO se atiende
(al revés que `planes`, donde un contador roto deja pasar el mensaje). Se cobra al autorizar la
llamada al modelo, no al enviar: Claude cuesta igual si la respuesta termina en una derivación.
"""
from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import consumo
from .config import (PLAN_WHATSAPP_CLIENTES, SALDO_ARCHIVO, SALDO_COBERTURA_CACHE_S,
                     SALDO_COSTO_MIN_CONVERSACIONES, SALDO_RECARGA_MAX, SALDO_RESERVA_POOLEDGE_USD,
                     SALDO_RESPUESTAS_POR_CONVERSACION,
                     WHATSAPP_VENTANA_CONVERSACION_H)

SIN_SALDO = "Saldo de conversaciones agotado"
SIN_RESPALDO = "El saldo general de ASXUM llegó a su reserva"

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS cuentas (cliente TEXT PRIMARY KEY, creada TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS recargas (
    id INTEGER PRIMARY KEY, cliente TEXT NOT NULL, cantidad INTEGER NOT NULL,
    por TEXT NOT NULL, nota TEXT NOT NULL, fecha TEXT NOT NULL, clave TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS conversaciones (
    id INTEGER PRIMARY KEY, cliente TEXT NOT NULL, contacto TEXT NOT NULL,
    abierta REAL NOT NULL, respuestas INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS conversaciones_contacto ON conversaciones (cliente, contacto, abierta);
CREATE TABLE IF NOT EXISTS medidas (nombre TEXT PRIMARY KEY, valor REAL NOT NULL, fecha TEXT NOT NULL);
"""


class SaldoError(ValueError):
    """Movimiento rechazado; el mensaje se puede mostrar."""


def ruta() -> Path:
    return Path(os.environ.get("ZERO_SALDO_PATH") or
                Path(__file__).resolve().parents[1] / SALDO_ARCHIVO)


@contextmanager
def _db():
    """Una transacción de escritura: dos mensajes a la vez no gastan el mismo último cupo."""
    con = sqlite3.connect(ruta(), timeout=10, isolation_level=None)
    try:
        con.executescript(_ESQUEMA)
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
    finally:
        con.close()


def _seg(ahora: Optional[datetime]) -> float:
    return (ahora or datetime.now(timezone.utc)).timestamp()


def _huella(cliente: str, contacto: str) -> str:
    # El teléfono de un tercero no hace falta para contar: basta distinguirlo de otro.
    return hashlib.sha256(f"{cliente}\0{contacto}".encode("utf-8")).hexdigest()[:24]


def _existe(con, cliente: str) -> bool:
    return con.execute("SELECT 1 FROM cuentas WHERE cliente=?", (cliente,)).fetchone() is not None


def _cargadas(con, cliente: str) -> int:
    return con.execute("SELECT COALESCE(SUM(cantidad),0) FROM recargas WHERE cliente=?",
                       (cliente,)).fetchone()[0]


def _usadas(con, cliente: str) -> int:
    return con.execute("SELECT COUNT(*) FROM conversaciones WHERE cliente=?", (cliente,)).fetchone()[0]


def _abierta(con, cliente: str, contacto: str, ahora: float):
    return con.execute(
        "SELECT id, respuestas FROM conversaciones WHERE cliente=? AND contacto=? "
        "AND abierta>? ORDER BY id DESC LIMIT 1",
        (cliente, _huella(cliente, contacto),
         ahora - WHATSAPP_VENTANA_CONVERSACION_H * 3600)).fetchone()


def es_prepago(cliente: str) -> bool:
    """¿Este negocio funciona con saldo? Los fijados en config nunca tocan este registro."""
    if cliente in PLAN_WHATSAPP_CLIENTES or not ruta().exists():
        return False
    with _db() as con:
        return _existe(con, cliente)


def cuentas() -> List[str]:
    if not ruta().exists():
        return []
    with _db() as con:
        return [f[0] for f in con.execute("SELECT cliente FROM cuentas ORDER BY cliente")]


def activar(cliente: str) -> None:
    """Pasa el negocio a prepago. Parte en cero."""
    if not cliente or cliente in PLAN_WHATSAPP_CLIENTES:
        raise SaldoError("Este negocio tiene un plan fijo; no funciona con saldo.")
    with _db() as con:
        con.execute("INSERT OR IGNORE INTO cuentas VALUES (?,?)",
                    (cliente, datetime.now(timezone.utc).isoformat()))


def desactivar(cliente: str) -> None:
    """Deshace un `activar` que no se llegó a usar; con movimientos no se toca."""
    with _db() as con:
        con.execute("DELETE FROM cuentas WHERE cliente=? AND NOT EXISTS "
                    "(SELECT 1 FROM recargas WHERE cliente=?)", (cliente, cliente))


def cargar(cliente: str, cantidad: int, por: str, *, nota: str = "",
           clave: Optional[str] = None) -> Dict[str, Any]:
    """Suma (o corrige, con negativo) conversaciones. Repetir la misma `clave` no suma dos veces."""
    if isinstance(cantidad, bool) or not isinstance(cantidad, int) or not cantidad \
            or abs(cantidad) > SALDO_RECARGA_MAX:
        raise SaldoError(f"La cantidad debe ser un número entero de hasta {SALDO_RECARGA_MAX}.")
    with _db() as con:
        if not _existe(con, cliente):
            raise SaldoError("Este negocio todavía no funciona con saldo.")
        previa = con.execute("SELECT cliente, cantidad FROM recargas WHERE clave=?",
                             (clave,)).fetchone() if clave else None
        if previa and previa != (cliente, cantidad):
            raise SaldoError("Esa recarga ya se usó para otro movimiento.")
        if not previa:
            if cantidad < 0 and _cargadas(con, cliente) - _usadas(con, cliente) + cantidad < 0:
                raise SaldoError("No se puede descontar más de lo que queda.")
            con.execute("INSERT INTO recargas (cliente,cantidad,por,nota,fecha,clave) VALUES (?,?,?,?,?,?)",
                        (cliente, cantidad, por[:80], nota.strip()[:200],
                         datetime.now(timezone.utc).isoformat(), clave))
    return estado(cliente)


def estado(cliente: str) -> Dict[str, Any]:
    vacio = {"prepago": False, "disponibles": 0, "cargadas": 0, "usadas": 0,
             "respuestas_por_conversacion": SALDO_RESPUESTAS_POR_CONVERSACION, "movimientos": []}
    if cliente in PLAN_WHATSAPP_CLIENTES or not ruta().exists():
        return vacio
    with _db() as con:
        if not _existe(con, cliente):
            return vacio
        cargadas, usadas = _cargadas(con, cliente), _usadas(con, cliente)
        filas = con.execute("SELECT cantidad, por, nota, fecha FROM recargas WHERE cliente=? "
                            "ORDER BY id DESC LIMIT 20", (cliente,)).fetchall()
    return {"prepago": True, "disponibles": max(0, cargadas - usadas), "cargadas": cargadas,
            "usadas": usadas, "respuestas_por_conversacion": SALDO_RESPUESTAS_POR_CONVERSACION,
            "movimientos": [dict(zip(("cantidad", "por", "nota", "fecha"), f)) for f in filas]}


def admitir(cliente: str, contacto: str, *, ahora: Optional[datetime] = None) -> Optional[str]:
    """None = se puede llamar al modelo (y ya quedó descontado); un texto = no, y ese es el motivo."""
    t = _seg(ahora)
    with _db() as con:
        fila = _abierta(con, cliente, contacto, t)
        if fila and fila[1] < SALDO_RESPUESTAS_POR_CONVERSACION:
            con.execute("UPDATE conversaciones SET respuestas=respuestas+1 WHERE id=?", (fila[0],))
            return None
        if _cargadas(con, cliente) - _usadas(con, cliente) <= 0:
            return SIN_SALDO
        con.execute("INSERT INTO conversaciones (cliente,contacto,abierta,respuestas) VALUES (?,?,?,1)",
                    (cliente, _huella(cliente, contacto), t))
    return None


def devolver(cliente: str, contacto: str, desde: datetime) -> bool:
    """El motor falló: deshace el descuento, salvo que desde entonces Claude haya cobrado algo."""
    if consumo.gasto_desde(cliente, desde) > 0:
        return False
    with _db() as con:
        fila = _abierta(con, cliente, contacto, _seg(None))
        if not fila:
            return False
        con.execute("UPDATE conversaciones SET respuestas=respuestas-1 WHERE id=?", (fila[0],))
        con.execute("DELETE FROM conversaciones WHERE id=? AND respuestas<=0", (fila[0],))
    return True


# --- ¿alcanza el saldo real de Claude? -----------------------------------------

def _costo_conversacion(memory: Any, ahora: datetime) -> Optional[float]:
    """USD por conversación: lo que midió PoolEdge este mes o, si aún hay pocas, la última medida."""
    from . import planes
    from .pooledge_credit import CLIENT
    mes = planes.estado(memory, CLIENT, ahora=ahora)
    n = mes["conversaciones"]["usadas"]
    with _db() as con:
        if n >= SALDO_COSTO_MIN_CONVERSACIONES and mes["gasto_mes_usd"] > 0:
            costo = mes["gasto_mes_usd"] / n
            con.execute("INSERT OR REPLACE INTO medidas VALUES ('costo_conversacion',?,?)",
                        (costo, ahora.isoformat()))
            return costo
        fila = con.execute("SELECT valor FROM medidas WHERE nombre='costo_conversacion'").fetchone()
    return fila[0] if fila else None


def _saldo_real(memory: Any, ahora: datetime) -> Optional[float]:
    """Saldo de Claude, descontando lo que gastaron los prepagos desde la última lectura."""
    from .pooledge_credit import CLIENT, FIELD, credit_status
    lectura = credit_status((memory.clients.get(CLIENT) or {}).get(FIELD), now=ahora)
    if lectura.get("available") is None:
        return None
    desde = datetime.fromisoformat(lectura["at"])
    return max(0.0, lectura["available"] - sum(consumo.gasto_desde(c, desde) for c in cuentas()))


def cobertura(memory: Any, *, extra: int = 0, ahora: Optional[datetime] = None) -> Dict[str, Any]:
    """¿El saldo real cubre todo lo asignado (más `extra`) sin tocar la reserva de PoolEdge?
    `alcanza` es None cuando falta un dato: no saber no es lo mismo que alcanzar."""
    ahora = ahora or datetime.now(timezone.utc)
    asignadas = sum(estado(c)["disponibles"] for c in cuentas()) + max(0, extra)
    real, costo = _saldo_real(memory, ahora), _costo_conversacion(memory, ahora)
    necesario = None if costo is None else asignadas * costo
    alcanza = None if real is None or necesario is None else \
        real - SALDO_RESERVA_POOLEDGE_USD >= necesario
    return {"alcanza": alcanza, "saldo_usd": None if real is None else round(real, 2),
            "reserva_usd": SALDO_RESERVA_POOLEDGE_USD, "conversaciones_asignadas": asignadas,
            "necesario_usd": None if necesario is None else round(necesario, 2)}


_reserva_lock = threading.Lock()
_reserva_cache: Dict[str, Any] = {"hasta": 0.0, "tocada": False}


def reserva_tocada(memory: Any) -> bool:
    """True si el saldo real ya está en la reserva de PoolEdge: los prepagos se detienen.
    Sin lectura del saldo no se detiene nada (el cupo asignado ya limita el gasto)."""
    with _reserva_lock:
        if time.monotonic() < _reserva_cache["hasta"]:
            return _reserva_cache["tocada"]
        try:
            real = _saldo_real(memory, datetime.now(timezone.utc))
            tocada = real is not None and real <= SALDO_RESERVA_POOLEDGE_USD
        except Exception:  # noqa: BLE001 — una lectura rota no decide por sí sola
            logging.exception("No se pudo leer el saldo real de Claude")
            tocada = False
        _reserva_cache.update(hasta=time.monotonic() + SALDO_COBERTURA_CACHE_S, tocada=tocada)
        return tocada


def olvidar_cache() -> None:
    with _reserva_lock:
        _reserva_cache["hasta"] = 0.0
