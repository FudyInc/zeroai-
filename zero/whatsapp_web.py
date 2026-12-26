"""Local WhatsApp Web bridge transport. The bridge never exposes a public port."""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import logging
import math
import os
import re
import signal
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from . import config
from .config import (LOSETASCHILE_AGENT, LOSETASCHILE_WHATSAPP_CATALOG_URL, PRESUPUESTO_BORRADOR_PREFIJO,
                     PRESUPUESTO_GRUPO_PREFIJOS,
                     REVIEW_GROUP_NOTICE_PREFIX, REVIEW_GROUP_NOTICE_PREFIX_ANTERIOR,
                     WHATSAPP_HUMAN_DELIVERY)
from .whatsapp_format import agent_bubbles, split_whatsapp_parts, typing_ms


_bridge_stop = threading.Event()
_bridge_thread: Optional[threading.Thread] = None
_bridge_process: Optional[subprocess.Popen] = None
_extra_bridge_threads: list[threading.Thread] = []
_inbox_stop = threading.Event()
_inbox_wake = threading.Event()
_inbox_thread: Optional[threading.Thread] = None
_event_context = ContextVar('whatsapp_event_context', default=None)


@contextmanager
def event_phase(name):
    """Duraciones agregadas del evento actual; no guarda contenido ni contactos."""
    context = _event_context.get()
    started = time.monotonic()
    try:
        yield
    finally:
        if context is not None:
            timings = context['timings']
            key = name + '_ms'
            timings[key] = timings.get(key, 0) + round((time.monotonic()-started)*1000, 3)


def _max_age(message) -> int:
    """Antigüedad aceptada: más larga para clientes de las cuentas con respuesta atrasada."""
    if (not message.get('kind') and
            str(message.get('to_phone_id') or '') in config.WHATSAPP_LATE_REPLY_ACCOUNTS):
        return max(config.WHATSAPP_INBOUND_MAX_AGE_SECONDS, config.WHATSAPP_LATE_REPLY_MAX_AGE_SECONDS)
    return config.WHATSAPP_INBOUND_MAX_AGE_SECONDS


def _event_expired(message, queued_at):
    if message.get('kind') == 'owner_message':
        return False
    try:
        if isinstance(message.get('timestamp'), bool):
            return True
        origin = float(message.get('timestamp'))
        if not math.isfinite(origin) or origin <= 0:
            return True
        now = time.time()
        return (origin > now + config.WHATSAPP_INBOUND_CLOCK_SKEW_SECONDS or
                now - min(origin, queued_at) > _max_age(message))
    except (ValueError, TypeError, OverflowError):
        return True


def start_bridge() -> None:
    """Keep the local bridge alive with the existing backend service."""
    global _bridge_thread
    global_web = os.environ.get("WHATSAPP_PROVIDER", "meta").lower() == "web"
    ports = _client_ports()
    if not global_web and not ports:
        return
    if (_bridge_thread and _bridge_thread.is_alive()) or any(
            thread.is_alive() for thread in _extra_bridge_threads):
        return
    _bridge_stop.clear()
    if global_web:
        _bridge_thread = threading.Thread(target=_bridge_loop, name="whatsapp-web-bridge", daemon=True)
        _bridge_thread.start()
    for client_id, port in ports.items():
        thread = threading.Thread(target=_extra_bridge_loop, args=(client_id, port),
                                  name=f"whatsapp-web-{client_id}", daemon=True)
        _extra_bridge_threads.append(thread)
        thread.start()


def _client_ports() -> Dict[str, int]:
    """Explicit local bridge ports, one session per client. Never infer a port."""
    raw = os.environ.get("WHATSAPP_WEB_CLIENT_PORTS", "{}")
    try:
        values = json.loads(raw)
        if not isinstance(values, dict):
            raise ValueError("expected object")
        ports = {str(client): int(port) for client, port in values.items()}
        if any(not client.isalnum() or not 1024 <= port <= 65535 for client, port in ports.items()):
            raise ValueError("invalid client or port")
        if len(set(ports.values())) != len(ports) or 8810 in ports.values():
            raise ValueError("bridge ports must be unique")
        return ports
    except (TypeError, ValueError) as exc:
        raise RuntimeError("WHATSAPP_WEB_CLIENT_PORTS inválido") from exc


def has_client_bridge(client_id: str) -> bool:
    return client_id == config.DEFAULT_INBOUND_CLIENT_ID or client_id in _client_ports()


_client_bridge_lock = threading.Lock()


