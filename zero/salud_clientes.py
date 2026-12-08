"""Lectura de la salud operativa de los agentes de WhatsApp registrados."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import sqlite3

from . import config
from .client_data import client_data
from .client_integrations import configured
from .whatsapp_event_review import list_event_reviews
from .whatsapp_web import _client_ports, bridge_request


NO_URGENTE = "[no urgente] "
PREFIJO_CLIENTE = "Cliente "
_MOTIVOS_MOTOR = {"El agente no pudo redactar una respuesta", "Sin saldo en Anthropic"}


def aviso_cliente(memory, cliente, problema):
    nombre = client_data(memory, cliente).rules()["display_name"]
    return f"{PREFIJO_CLIENTE}{nombre}: {problema}"


def problema_puente(estado):
    if estado.get("qr") or estado.get("state") == "scan_qr":
        return "el puente WhatsApp Web pide vincular el número con QR"
    if estado.get("state") != "ready":
        return "el puente WhatsApp Web está sin conexión"
    return ""


def _actividad(memory, ahora):
    desde = ahora - timedelta(minutes=config.SALUD_CLIENTE_VENTANA_MIN)
    actividad = defaultdict(Counter)
    for evento in memory.actions:
        accion = evento.get("action")
        if accion not in ("reply", "pipeline_error", "whatsapp_review_required",
                          "review_group_notice_failed"):
            continue
        try:
            fecha = datetime.fromisoformat(evento["ts"])
        except (KeyError, TypeError, ValueError):
            continue
        if fecha.tzinfo is None:
            fecha = fecha.replace(tzinfo=timezone.utc)
        if not desde <= fecha <= ahora:
            continue
        if accion == "reply" and evento.get("channel") != "whatsapp":
            continue
        if accion == "whatsapp_review_required" and evento.get("reason") not in _MOTIVOS_MOTOR:
            continue
        actividad[evento.get("client")][accion] += 1
    return actividad


def revisar_clientes(memory, *, ahora=None):
    try:
        puertos = _client_ports()
    except RuntimeError:
        puertos = {}
        fallas = ["no se pudo leer la configuración de puentes WhatsApp Web por cliente"]
    else:
        fallas = []
    actividad = _actividad(memory, ahora or datetime.now(timezone.utc))
    for cliente in sorted(memory.clients):
        perfil = memory.get_client_agent_profile(cliente)
        if not (cliente == config.DEFAULT_INBOUND_CLIENT_ID or cliente in puertos
                or perfil.get("whatsapp_number") or configured(cliente, "whatsapp")):
            continue
        if cliente in puertos and cliente != config.DEFAULT_INBOUND_CLIENT_ID:
            try:
                problema = problema_puente(bridge_request("/status", client_id=cliente))
            except (RuntimeError, OSError, ValueError, AttributeError):
                problema = "no se pudo verificar el puente WhatsApp Web"
            if problema:
                fallas.append(aviso_cliente(memory, cliente, problema))

        if perfil.get("response_mode") == "manual":
            continue
        eventos = actividad[cliente]
        derivados = eventos["whatsapp_review_required"]
        errores = derivados + eventos["pipeline_error"]
        # «reply» es el mensaje entrante y ya incluye los que acabaron derivados.
        # El log puede empezar justo después de un entrante en el borde de la ventana.
        total = max(eventos["reply"], derivados) + eventos["pipeline_error"]
        if total and errores / total > config.SALUD_CLIENTE_PROPORCION_FALLOS:
            fallas.append(aviso_cliente(memory, cliente, "el agente supera el umbral de fallos del motor"))
        if eventos["review_group_notice_failed"]:
            fallas.append(aviso_cliente(memory, cliente, "falló el aviso al grupo de revisión"))

        try:
            casos = memory.list_knowledge_gaps(cliente) + list_event_reviews(memory, cliente)
        except (sqlite3.Error, OSError):
            fallas.append(aviso_cliente(memory, cliente, "no se pudo consultar la cola de revisión"))
            continue
        abiertos = sum(caso.get("estado", "abierta") == "abierta" for caso in casos)
        if abiertos > config.SALUD_CLIENTE_ATENCION_MAX:
            fallas.append(NO_URGENTE + aviso_cliente(memory, cliente, "hay atención acumulada"))
    return fallas