def _puerto_libre(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def ensure_client_bridge(client_id: str) -> int:
    """Deja andando el puente propio de este negocio sin reiniciar el servidor.

    El puerto se guarda en WHATSAPP_WEB_CLIENT_PORTS (.env): el próximo arranque lo levanta
    `start_bridge` igual que a los demás. RuntimeError con un texto que se puede mostrar."""
    from ._env import set_env
    if not client_id.isascii() or not client_id.isalnum():
        raise RuntimeError("El identificador del negocio no sirve para una sesión de WhatsApp")
    if client_id == config.DEFAULT_INBOUND_CLIENT_ID:
        raise RuntimeError("Este negocio usa el puente principal")
    if len(os.environ.get("WHATSAPP_WEB_BRIDGE_TOKEN", "")) < 32:
        raise RuntimeError("Falta configurar WHATSAPP_WEB_BRIDGE_TOKEN")
    with _client_bridge_lock:
        ports = _client_ports()
        port = ports.get(client_id)
        if port is None:
            if len(ports) >= config.WHATSAPP_WEB_PUENTES_MAX:
                raise RuntimeError("Ya no quedan conexiones de WhatsApp disponibles en este servidor")
            desde, hasta = config.WHATSAPP_WEB_PUERTOS_CLIENTES
            port = next((p for p in range(desde, hasta + 1)
                         if p not in ports.values() and _puerto_libre(p)), None)
            if port is None:
                raise RuntimeError("No hay un puerto libre para la sesión de WhatsApp")
            set_env("WHATSAPP_WEB_CLIENT_PORTS",
                    json.dumps({**ports, client_id: port}, separators=(",", ":")))
        name = f"whatsapp-web-{client_id}"
        if not any(t.name == name and t.is_alive() for t in _extra_bridge_threads):
            _bridge_stop.clear()
            thread = threading.Thread(target=_extra_bridge_loop, args=(client_id, port),
                                      name=name, daemon=True)
            _extra_bridge_threads.append(thread)
            thread.start()
    return port


def _terminate_bridge_group(process: subprocess.Popen) -> None:
    """Stop Node and any Chromium children before reusing the browser profile."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    if process.poll() is None:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
    time.sleep(0.5)
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    if process.poll() is None:
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            logging.error("WhatsApp bridge process %s did not exit after SIGKILL", process.pid)


def _extra_bridge_loop(client_id: str, port: int) -> None:
    root = Path(__file__).resolve().parents[1] / "whatsapp-web-bridge"
    session_dir = root / f".session-{client_id}"
    env = dict(os.environ, WHATSAPP_WEB_BRIDGE_PORT=str(port),
               WHATSAPP_WEB_SESSION_DIR=str(session_dir),
               WHATSAPP_WEB_CLIENT_ID=client_id)
    while not _bridge_stop.is_set():
        process = None
        try:
            process = subprocess.Popen(["node", str(root / "index.js")], cwd=root, env=env,
                                       start_new_session=True)
            while not _bridge_stop.is_set():
                try:
                    process.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    pass
        except OSError:
            logging.exception("Could not start WhatsApp bridge for %s", client_id)
        finally:
            if process is not None:
                _terminate_bridge_group(process)
        _bridge_stop.wait(5)


def _main_bridge_env() -> Dict[str, str]:
    """El puente principal también reenvía «Losetas Diego»: ahí responde la fábrica el
    flete de los pedidos por empresa de transporte (zero/losetas_transport.py)."""
    env = dict(os.environ)
    ids = [i.strip() for i in env.get("WHATSAPP_WEB_REVIEW_GROUP_IDS", "").split(",") if i.strip()]
    if config.LOSETASCHILE_FACTORY_GROUP_ID not in ids:
        ids.append(config.LOSETASCHILE_FACTORY_GROUP_ID)
    env["WHATSAPP_WEB_REVIEW_GROUP_IDS"] = ",".join(ids)
    # Tras un apagado del PC, el puente rescata lo mismo que el backend acepta responder tarde.
    env["WHATSAPP_WEB_RECOVERY_SECONDS"] = str(config.WHATSAPP_LATE_REPLY_MAX_AGE_SECONDS)
    return env


def _bridge_loop() -> None:
    global _bridge_process
    root = Path(__file__).resolve().parents[1] / "whatsapp-web-bridge"
    while not _bridge_stop.is_set():
        try:
            _bridge_process = subprocess.Popen(["node", str(root / "index.js")], cwd=root,
                                               env=_main_bridge_env(), start_new_session=True)
            while not _bridge_stop.is_set():
                try:
                    _bridge_process.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    pass
        except OSError:
            logging.exception("Could not start WhatsApp Web bridge")
        finally:
            if _bridge_process is not None:
                _terminate_bridge_group(_bridge_process)
            _bridge_process = None
        _bridge_stop.wait(5)


def stop_bridge() -> None:
    _bridge_stop.set()
    if _bridge_thread:
        _bridge_thread.join(timeout=12)
    for thread in _extra_bridge_threads:
        thread.join(timeout=12)
    _extra_bridge_threads.clear()


def verify_signature(raw: bytes, header: Optional[str]) -> bool:
    secret = os.environ.get("WHATSAPP_WEB_BRIDGE_TOKEN", "")
    if len(secret) < 32 or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header, f"sha256={expected}")


# Publications of the agent itself in a review group; never read them as the owner's answer.
_AGENT_POSTS = ("*PRESUPUESTO", "*POOLEDGE*", "Para confirmar su pedido", "Falta:",
                "No cuadra:", "Falta en la ficha", REVIEW_GROUP_NOTICE_PREFIX,
                REVIEW_GROUP_NOTICE_PREFIX_ANTERIOR,
                PRESUPUESTO_BORRADOR_PREFIJO, *PRESUPUESTO_GRUPO_PREFIJOS)


def review_group_client(chat_id: str, clients) -> Optional[str]:
    """The client whose <CLIENT>_REVIEW_GROUP_ID env var names this group."""
    for client in clients:
        configured = (os.environ.get(f"{client.upper()}_REVIEW_GROUP_ID") or "").strip()
        if configured and configured == chat_id:
            return client
    return None


def parse_review_group_message(payload: Dict[str, Any], clients) -> Optional[Dict[str, str]]:
    """A message in a client's internal review group; None if it must be ignored."""
    event_id = str(payload.get("id") or "")
    chat_id = str(payload.get("chat_id") or "")
    destination = str(payload.get("to_phone_id") or "")
    text = str(payload.get("text") or "")[:4096]
    if (not event_id or not re.fullmatch(r"[0-9-]{8,40}@g\.us", chat_id)
            or payload.get("sent_by_bridge") or text.lstrip().startswith(_AGENT_POSTS)):
        return None
    client = review_group_client(chat_id, clients)
    factory = False
    if not client and chat_id == config.LOSETASCHILE_FACTORY_GROUP_ID and "losetaschile" in clients:
        client, factory = "losetaschile", True
    if not client:
        return None
    if not destination.isdigit() or not 8 <= len(destination) <= 15:
        logging.warning("Mensaje de grupo de revisión de %s ignorado: to_phone_id inválido (%s)",
                        client, event_id)
        return None
    parsed = {"kind": "review_group", "client": client, "id": event_id, "chat_id": chat_id,
            "text": text, "to_phone_id": destination,
            "quoted_id": str(payload.get("quoted_id") or "")[:200],
            "quoted_text": str(payload.get("quoted_text") or "")[:4096]}
    if factory:
        parsed["factory"] = True
    origin = payload.get('timestamp')
    if isinstance(origin, (int, float)) and not isinstance(origin, bool) and math.isfinite(origin) and origin > 0:
        parsed['timestamp'] = origin
    return parsed


def chats_to_pause_on_activation(chats, since_ts: float) -> list:
    """Private chats with any activity at or after `since_ts` (epoch seconds)."""
    out = []
    for chat in chats or []:
        chat_id = str((chat or {}).get("id") or "")
        stamp = (chat or {}).get("timestamp")
        if (re.fullmatch(r"\d{8,20}@(c\.us|lid)", chat_id)
                and isinstance(stamp, (int, float)) and stamp >= since_ts):
            out.append(chat_id)
    return out


def parse_owner_message(payload: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Lo que el dueño escribió desde el teléfono a un cliente; None si no es válido."""
    event_id = str(payload.get("id") or "")
    chat_id = str(payload.get("chat_id") or "")
    phone = str(payload.get("to") or "")
    destination = str(payload.get("to_phone_id") or "")
    if (not event_id or "[object" in event_id
            or not re.fullmatch(r"\d{8,20}@(c\.us|lid)", chat_id)
            or not phone.isdigit() or not 8 <= len(phone) <= 15
            or not destination.isdigit() or not 8 <= len(destination) <= 15):
        return None
    return {"kind": "owner_message", "id": event_id, "chat_id": chat_id, "phone": phone,
            "to_phone_id": destination, "type": str(payload.get("type") or "")[:40],
            "text": str(payload.get("text") or "")[:4096]}


def parse_message(payload: Dict[str, Any], clients=()) -> Optional[Dict[str, str]]:
    if not isinstance(payload, dict):
        return None
    if payload.get("kind") == "review_group":
        return parse_review_group_message(payload, clients)
    if payload.get("kind") == "owner_message":
        return parse_owner_message(payload)
    event_id = str(payload.get("id") or "")
    phone = str(payload.get("from") or "")
    destination = str(payload.get("to_phone_id") or "")
    chat_id = str(payload.get("chat_id") or "")
    if "[object" in event_id or event_id.endswith(":undefined") or event_id.endswith(":null"):
        # Id roto del puente: aceptarlo haría que todos los mensajes se vean duplicados.
        return None
    if (not event_id or not phone.isdigit() or not 8 <= len(phone) <= 15
            or not destination.isdigit() or not 8 <= len(destination) <= 15):
        return None
    if chat_id and not re.fullmatch(r"\d{8,20}@(c\.us|lid)", chat_id):
        return None
    parsed = {
        "id": event_id,
        "from": phone,
        "text": str(payload.get("text") or "")[:4096],
        "to_phone_id": destination,
        "chat_id": chat_id,
    }
    origin = payload.get('timestamp')
    if isinstance(origin, (int, float)) and not isinstance(origin, bool) and math.isfinite(origin) and origin > 0:
        parsed['timestamp'] = origin
    # Click-to-WhatsApp referral: ad_id from bridge
    if payload.get("ad_id"):
        parsed["ad_id"] = str(payload["ad_id"])
    profile_name = " ".join(str(payload.get("profile_name") or "").split())[:80]
    if any(ch.isalpha() for ch in profile_name):
        parsed["profile_name"] = profile_name
    return parsed


def _event_db() -> Path:
    return Path(os.environ.get("WHATSAPP_WEB_EVENT_DB", "whatsapp-web-events.sqlite3"))


def _connect_events() -> sqlite3.Connection:
    """Upgrade the old ID-only table without replaying previously claimed IDs."""
    target = _event_db()
    target.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS received (id TEXT PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP)")
    columns = {row[1] for row in db.execute("PRAGMA table_info(received)")}
    for name, definition in (
        ("payload", "TEXT"),
        ("status", "TEXT NOT NULL DEFAULT 'completed'"),
        ("updated", "TEXT"),
        ("error", "TEXT"),
        ("started_at", "TEXT"),
        ("finished_at", "TEXT"),
        ("timings", "TEXT"),
        ("attempts", "INTEGER NOT NULL DEFAULT 0"),
        ("not_before", "REAL"),
    ):
        if name not in columns:
            db.execute(f"ALTER TABLE received ADD COLUMN {name} {definition}")
            if name == "updated":
                db.execute("UPDATE received SET updated=created WHERE updated IS NULL")
    db.commit()
    return db


def claim_event(event_id: str, message: Optional[Dict[str, str]] = None) -> bool:
    """Durably queue a new message before acknowledging it to the bridge."""
    with closing(_connect_events()) as db, db:
        cursor = db.execute(
            "INSERT OR IGNORE INTO received(id, payload, status) VALUES (?, ?, ?)",
            (event_id, json.dumps(message) if message is not None else None,
             "pending" if message is not None else "completed"),
        )
    if cursor.rowcount and message is not None:
        _inbox_wake.set()
    return cursor.rowcount == 1


def inbox_stats() -> Dict[str, Any]:
    with closing(_connect_events()) as db, db:
        rows = db.execute("SELECT status, count(*) FROM received GROUP BY status").fetchall()
        oldest = db.execute("SELECT min(created) FROM received WHERE status IN ('pending', 'processing')").fetchone()[0]
    return {"counts": dict(rows), "oldest_unfinished": oldest}


def _superseded_late(db, message, event_id) -> bool:
    """Un mensaje de cliente atrasado que tiene otro posterior del mismo chat pendiente."""
    if message.get('kind') or not message.get('chat_id') or _max_age(message) <= config.WHATSAPP_INBOUND_MAX_AGE_SECONDS:
        return False
    try:
        if time.time() - float(message.get('timestamp')) <= config.WHATSAPP_INBOUND_MAX_AGE_SECONDS:
            return False
    except (TypeError, ValueError):
        return False
    for (payload,) in db.execute("SELECT payload FROM received WHERE status='pending' AND id<>?", (event_id,)):
        try:
            other = json.loads(payload)
        except (TypeError, ValueError):
            continue
        if (isinstance(other, dict) and not other.get('kind') and other.get('chat_id') == message['chat_id']
                and float(other.get('timestamp') or 0) > float(message.get('timestamp') or 0)):
            return True
    return False


def _debounced_account(message) -> bool:
    return (not message.get('kind') and
            str(message.get('to_phone_id') or '') in config.WHATSAPP_DEBOUNCE_ACCOUNTS)


def _superseded_in_burst(db, message, event_id) -> bool:
    """Ráfaga: hay otro mensaje posterior del mismo chat en cola; se responde ese (lee el chat)."""
    if not _debounced_account(message) or not message.get('chat_id'):
        return False
    for (payload,) in db.execute("SELECT payload FROM received WHERE status='pending' AND id<>?", (event_id,)):
        try:
            other = json.loads(payload)
            if (isinstance(other, dict) and not other.get('kind')
                    and other.get('chat_id') == message['chat_id']
                    and float(other.get('timestamp') or 0) > float(message.get('timestamp') or 0)):
                return True
        except (TypeError, ValueError):
            continue
    return False


def _next_pending() -> Optional[Dict[str, str]]:
    with closing(_connect_events()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("SELECT id, payload, created, not_before FROM received WHERE status='pending' "
                          "ORDER BY instr(payload, '\"sin_prioridad\": true') > 0, created, rowid").fetchall()
        now = time.time()
        for row in rows:
            if row[3] is not None and float(row[3]) > now:
                continue  # reintento programado: todavía no
            try:
                message = json.loads(row[1])
                if not isinstance(message, dict) or message.get('id') != row[0]:
                    raise ValueError('Evento sin identidad válida')
                created = datetime.fromisoformat(row[2])
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                queued_at = created.timestamp()
            except (ValueError, TypeError, OverflowError):
                db.execute("UPDATE received SET status='needs_review', error=?, updated=CURRENT_TIMESTAMP, finished_at=CURRENT_TIMESTAMP WHERE id=?",
                           ('Evento incompleto o dañado; revisar antes de responder', row[0]))
                continue
            if _superseded_late(db, message, row[0]) or _superseded_in_burst(db, message, row[0]):
                # Mensaje atrasado con otro posterior del mismo chat en cola: se responden
                # juntos en el último (el agente lee el chat completo).
                db.execute("UPDATE received SET status='completed', error=?, updated=CURRENT_TIMESTAMP, finished_at=CURRENT_TIMESTAMP WHERE id=?",
                           ('Atendido junto con un mensaje posterior del mismo chat', row[0]))
                continue
            if _event_expired(message, queued_at):
                db.execute("UPDATE received SET status='needs_review', error=?, updated=CURRENT_TIMESTAMP, finished_at=CURRENT_TIMESTAMP WHERE id=?",
                           ('Mensaje antiguo o sin hora de origen verificable; revisar antes de responder', row[0]))
                continue
            if _debounced_account(message) and row[3] is None:
                try:
                    escrito = min(float(message.get('timestamp')), queued_at)
                except (TypeError, ValueError):
                    escrito = queued_at
                if now - escrito < config.WHATSAPP_INBOUND_DEBOUNCE_SECONDS:
                    continue  # el cliente puede estar escribiendo más: se espera la ráfaga completa
            db.execute("UPDATE received SET status='processing', updated=CURRENT_TIMESTAMP, started_at=CURRENT_TIMESTAMP WHERE id=? AND status='pending'", (row[0],))
            message['_queued_at'] = queued_at
            return message
        return None


def _is_transient(error: str) -> bool:
    texto = str(error or "").casefold()
    return any(marca in texto for marca in config.WHATSAPP_INBOUND_RETRY["marcas"])


def _finish_or_retry(event_id: str, error: str) -> None:
    """Falla pasajera: vuelve a la cola más tarde (con tope de intentos); si no, a revisión."""
    cfg = config.WHATSAPP_INBOUND_RETRY
    if _is_transient(error):
        with closing(_connect_events()) as db, db:
            cursor = db.execute(
                "UPDATE received SET status='pending', attempts=attempts+1, not_before=?, error=?, "
                "updated=CURRENT_TIMESTAMP WHERE id=? AND attempts<?",
                (time.time() + float(cfg["espera_s"]), ("Reintento: " + str(error))[:500],
                 event_id, int(cfg["intentos"])))
        if cursor.rowcount:
            return
    _finish_event(event_id, "needs_review", error)


def _finish_event(event_id: str, status: str, error: str = "") -> None:
    context = _event_context.get()
    with closing(_connect_events()) as db, db:
        db.execute("UPDATE received SET status=?, error=?, updated=CURRENT_TIMESTAMP, finished_at=CURRENT_TIMESTAMP, timings=? WHERE id=?",
                   (status, error[:500], json.dumps(context['timings']) if context else None, event_id))


def _inbox_loop(processor, idle=None) -> None:
    while not _inbox_stop.is_set():
        try:
            message = _next_pending()
            if message is None:
                if idle is not None:
                    try:
                        idle()
                    except Exception:
                        logging.exception("Tarea periódica de la bandeja falló")
                _inbox_wake.wait(2)
                _inbox_wake.clear()
                continue
            context = {'message': message, 'timings': {'queue_ms': round(max(0, time.time()-message['_queued_at'])*1000, 3)}}
            if not message.get('kind') and isinstance(message.get('timestamp'), (int, float)):
                context['timings']['source_to_queue_ms'] = round(max(0, message['_queued_at']-message['timestamp'])*1000, 3)
            token = _event_context.set(context)
            processing_start = time.monotonic()
            try:
                results = processor([message])
                outcome = results[0] if results else {}
                delivery = outcome.get("delivery") or {}
                context['timings']['processing_ms'] = round((time.monotonic()-processing_start)*1000, 3)
                if outcome.get('owner_message') and (outcome.get('paused') or outcome.get('ignored')):
                    _finish_event(message['id'], 'completed')
                elif (outcome.get("matched") and delivery.get("status") == "sent"
                        and delivery.get("via") == "whatsapp_web"):
                    _finish_event(message["id"], "completed")
                elif outcome.get("matched") and outcome.get("manual_review"):
                    _finish_event(message["id"], "completed")
                else:
                    _finish_or_retry(message["id"],
                                     delivery.get("error") or "No se confirmó el envío de respuesta")
            except Exception as exc:
                # The process may have sent before failing. Never send again blindly.
                context['timings']['processing_ms'] = round((time.monotonic()-processing_start)*1000, 3)
                _finish_or_retry(message["id"], str(exc))
            finally:
                _event_context.reset(token)
        except Exception:
            logging.exception("WhatsApp inbox worker failed")
            _inbox_stop.wait(2)


def start_inbox_worker(processor, idle=None) -> None:
    global _inbox_thread
    if os.environ.get("WHATSAPP_PROVIDER", "meta").lower() != "web" and not _client_ports():
        return
    if _inbox_thread and _inbox_thread.is_alive():
        return
    # An interrupted send has an unknown outcome: expose it for review, not replay.
    with closing(_connect_events()) as db, db:
        db.execute("UPDATE received SET status='needs_review', error='Proceso interrumpido: revisar antes de reenviar', updated=CURRENT_TIMESTAMP, finished_at=CURRENT_TIMESTAMP WHERE status='processing'")
    _inbox_stop.clear()
    _inbox_thread = threading.Thread(target=_inbox_loop, args=(processor, idle), name="whatsapp-web-inbox", daemon=True)
    _inbox_thread.start()


def stop_inbox_worker() -> None:
    _inbox_stop.set()
    _inbox_wake.set()
    if _inbox_thread:
        _inbox_thread.join(timeout=3)


def bridge_request(path: str, body: Optional[Dict[str, Any]] = None,
                   client_id: Optional[str] = None) -> Dict[str, Any]:
    context = _event_context.get()
    outbound = body is not None and path.startswith('/send')
    if outbound and context and _event_expired(context['message'], context['message']['_queued_at']):
        raise RuntimeError('Mensaje antiguo; revisar antes de responder')
    guarded = (outbound and context and client_id == 'losetaschile' and
               context['message'].get('kind') not in ('owner_message', 'review_group') and
               re.fullmatch(r'\d{8,20}@(c\.us|lid)', str((body or {}).get('chat_id') or '')))
    if guarded:
        body = {**body, **_guard_event_send(context, body, client_id)}
    with event_phase('send' if outbound else 'bridge_read'):
        result = _bridge_request(path, body, client_id)
    if guarded and result.get('id') and result.get('ack') != -1:
        context.setdefault('sent_ids', set()).add(str(result['id']))
    return result


def _guard_event_send(context, body, client_id):
    """Releer toma manual y chat por cada parte; solo aceptar nuestros IDs confirmados."""
    from . import estado_retenido
    from .config import GUARD_USA_LOCAL_RETENIDO
    from .store import make_memory, _supabase_on
    if _supabase_on() and not (estado_retenido.activo() and GUARD_USA_LOCAL_RETENIDO):
        # Una caída de la nube no autoriza consultar una copia local desactualizada.
        # Con el estado retenido pasa lo mismo (SupabaseMemory levanta y el envío queda
        # bloqueado, fail-closed) salvo que GUARD_USA_LOCAL_RETENIDO (config.py) lo
        # cambie: política que decide el dueño, no el código.
        from .memory_supabase import SupabaseMemory
        memory = SupabaseMemory(fresh=True)
    else:
        memory = make_memory(os.environ.get('STATE_PATH', 'state.json'))
    chat_id = str(body['chat_id'])
    profile = memory.get_client_agent_profile(client_id)
    if not profile:
        raise RuntimeError('No se pudo verificar el estado de atención del chat')
    if (profile.get('response_mode') == 'manual' or
            memory.get_whatsapp_handoff(client_id, chat_id) or
            memory.get_whatsapp_handoff(client_id, str(body.get('to') or ''))):
        raise RuntimeError('El equipo tomó el chat; envío detenido')
    message = context['message']
    if chat_id != message.get('chat_id'):
        raise RuntimeError('El envío no corresponde al chat del evento')
    expected = str(message.get('id') or '').rsplit(':', 1)[-1]
    account = str(message.get('to_phone_id') or profile.get('whatsapp_number') or '')
    if not account:
        # El evento debe identificar también la cuenta que recibe el mensaje.
        raise RuntimeError('Falta cuenta verificable para revisar el chat')
    response = read_chat_messages(client_id, account, chat_id, limit=100)
    messages = response.get('messages') or []
    source = next((i for i, item in enumerate(messages) if item.get('id') == expected), None)
    if source is None:
        raise RuntimeError('No se pudo verificar el mensaje de origen')
    own_ids = context.get('sent_ids', set())
    if any(str(item.get('id') or '') not in own_ids for item in messages[source+1:]):
        raise RuntimeError('El chat cambió durante el envío; revisar antes de responder')
    if messages[source].get('fromMe'):
        raise RuntimeError('El mensaje de origen no corresponde al cliente')
    return {'expected_last_id': str(messages[-1]['id']),
            'expires_at': min(float(message['timestamp']), message['_queued_at']) +
                          _max_age(message)}


def _bridge_target(client_id=None) -> tuple[str, str]:
    """(URL base, secreto) del puente de este cliente; siempre en localhost."""
    secret = os.environ.get("WHATSAPP_WEB_BRIDGE_TOKEN", "")
    if len(secret) < 32:
        raise RuntimeError("Falta configurar WHATSAPP_WEB_BRIDGE_TOKEN")
    from .config import DEFAULT_INBOUND_CLIENT_ID
    if client_id and client_id != DEFAULT_INBOUND_CLIENT_ID:
        port = _client_ports().get(client_id)
        if not port:
            raise RuntimeError(f"No hay puente WhatsApp configurado para {client_id}")
        base = f"http://127.0.0.1:{port}"
    else:
        base = os.environ.get("WHATSAPP_WEB_BRIDGE_URL", "http://127.0.0.1:8810").rstrip("/")
    if not base.startswith("http://127.0.0.1:") and not base.startswith("http://localhost:"):
        raise RuntimeError("El puente de WhatsApp Web debe usar localhost")
    return base, secret


def _bridge_request(path, body=None, client_id=None):
    base, secret = _bridge_target(client_id)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base + path, data=data,
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=90 if data is not None else 5) as res:
            return json.load(res)
    except urllib.error.HTTPError as exc:
        try:
            detail = str(json.load(exc).get("error") or "")[:300]
        except (ValueError, OSError, AttributeError):
            detail = ""
        raise RuntimeError(f"Puente WhatsApp Web: HTTP {exc.code}" +
                           (f" · {detail}" if detail else "")) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Puente WhatsApp Web sin conexión") from exc


class ChatPhotoError(RuntimeError):
    """La foto no se puede entregar; `status` es el código HTTP para el panel."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status


_PHOTO_TOO_BIG = "La foto supera el tamaño permitido"
_PHOTO_ERRORS = {
    400: "Id de chat o de mensaje inválido",
    404: "Esta foto ya no está disponible en WhatsApp",
    413: _PHOTO_TOO_BIG,
    415: "Este mensaje no es una foto",
    504: "WhatsApp tardó demasiado en entregar la foto; intenta de nuevo",
}


def photo_type(data: bytes) -> Optional[str]:
    """Tipo según los bytes reales; None si no es JPEG, PNG ni WebP (SVG y HTML incluidos)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def read_chat_photo(client_id: str, chat_id: str, message_id: str) -> tuple[bytes, str]:
    """(bytes, tipo) de una foto. El puente comprueba que el mensaje sea de ese chat.

    Va aparte de bridge_request: son bytes, con su propio tope y su propia espera.
    """
    limits = config.WHATSAPP_CHAT_PHOTO
    max_bytes = limits["max_bytes"]
    base, secret = _bridge_target(client_id)
    url = (f"{base}/chats/{quote(chat_id, safe='')}/media?message_id={quote(message_id, safe='')}"
           f"&max_bytes={max_bytes}&timeout_ms={limits['timeout_s'] * 1000}")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {secret}"})
    try:
        # El puente corta antes: así responde él con el motivo y no queda trabajando solo.
        with urllib.request.urlopen(req, timeout=limits["timeout_s"] + 10) as res:
            data = res.read(max_bytes + 1)
            declared = int(res.headers.get("Content-Length") or 0)
    except urllib.error.HTTPError as exc:
        with exc:
            try:
                reason = json.load(exc).get("error")
            except (ValueError, OSError, AttributeError):
                reason = None
        # Un puente anterior a esta función contesta 404 a la ruta, no a la foto.
        if exc.code in _PHOTO_ERRORS and reason != "not found":
            status = 503 if exc.code == 504 else exc.code
            raise ChatPhotoError(status, _PHOTO_ERRORS[exc.code]) from exc
        raise ChatPhotoError(503, "No se pudo leer la foto desde WhatsApp Web") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ChatPhotoError(503, "Puente WhatsApp Web sin conexión") from exc
    if len(data) > max_bytes:
        raise ChatPhotoError(413, _PHOTO_TOO_BIG)
    if len(data) < declared:
        raise ChatPhotoError(503, "La foto llegó incompleta; intenta de nuevo")
    kind = photo_type(data)
    if not kind:
        raise ChatPhotoError(415, _PHOTO_ERRORS[415])
    return data, kind


_CATALOG_IMAGES = frozenset({
    "gama-bordes-piscina.jpeg",
    "borde-recto-nariz-50x50.png", "ladrillo-cruzado-40x40.jpeg",
    "sol-40x40.jpeg", "sol-rustico-40x40.jpeg",
    "adoquin-40x40.jpeg", "laja-espanola-40x40.jpeg",
    "gregioriano-40x40.jpeg",
    "dormiente-1-16x40.jpeg", "dormiente-2-16x40.jpeg",
    "deck-50x50.jpeg", "esquina-piscina-50x50.jpeg",
    "extension-borde-piscina-50x50.jpeg",
})


def _verified_account(client_id: str, expected_account: str) -> None:
    expected = "".join(c for c in expected_account if c.isdigit())
    if not client_id or not 8 <= len(expected) <= 15:
        raise ValueError("Falta empresa o número receptor válido")
    status = bridge_request("/status", client_id=client_id)
    actual = "".join(c for c in str(status.get("account") or "") if c.isdigit())
    if status.get("state") != "ready" or actual != expected:
        raise RuntimeError("El número conectado no coincide con el asignado al cliente")


def read_chat_messages(client_id: str, expected_account: str, chat_id: str,
                       limit: int = 100) -> Dict[str, Any]:
    """Read recent messages from the verified WhatsApp Web account for a chat."""
    if not re.fullmatch(r"\d{8,20}@(c\.us|lid)", chat_id or ""):
        raise ValueError("ID de chat inválido")
    if not 1 <= int(limit) <= 100:
        raise ValueError("Límite de mensajes inválido")
    _verified_account(client_id, expected_account)
    path = f"/chats/{quote(chat_id, safe='')}/messages?limit={int(limit)}"
    return bridge_request(path, client_id=client_id)


def send_group_text(client_id: str, expected_account: str,
                    group_id: str, text: str) -> Dict[str, Any]:
    """Send text to an existing group on the client's verified WhatsApp account.

    A missing message ID is an uncertain send. Callers must inspect the group
    before considering a retry; bridge_request never retries POST.
    """
    if not re.fullmatch(r"[0-9-]{8,40}@g\.us", group_id or ""):
        raise ValueError("ID de grupo inválido")
    if not text or not text.strip() or len(text) > 4096:
        raise ValueError("Texto de grupo inválido")
    _verified_account(client_id, expected_account)
    result = bridge_request("/send-group", {"group_id": group_id, "text": text.strip()},
                            client_id=client_id)
    if not result.get("id") or result.get("ack") == -1:
        raise RuntimeError("Envío al grupo sin confirmación; revisar antes de reintentar")
    return result


def send_owner_text(client_id: str, expected_account: str, phone: str, text: str) -> Dict[str, Any]:
    """Aviso de derivación al WhatsApp personal del dueño, desde el número del negocio.

    Como `send_group_text`: un envío sin id es incierto y no se reintenta a ciegas."""
    number = "".join(c for c in str(phone or "") if c.isdigit())
    if not 8 <= len(number) <= 15:
        raise ValueError("Teléfono del dueño inválido")
    if not text or not text.strip() or len(text) > 4096:
        raise ValueError("Texto del aviso inválido")
    _verified_account(client_id, expected_account)
    result = bridge_request("/send", {"to": number, "text": text.strip(), "chat_id": ""},
                            client_id=client_id)
    if not result.get("id") or result.get("ack") == -1:
        raise RuntimeError("Envío al dueño sin confirmación; revisar antes de reintentar")
    return result


def send_catalog_image(client_id: str, expected_account: str, to: str,
                       image: str, caption: str, chat_id: str = "") -> Dict[str, Any]:
    """Send one allowlisted LosetasChile catalog image to an individual chat."""
    if client_id != "losetaschile":
        raise ValueError("Catálogo de imágenes disponible solo para LosetasChile")
    number = "".join(c for c in str(to or "") if c.isdigit())
    if not 8 <= len(number) <= 15:
        raise ValueError("Destinatario inválido")
    if chat_id and not re.fullmatch(r"\d{8,20}@(c\.us|lid)", chat_id):
        raise ValueError("Chat individual inválido")
    if chat_id.endswith("@c.us") and chat_id.split("@", 1)[0] != number:
        raise ValueError("El chat no coincide con el destinatario")
    if image not in _CATALOG_IMAGES:
        raise ValueError("Imagen fuera del catálogo autorizado")
    if not caption or not caption.strip() or len(caption) > 1024:
        raise ValueError("Descripción de imagen inválida")
    _verified_account(client_id, expected_account)
    if image in config.LOSETASCHILE_COLOR_VIDEO_WITH_IMAGES:
        _send_color_video(client_id, number, chat_id)
    result = bridge_request("/send-catalog-image", {
        "to": number, "chat_id": chat_id, "image": image, "caption": caption.strip(),
    }, client_id=client_id)
    if not result.get("id") or result.get("ack") == -1:
        raise RuntimeError("Envío de imagen sin confirmación; revisar antes de reintentar")
    return result


def _send_color_video(client_id: str, number: str, chat_id: str) -> None:
    """Video de colores antes de la imagen de la gama. Es un extra: si falla o queda
    incierto se registra y sigue la imagen con la pregunta; nunca se reintenta."""
    try:
        result = bridge_request("/send-catalog-video", {
            "to": number, "chat_id": chat_id, "video": config.LOSETASCHILE_COLOR_VIDEO,
            "caption": config.LOSETASCHILE_COLOR_VIDEO_CAPTION,
        }, client_id=client_id)
        if not result.get("id") or result.get("ack") == -1:
            logging.warning("Video de colores sin confirmación; sigue la imagen")
    except RuntimeError as exc:
        logging.warning("Video de colores no enviado: %s", exc)


def catalog_pdf_matches_prices(category: str, prices: Dict[str, Any]) -> bool:
    """True only if every price printed in the designed PDF equals the live price list."""
    printed = config.LOSETASCHILE_CATALOG_PDF_PRICES.get(category)
    if not printed:
        return False
    for price_id, amount in printed.items():
        if price_id in config.LOSETASCHILE_CATALOG_PDF_ACCEPTED_DIFFS:
            continue
        live = prices.get(price_id)
        if isinstance(live, bool) or not isinstance(live, (int, float)) or live != amount:
            return False
    return True


def send_catalog_document(client_id: str, expected_account: str, to: str,
                          category: str, pricing: Dict[str, Any],
                          chat_id: str = "") -> Dict[str, Any]:
    """Send one PDF assembled from verified photos and current structured prices."""
    if client_id != "losetaschile" or category not in {"bordes", "pastelones"}:
        raise ValueError("Catálogo visual no autorizado")
    number = "".join(c for c in str(to or "") if c.isdigit())
    if not 8 <= len(number) <= 15:
        raise ValueError("Destinatario inválido")
    if chat_id and not re.fullmatch(r"\d{8,20}@(c\.us|lid)", chat_id):
        raise ValueError("Chat individual inválido")
    if chat_id.endswith("@c.us") and chat_id.split("@", 1)[0] != number:
        raise ValueError("El chat no coincide con el destinatario")
    prices = {str(item.get("id")): item.get("unit_price")
              for item in pricing.get("items", []) if item.get("id")}
    static_pdf = catalog_pdf_matches_prices(category, prices)
    if not static_pdf:
        logging.warning("Catálogo PDF de %s no coincide con la lista de precios; se envía el generado",
                    category)
    _verified_account(client_id, expected_account)
    result = bridge_request("/send-catalog-document", {
        "to": number, "chat_id": chat_id, "category": category, "prices": prices,
        "static_pdf": static_pdf,
    }, client_id=client_id)
    if not result.get("id") or result.get("ack") == -1:
        raise RuntimeError("Envío de catálogo sin confirmación; revisar antes de reintentar")
    return result


def send_choice_poll(client_id: str, expected_account: str, to: str,
                     chat_id: str, poll_key: str) -> Dict[str, Any]:
    """Send one of the configured one-choice polls to a verified chat."""
    if client_id != "losetaschile":
        raise ValueError("Encuesta de despacho disponible solo para LosetasChile")
    number = "".join(c for c in str(to or "") if c.isdigit())
    if not 8 <= len(number) <= 15 or not re.fullmatch(r"\d{8,20}@(c\.us|lid)", chat_id or ""):
        raise ValueError("Destinatario de encuesta inválido")
    if chat_id.endswith("@c.us") and chat_id.split("@", 1)[0] != number:
        raise ValueError("El chat no coincide con el destinatario")
    _verified_account(client_id, expected_account)
    if poll_key not in {"product", "color", "delivery"}:
        raise ValueError("Encuesta de LosetasChile desconocida")
    endpoint = "/send-delivery-poll" if poll_key == "delivery" else "/send-poll"
    result = bridge_request(endpoint, {"to": number, "chat_id": chat_id,
                                       "poll_key": poll_key}, client_id=client_id)
    if not result.get("id") or result.get("ack") == -1:
        raise RuntimeError("Encuesta sin confirmación; revisar el chat antes de reintentar")
    return {"status": "sent", **result}


def send_delivery_poll(client_id: str, expected_account: str, to: str,
                       chat_id: str) -> Dict[str, Any]:
    """Compatibility wrapper for the delivery poll."""
    return send_choice_poll(client_id, expected_account, to, chat_id, "delivery")


class WhatsAppWebSender:
    name = "whatsapp_web"

    def send(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        from .channels import _result
        to = "".join(c for c in str(msg.get("to") or "") if c.isdigit())
        if msg.get("whatsapp_send_type") == "template":
            return _result("whatsapp", to, "skipped", error="solo respuestas entrantes; campañas desactivadas", via=self.name)
        if not to or not str(msg.get("body") or "").strip():
            return _result("whatsapp", to or None, "skipped", error="falta destinatario o texto", via=self.name)
        client_id = msg.get("client_id")
        expected = "".join(c for c in str(msg.get("whatsapp_from") or "") if c.isdigit())
        if client_id and not expected:
            return _result("whatsapp", to, "error", error="Falta número receptor del cliente", via=self.name)
        if expected:
            status = bridge_request("/status", client_id=client_id)
            actual = "".join(c for c in str(status.get("account") or "") if c.isdigit())
            if status.get("state") != "ready" or actual != expected:
                return _result("whatsapp", to, "error",
                               error="El número conectado no coincide con el asignado al cliente", via=self.name)
        payload = {"to": to, "text": msg["body"],
                   "chat_id": msg.get("whatsapp_chat_id") or ""}
        if client_id == "losetaschile" and LOSETASCHILE_WHATSAPP_CATALOG_URL in msg["body"]:
            payload["link_preview"] = False
        cfg = WHATSAPP_HUMAN_DELIVERY
        if msg.get("humanize") and cfg["enabled"]:
            parts = (agent_bubbles(payload["text"], LOSETASCHILE_AGENT["max_burbujas"])
                     if msg.get("agent_bubbles") else
                     split_whatsapp_parts(payload["text"], cfg["max_parts"], cfg["min_split_chars"]))
            sent_parts = []
            for number, part in enumerate(parts):
                try:
                    result = bridge_request(
                        "/send", {**payload, "text": part, "typing_ms": typing_ms(part, cfg)},
                        client_id=client_id)
                    failure = None if result.get("id") and result.get("ack") != -1 else \
                        "El puente no confirmó la aceptación del mensaje"
                except Exception as exc:  # noqa: BLE001 — see below
                    if number == 0:
                        raise
                    failure = str(exc)
                if failure and number > 0:
                    # Part 1 is already in the chat: report instead of raising, so the
                    # outbox does not retry the whole message and duplicate it.
                    outcome = _result("whatsapp", to, "error", via=self.name,
                                      error=f"envío parcial: salieron {len(sent_parts)} de "
                                            f"{len(parts)} partes ({failure})")
                    outcome["partial"] = True
                    outcome["sent_text"] = "\n\n".join(sent_parts)
                    return outcome
                if failure:
                    break
                sent_parts.append(part)
        else:
            result = bridge_request("/send", payload, client_id=client_id)
        if not result.get("id") or result.get("ack") == -1:
            return _result("whatsapp", to, "error", error="El puente no confirmó la aceptación del mensaje", via=self.name)
        outcome = _result("whatsapp", to, "sent", id=result["id"], via=self.name)
        outcome["delivery_status"] = "accepted"  # no equivale a entrega al teléfono
        outcome["ack"] = result.get("ack")
        return outcome
