"""Static configuration: models, tiers, and qualified-lead rules.

Everything that defines *policy* (what a tier gets, what makes a lead deliverable,
which model each role uses) lives here so it can change without touching logic.
"""
from __future__ import annotations
import os

# --- Models ------------------------------------------------------------------
FABLE = "claude-fable-5"      # el más potente — cerebro de ZERO (orquestador).
OPUS = "claude-opus-4-8"      # Opus 4.8 — alternativa fuerte.
SONNET = "claude-sonnet-4-6"  # sub-agentes críticos en la ruta API.

ZERO_MODEL = FABLE

# --- Día autónomo -------------------------------------------------------------
# El juez sigue en Claude porque es la puerta que aprueba los commits.
DIA_MOTOR = {"planificador": "opencode", "ejecutor": "opencode", "juez": "claude"}
DIA_MODELO_OPENCODE = "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free"
# Pasos que, si OpenCode se queda sin cupo gratis del día, se repiten con Claude por
# suscripción (sin costo extra; gasta cupo del plan). Decisión de Diego, 2026-12-15.
DIA_RESPALDO_CLAUDE = frozenset({"planificador", "ejecutor"})

# --- Vendors -------------------------------------------------------------------
# Vendedor asignado a un cliente cuando no se elige uno explícitamente. Debe
# existir en el catálogo semilla (zero/vendors.py::seed_vendors).
DEFAULT_VENDOR_ID = "fernanda"

# --- WhatsApp entrante de un desconocido (sin lead previo) --------------------
# Un vendedor de verdad SIEMPRE contesta a quien le escribe por primera vez —
# no solo a quienes ZERO contactó antes. Decisión de Diego (2026-07-22): un
# desconocido que escribe se registra como lead NUEVO bajo este cliente, en vez
# de ignorarse en silencio (antes: "inbound_unmatched" y nada más).
#
# Por qué hace falta un default explícito: el número que RECIBE el mensaje
# resuelve a un VENDEDOR (Fernanda/Stéfano), no a un cliente — y varios
# clientes pueden compartir el mismo vendedor (zero/vendors.py::
# clients_count_for). Si ese número pertenece a un único cliente sin
# ambigüedad, ZERO usa ese (correcto en producción, con un número propio por
# cliente). Si no hay un cliente único para el número de Meta, cae aquí.
# `None`/"" desactiva el catch-all (vuelve al comportamiento anterior: ignora
# al desconocido) — útil si algún día hay varios clientes reales y ya no
# tiene sentido adivinar.
#
# 2026-08-21: pasa de "demo" a "zeroai". El catch-all decide CON QUÉ NEGOCIO se
# atiende a un desconocido, y "demo" era una ficha de prueba (pallets de madera):
# quien escribiera al WhatsApp recibía una oferta de pallets en vez de nuestros
# servicios. Hoy el número entrante es el nuestro y a quien escribe le vendemos
# lo nuestro. Cuando haya un segundo cliente real con número propio, esto deja de
# usarse: `_resolve_inbound_client` resuelve por `phone_id` del vendedor y solo
# cae acá si no puede (ver zero/orchestrator.py::handle_inbound).
DEFAULT_INBOUND_CLIENT_ID = os.environ.get("DEFAULT_INBOUND_CLIENT_ID", "zeroai")
# El número Web real del catch-all. Estados antiguos todavía guardan el número
# de demostración 1111 en Fernanda; no se debe usar ese dato para enrutar.
DEFAULT_INBOUND_WHATSAPP_NUMBER = os.environ.get("DEFAULT_INBOUND_WHATSAPP_NUMBER", "56964537891")

# Saludo de WhatsApp según la hora local de los negocios atendidos en Chile.
# Los límites pertenecen a la política; el cálculo usa ZoneInfo para respetar
# los cambios de horario de verano/invierno.
WHATSAPP_TIME_ZONE = "America/Santiago"
WHATSAPP_MORNING_START_HOUR = 5
WHATSAPP_AFTERNOON_START_HOUR = 12
WHATSAPP_EVENING_START_HOUR = 20
WHATSAPP_INBOUND_MAX_AGE_SECONDS = 300
WHATSAPP_INBOUND_CLOCK_SKEW_SECONDS = 60
# Diego, 2026-11-22: con el PC apagado, los mensajes de clientes llegaban horas tarde y se
# descartaban por antiguos. En las cuentas con el agente que conduce, un mensaje de cliente se
# responde hasta 12 horas después, solo el último de cada chat y solo si nadie del equipo
# escribió después (lo verifica _guard_event_send leyendo el chat).
WHATSAPP_LATE_REPLY_ACCOUNTS = ("56964537891",)  # WhatsApp público de PoolEdge
WHATSAPP_LATE_REPLY_MAX_AGE_SECONDS = 12 * 3600
# Diego, 2026-12-25: a quien pregunta valores solo se le dice que están en el catálogo, que
# el sistema ya envió (o envía justo antes de este texto). El agente no escribe precios.
LOSETASCHILE_VALORES_EN_CATALOGO = "Los valores están en el catálogo que le envié."
# Ráfagas (Diego, 2026-12-19): el cliente suele escribir varios mensajes seguidos. Se espera
# este silencio del chat antes de responder y se contesta una sola vez al último mensaje
# (el agente lee el chat completo). Ahorra llamadas al modelo de pago.
WHATSAPP_INBOUND_DEBOUNCE_SECONDS = 20
WHATSAPP_DEBOUNCE_ACCOUNTS = ("56964537891",)  # WhatsApp público de PoolEdge
# Fallas pasajeras (red, Supabase, puente caído): el mensaje vuelve a la cola en vez de quedar
# sin respuesta. Antes de responder el agente relee el chat, así que no duplica envíos.
WHATSAPP_INBOUND_RETRY = {
    "intentos": 3,
    "espera_s": 120,
    "marcas": ("temporary failure", "name resolution", "timed out", "timeout",
               "connection reset", "connection refused", "urlopen error",
               "no pude contactar a supabase", "http 502", "http 503", "http 504",
               "overloaded", "puente whatsapp web"),
}

# Entrega "humana" de las respuestas AUTOMÁTICAS del agente por WhatsApp Web: un
# bloque único y instantáneo delata a un bot. Se parte en pocos mensajes y se
# muestra "escribiendo..." un rato proporcional al largo. Las respuestas manuales
# de una persona nunca se humanizan. Cotizaciones, links y listas no se parten.
WHATSAPP_HUMAN_DELIVERY = {"enabled": True, "ms_per_char": 35, "min_typing_ms": 800,
                           "max_typing_ms": 4000, "max_parts": 3, "min_split_chars": 120}

# Variantes de textos de respaldo (deterministas: se elige por índice estable,
# ver whatsapp_format.pick_variant). La primera es la redacción histórica.
WHATSAPP_FALLBACK_GREETINGS_NAMED = (
    "¡{greeting}, {name}! Cuénteme qué está buscando.",
    "¡{greeting}, {name}! ¿Qué está buscando?",
    "¡{greeting}, {name}! Gracias por escribirnos. ¿Qué está buscando?",
)
WHATSAPP_FALLBACK_GREETINGS = (
    "¡{greeting}! Cuénteme qué está buscando.",
    "¡{greeting}! ¿Qué está buscando?",
    "¡{greeting}! Gracias por escribirnos. ¿Qué está buscando?",
)
# Ninguna promete plazos ni dice que una persona ya lo vio.
WHATSAPP_REVIEW_NOTICES = (
    "Recibí su mensaje. Necesito revisar su consulta antes de responderle bien; quedó pendiente en este chat.",
    "Gracias por escribir. Voy a revisar su consulta con cuidado y le respondo por este mismo chat.",
    "Recibí su consulta y la voy a revisar para responderle bien; la respuesta le llega por este chat.",
)

# Grupo de revisión por cliente: el aviso GENÉRICO que ASXUM publica en el grupo de WhatsApp
# del dueño del negocio (<CLIENTE>_REVIEW_GROUP_ID) cuando una consulta queda para una persona.
# El prefijo identifica la publicación como del propio ASXUM: nunca se lee como respuesta del dueño.
# PoolEdge conserva su formato propio (presupuestos y pedidos).
REVIEW_GROUP_NOTICE_PREFIX = "*AVISO ASXUM*"
REVIEW_GROUP_NOTICE_PREFIX_ANTERIOR = "*AVISO ZERO*"   # publicaciones previas al cambio de marca (2026-12-24)
REVIEW_GROUP_NOTICE_TEMPLATE = (
    "{prefix} · {empresa}\n"
    "Cliente: {cliente}\n"
    "Pidió: {pidio}\n"
    "Motivo: {motivo}\n"
    "Chat: {chat}"
)
REVIEW_GROUP_NOTICE_NO_NAME = "sin nombre"
REVIEW_GROUP_NOTICE_NO_TEXT = "mensaje sin texto (audio, foto o adjunto)"
REVIEW_GROUP_NOTICE_ASK_CHARS = 200
# Un mismo chat con el mismo motivo avisa una sola vez dentro de esta ventana (horas).
REVIEW_GROUP_NOTICE_DEBOUNCE_HOURS = 6
# Tras un fallo claro del envío (puente caído, grupo inválido) se reintenta recién pasado esto
# (minutos), para no esperar al puente en cada mensaje que derive.
REVIEW_GROUP_NOTICE_RETRY_MINUTES = 30
# Un envío "sin confirmación" puede haber llegado: se cuenta como enviado, no se reintenta.
REVIEW_GROUP_UNCONFIRMED_MARK = "sin confirmación"

# --- Derivación a una persona para CUALQUIER negocio (pedido de Diego, 2026-12-19) -----------
# Cuando el cliente pide una persona o el agente no sabe responder, alguien del negocio debe
# enterarse: el aviso (mismo texto que el del grupo) va al grupo de revisión del negocio
# (<CLIENTE>_REVIEW_GROUP_ID) y/o al WhatsApp del dueño, guardado en el perfil del agente
# (`derivacion_whatsapp_dueno`), enviado desde el propio número del negocio. Si el negocio no
# tiene ninguno de los dos, se avisa a ZeroAI (notify_owner): nunca «nadie se entera».
# PoolEdge (`losetaschile`) no pasa por aquí: conserva su flujo propio.
DERIVACION_CLIENTES_EXCLUIDOS = frozenset({"losetaschile"})
# Cuando el agente no supo responder, el agente calla en ese chat por estas horas para que
# responda la persona avisada (el perfil puede fijar `derivacion_pausa_horas`; 0 = no pausar).
# Mismo plazo que la pausa por intervención del dueño. Pedir una persona pausa sin plazo.
DERIVACION_PAUSA_HORAS = 12
# Máximo que el perfil puede fijar (horas) y largo válido de un WhatsApp (dígitos con país).
DERIVACION_PAUSA_MAX_HORAS = 24 * 30
WHATSAPP_DIGITOS_MIN, WHATSAPP_DIGITOS_MAX = 8, 15
# Lo que lee el cliente que pidió una persona. El de ZeroAI nombra a Diego porque es él quien
# contesta ese número; para un negocio cualquiera, el genérico (honesto: alguien fue avisado).
WHATSAPP_HUMAN_REQUEST_ACK_GENERICO = "Le paso su mensaje a una persona del equipo; le responde por este mismo chat."
# (WHATSAPP_HUMAN_REQUEST_ACK_POR_CLIENTE se define junto a WHATSAPP_HUMAN_REQUEST_ACK, más abajo.)
# Lo que lee el cliente cuando el agente no supo responder y el chat queda pausado: una persona
# avisada responde. Sin plazos ni «ya lo vio».
WHATSAPP_DERIVACION_NOTICES = (
    "Su consulta quedó con una persona del equipo; le responde por este mismo chat.",
    "Le paso su consulta a una persona del equipo para responderle bien; le escribe por este chat.",
    "Una persona del equipo revisa su consulta y le responde por este mismo chat.",
)
# Aviso a ZeroAI cuando un negocio no tiene ni grupo ni WhatsApp del dueño configurado.
# También cuando el aviso al negocio no pudo salir (sin número conectado o envío fallido).
DERIVACION_SIN_DESTINO_TEMPLATE = (
    "{empresa}: una consulta quedó para una persona y {problema}.\n"
    "Cliente: {cliente} ({chat})\nPidió: {pidio}\nMotivo: {motivo}"
)
DERIVACION_PROBLEMA_SIN_DESTINO = "el negocio no tiene grupo de revisión ni WhatsApp del dueño configurado"
DERIVACION_PROBLEMA_SIN_NUMERO = "no hay número del negocio conectado para avisarle"
DERIVACION_PROBLEMA_ENVIO_FALLO = "el aviso al negocio falló"

# Presupuestos genéricos (zero/presupuestos.py): SOLO textos. Las reglas que los gobiernan
# (presupuestos_activos, precios_con_iva, despacho_por_comuna, ...) viven en
# REGLAS_CLIENTE_DEFAULT. El borrador va al grupo del dueño; al cliente final solo el acuse.
# El prefijo identifica el borrador como publicación de ZERO (whatsapp_web._AGENT_POSTS).
PRESUPUESTO_BORRADOR_PREFIJO = "*PRESUPUESTO · REVISIÓN INTERNA*"
PRESUPUESTO_ACUSE_CLIENTE = ("Gracias, recibí su pedido. Le preparo el presupuesto y se lo "
                             "envío en breve por este chat.")
PRESUPUESTO_BORRADOR_ENCABEZADO = "{prefijo} · {empresa}\nCliente: {cliente} · {telefono}"
PRESUPUESTO_BORRADOR_LINEA = "{qty} × {nombre} · {unitario} c/u = {subtotal}"
PRESUPUESTO_BORRADOR_STOCK = {
    "agotado": "⚠️ Stock: {texto}",
    "insuficiente": "⚠️ Stock: {texto} (pidió {qty})",
    "sin_dato": "⚠️ Stock por confirmar",
}
# Lo pedido que no calza con UN producto del catálogo (no existe, o el nombre es ambiguo).
PRESUPUESTO_BORRADOR_NO_ENCONTRADO = "No se identificó en el catálogo: {items}"
PRESUPUESTO_BORRADOR_SUBTOTAL_CON_IVA = "Subtotal productos: {subtotal} (IVA incluido)"
PRESUPUESTO_BORRADOR_SUBTOTAL_SIN_IVA = ("Subtotal productos: {subtotal} + IVA {pct}% {iva} = "
                                         "{total_productos}")
PRESUPUESTO_BORRADOR_DESPACHO = {
    "tabla": "Despacho a {comuna}: {monto} (tabla)",
    "gratis": "Despacho: gratis (compra desde {umbral})",
    "retiro": "Entrega: retiro (sin despacho)",
    "por_confirmar": "Despacho{a_comuna}: por confirmar",
    "sin_dato": "Entrega: no indicó retiro o despacho",
}
PRESUPUESTO_BORRADOR_TOTAL = "Total: {total}"
PRESUPUESTO_BORRADOR_TOTAL_PENDIENTE = "Total productos: {total_productos} + despacho por confirmar"
PRESUPUESTO_BORRADOR_ABONO = "Abono: {abono}"
PRESUPUESTO_BORRADOR_MINIMO = "⚠️ Compra mínima {minimo}: este pedido no la alcanza"
PRESUPUESTO_BORRADOR_FALTAN = "Falta confirmar: {faltan}"
PRESUPUESTO_FALTA = {
    "despacho": "el despacho",
    "entrega": "retiro o despacho",
    "stock": "stock de {nombres}",
    "no_encontrado": "lo que no se identificó en el catálogo",
    "minimo": "la compra mínima",
    "entrega_historial": "la entrega (salió de un mensaje anterior)",
}
PRESUPUESTO_BORRADOR_PIE = ("Responde citando este mensaje: «ok» para enviarlo así, o corrige: "
                            "«Despacho $6.000», «Retiro», «Fecha: 12/12».")
# Motivos con que el pedido queda en Atención cuando el borrador no llega al grupo.
PRESUPUESTO_SIN_GRUPO_MOTIVO = ("Presupuesto para revisar: el cliente no tiene grupo de revisión "
                                "configurado")
PRESUPUESTO_ENVIO_FALLIDO_MOTIVO = "Presupuesto para revisar: no se pudo publicar en el grupo ({error})"

# Aprobación del dueño (PR 3): SOLO textos. Lo que se lee de la respuesta del dueño es
# «ok», «Despacho $X», «Despacho gratis», «Retiro» y «Fecha <texto>»; cambios de cantidad o
# precio no (diseño 3.5): esos los resuelve el dueño en el chat del cliente.
# Mensaje final al cliente: todo número sale del borrador (catálogo) o del dueño (despacho).
PRESUPUESTO_FINAL_ENCABEZADO = "*Presupuesto · {empresa}*\nEmitido: {emitido}"
PRESUPUESTO_FINAL_LINEA = "{qty} × {nombre} · {unitario} c/u = {subtotal}"
PRESUPUESTO_FINAL_SUBTOTAL_CON_IVA = "Subtotal productos: {subtotal} (IVA incluido)"
PRESUPUESTO_FINAL_SUBTOTAL_SIN_IVA = "Subtotal productos: {subtotal} + IVA {pct}% {iva} = {total_productos}"
PRESUPUESTO_FINAL_A_COMUNA = " a {comuna}"
PRESUPUESTO_FINAL_DESPACHO = "Despacho{a_comuna}: {monto}"
PRESUPUESTO_FINAL_DESPACHO_GRATIS = "Despacho{a_comuna}: sin costo"
PRESUPUESTO_FINAL_RETIRO = "Entrega: retiro en el local (sin costo de despacho)"
PRESUPUESTO_FINAL_FECHA = "Fecha de entrega: {fecha}"
PRESUPUESTO_FINAL_TOTAL = "*Total: {total}*"
PRESUPUESTO_FINAL_PAGO_CON_ABONO = (
    # Sin condiciones de pago del saldo: eso no es dato del sistema y no se inventa.
    "Para confirmar su pedido se pide un abono de {abono} (saldo: {saldo}).\n\n"
    "Datos para la transferencia:\n{banco}\n\n"
    "Cuando haga el abono, envíenos el comprobante por este chat.")
PRESUPUESTO_FINAL_PAGO_SIN_ABONO = (
    "Datos para la transferencia:\n{banco}\n\n"
    "Cuando haga el pago, envíenos el comprobante por este chat.")
# Respuestas al dueño en el grupo de revisión.
PRESUPUESTO_GRUPO_ENVIADO = "✅ Enviado al cliente +{telefono}: presupuesto por {total}{pago}"
PRESUPUESTO_GRUPO_ENVIADO_PAGO = " y datos de pago."
PRESUPUESTO_GRUPO_ENVIADO_SIN_PAGO = "."
PRESUPUESTO_GRUPO_SIN_BANCO = ("Falta en la ficha: datos de transferencia (respuesta fija «medios de "
                               "pago»). Al cliente no se le enviaron datos de pago{abono}.")
PRESUPUESTO_GRUPO_SIN_BANCO_ABONO = " ni el abono de {abono}"
PRESUPUESTO_GRUPO_FALTA = ("Falta: {faltan}. Responde citando el borrador, por ejemplo: "
                           "«Despacho $5.000», «Despacho gratis» o «Retiro».")
PRESUPUESTO_GRUPO_FALTA_NOMBRES = {"despacho": "el monto del despacho", "entrega": "retiro o despacho"}
PRESUPUESTO_GRUPO_ANOTADO = "Anotado. {resumen}\nResponde «ok» citando el borrador para enviarlo al cliente."
PRESUPUESTO_GRUPO_RESUMEN = "Total: {total}{abono}{fecha}"
PRESUPUESTO_GRUPO_RESUMEN_ABONO = " · Abono: {abono}"
PRESUPUESTO_GRUPO_RESUMEN_FECHA = " · Entrega: {fecha}"
PRESUPUESTO_GRUPO_COMUNA_DESCONOCIDA = ("No entendí la comuna «{comuna}»: escribe solo el monto («Despacho $5.000») o una comuna de la tabla de despacho. No se envió nada.")
PRESUPUESTO_GRUPO_NO_ENTENDI = ("No entendí: «{texto}». Puedo leer: «ok», «Despacho $5.000», «Despacho "
                                "gratis», «Retiro» y «Fecha 12/12». Cambios de cantidad o precio: "
                                "conversa tú con el cliente; no se envió nada.")
PRESUPUESTO_GRUPO_NO_CUADRA = "No cuadra: {motivo}. No se envió nada al cliente."
PRESUPUESTO_GRUPO_CLIENTE_ESCRIBIO = (
    "⚠️ Hubo mensajes en el chat del cliente después del borrador (último: «{texto}»). Revisa su chat; si igual quieres "
    "enviarle este presupuesto, responde «ok» de nuevo citando el borrador.")
PRESUPUESTO_GRUPO_YA_ENVIADO = "Ese presupuesto ya se envió al cliente; no se envía de nuevo."
PRESUPUESTO_GRUPO_ENVIO_INCIERTO = ("⚠️ El envío anterior de este presupuesto no se confirmó; revisa el "
                                    "chat del cliente y envíalo tú si no le llegó. No se reintenta solo.")
PRESUPUESTO_GRUPO_NO_SE_PUDO = ("⚠️ No se pudo enviar al cliente +{telefono} ({motivo}); revisa su chat "
                                "antes de mandarlo tú. El texto:")
PRESUPUESTO_GRUPO_MANUAL = ("Aprobado. El envío automático está desactivado para este cliente: "
                            "copia este presupuesto al chat del cliente +{telefono}.")
PRESUPUESTO_GRUPO_HAY_NUEVO = "Hay un borrador más nuevo para este cliente: responde ese; este no se envía."
# Comienzos de las respuestas de ZERO en el grupo: whatsapp_web._AGENT_POSTS las ignora para
# que nunca se lean como respuesta del dueño (defensa además de `sent_by_bridge`).
PRESUPUESTO_GRUPO_PREFIJOS = (
    "Anotado. Total:", "No entendí: «", "No entendí la comuna «", "Aprobado. El envío automático",
    "Ese presupuesto ya se envió", "Hay un borrador más nuevo", "Hay varios presupuestos pendientes",
    "✅ Enviado al cliente", "⚠️ No se pudo enviar al cliente", "⚠️ Hubo mensajes en el chat",
    "⚠️ El envío anterior de este presupuesto", "*Presupuesto · ")
# Un despacho sobre este monto se toma como error de tipeo (un cero de más) y no se aplica.
PRESUPUESTO_DESPACHO_MAX_CLP = 500_000
PRESUPUESTO_GRUPO_DESPACHO_ALTO = ("El despacho {monto} supera el máximo de {maximo}: parece un error de "
                                   "tipeo. Escríbelo de nuevo citando el borrador. No se envió nada.")
PRESUPUESTO_GRUPO_VARIOS = ("Hay varios presupuestos pendientes ({n}): responde citando el borrador que "
                            "corresponde. No se envió nada.")

# Texto que lee el cliente de LosetasChile cuando pide una persona o está molesto: el bot
# queda pausado en ese chat y el pedido aparece en la bandeja de atención.
# Un mensaje que el agente no puede leer (audio, sticker, adjunto, tecleo al azar)
# pausa el chat para no contestar a ciegas, pero solo por este plazo: sin él, el
# chat quedaba silenciado para siempre y nadie se enteraba. Pasado el plazo, el
# siguiente mensaje legible del cliente se atiende normal. Los traspasos pedidos por
# el cliente, por enojo, por foto de piscina o desde el dashboard no vencen.
WHATSAPP_UNREADABLE_HANDOFF_HOURS = 2
# En WhatsApp Web la intervención del dueño pausa el chat salvo exclusión expresa.
WHATSAPP_OWNER_PHONE_HANDOFF_EXCLUIDOS = frozenset()
WHATSAPP_OWNER_PHONE_HANDOFF_REASON = "El equipo respondió desde el teléfono"
# Plazo desde que se registra la pausa. Antes no vencía y el agente quedaba fuera de cada chat donde
# alguien escribió alguna vez: el 02-12 había 31 de 31 chats de PoolEdge pausados.
# 0 o None = sin vencimiento (comportamiento anterior). Solo aplica a este motivo: las
# pausas pedidas por el cliente, por enojo o tomadas desde el dashboard no cambian.
WHATSAPP_OWNER_PHONE_HANDOFF_HOURS = 12


def owner_phone_handoff_enabled(client_id: str) -> bool:
    return bool(client_id) and client_id not in WHATSAPP_OWNER_PHONE_HANDOFF_EXCLUIDOS


# Al pasar el agente de manual a automático, cada chat con actividad desde que quedó en
# manual (y al menos en los últimos N días) queda pausado sin vencimiento: su historial no
# trae lo que el equipo respondió desde el teléfono. Se libera uno por uno desde Atención.
WHATSAPP_ACTIVATION_PAUSE_DAYS = 7
WHATSAPP_ACTIVATION_PAUSE_REASON = "Atendido mientras el agente estaba en manual"
# Texto de Diego (2026-11-11) para quien pide una persona, reclama o insulta.
WHATSAPP_HUMAN_REQUEST_ACK = "Le paso su mensaje a Diego, le responde él por aquí."
# Por cliente; el resto usa WHATSAPP_HUMAN_REQUEST_ACK_GENERICO (derivación, 2026-12-19).
WHATSAPP_HUMAN_REQUEST_ACK_POR_CLIENTE = {"zeroai": WHATSAPP_HUMAN_REQUEST_ACK}
# Respuesta al cliente que cierra o rechaza («gracias, luego consulto», «no quiero nada»).
WHATSAPP_CLOSING_REPLY = "Perfecto. Cuando quiera, retomamos por este chat."
# Despacho consultado con un pedido de pastelones ya en revisión: el equipo lo cotiza
# junto con el presupuesto, sin reabrir el menú de entrega.
LOSETASCHILE_PAVER_REVIEW_SHIPPING_REPLY = (
    "El despacho de su pedido lo está cotizando el equipo junto con el presupuesto; "
    "le escribimos por este chat.")
# PoolEdge trata al cliente de «usted» desde el 2026-11-11 (Diego). Los turnos ya
# guardados en «tú» se leen con su texto nuevo: así los menús y preguntas abiertos en
# chats viejos se siguen reconociendo. Más largo primero; se reemplaza texto exacto.
LOSETASCHILE_LEGACY_TU_TEXTS = (
    ("¿Qué producto estás buscando?", "¿Qué producto está buscando?"),
    ("¿Qué color prefieres?", "¿Qué color prefiere?"),
    ("¿Cómo prefieres recibir tu pedido?", "¿Cómo prefiere recibir su pedido?"),
    ("¿Qué modelo de borde te interesó más?", "¿Qué modelo de borde le interesó más?"),
    ("¿Cuántos m² necesitas cubrir con pastelones?",
     "¿Cuántos m² necesita cubrir con pastelones?"),
    ("¿Qué pastelón del catálogo te interesó más?",
     "¿Qué pastelón del catálogo le interesó más?"),
    (" está en revisión del equipo; te escribimos por este chat.",
     " está en revisión del equipo; le escribimos por este chat."),
    ("Tu presupuesto de ", "Su presupuesto de "),
    ("Responde con el número o el nombre.", "Responda con el número o el nombre."),
    ("Para seguir con tu pedido:", "Para seguir con su pedido:"),
    ("medidas de tu piscina", "medidas de su piscina"),
    ("Te comparto la gama de colores", "Le comparto la gama de colores"),
    ("Recibí tu mensaje. Necesito revisar tu consulta antes de responderte bien; "
     "quedó pendiente en este chat.",
     "Recibí su mensaje. Necesito revisar su consulta antes de responderle bien; "
     "quedó pendiente en este chat."),
    ("Gracias por escribir. Voy a revisar tu consulta con cuidado y te respondo por "
     "este mismo chat.",
     "Gracias por escribir. Voy a revisar su consulta con cuidado y le respondo por "
     "este mismo chat."),
    ("Recibí tu consulta y la voy a revisar para responderte bien; la respuesta te "
     "llega por este chat.",
     "Recibí su consulta y la voy a revisar para responderle bien; la respuesta le "
     "llega por este chat."),
    ("Perfecto. Cuando quieras, retomamos por este chat.",
     "Perfecto. Cuando quiera, retomamos por este chat."),
)
# Precios de lista de pastelones por medida y del durmiente (ids de `pricing`).
LOSETASCHILE_PRICE_ID_PASTELON_50 = "pastelones-50x50"
LOSETASCHILE_PRICE_ID_DURMIENTE = "durmiente-16x40"

# Cálculo de bordes (zero/losetas_calculo.py), portado del cotizador del dueño
# (cotizador-losetas.pages.dev, lista «diego» del 02-12-2026). Los precios viven en la
# lista del almacén: aquí solo ids, medidas y reglas. Un id sin precio en la lista hace
# que el presupuesto no se genere y el chat se derive.
LOSETASCHILE_PRICE_ID_EXTENSION = "extension-borde-piscina"   # = Terraza 50x50 del cotizador
LOSETASCHILE_PRICE_ID_CURVA = "borde-ballena-curvo-23x40"
LOSETASCHILE_PRICE_ID_CONTRAESQUINA = "contraesquina-borde-ballena"
LOSETASCHILE_TILE_M = "0.5"           # loseta de extensión 50x50
LOSETASCHILE_CURVE_PIECE_M = "0.23"   # largo útil de la curva ballena 23x40
# Por modelo: id del borde, id de la esquina, largo útil, ancho hacia afuera y si sigue
# curvas (solo el ballena 50x40 lleva curvas y contraesquinas; los de 50x50 se cotizan
# como el recto).
LOSETASCHILE_BORDER_MODELS = {
    "Borde recto con nariz 50x50": {
        "nombre": "Recto", "borde": "borde-recto-nariz-50x50",
        "esquina": "esquina-piscina-50x50", "largo_util_m": "0.5", "ancho_m": "0.5",
        "sigue_curvas": False},
    "Borde ballena 50x40": {
        "nombre": "Ballena 50x40", "borde": "borde-ballena-50x40",
        "esquina": "esquina-borde-ballena-50x40", "largo_util_m": "0.5", "ancho_m": "0.4",
        "sigue_curvas": True},
    "Borde ballena nariz 50x50": {
        "nombre": "Ballena 50x50", "borde": "borde-ballena-nariz-50x50",
        "esquina": "esquina-ballena-nariz-50x50", "largo_util_m": "0.5", "ancho_m": "0.5",
        "sigue_curvas": False},
}
# Romana (regla comercial del dueño): ballena lleva 2 contraesquinas; recto y ballena
# 50x50, 2 bordes extra y 4 terrazas en las esquinas. Riñón: 4 bordes extra.
LOSETASCHILE_ROMAN_CONTRAESQUINAS = 2
LOSETASCHILE_ROMAN_EXTRA_BORDERS = 2
LOSETASCHILE_ROMAN_CORNER_TERRACES = 4
LOSETASCHILE_KIDNEY_EXTRA_BORDERS = 4
# Aprovechamiento de cortes de la extensión: (ancho máximo de la franja en cm, franjas
# por loseta). Franjas más anchas que el último límite no se juntan.
LOSETASCHILE_CUT_REUSE_RULES = ((10, 3), (25, 2))
# Despacho calculado por km (fórmula del cotizador del dueño): ida y vuelta, diésel según
# rendimiento, chofer según zona y peajes. Los km los escribe Diego en el grupo de revisión
# («despacho 25 km», «despacho 60 km fuera peajes 15000»); el código muestra el desglose
# y no envía nada hasta que él confirme el monto.
# Zona de despacho propio (Diego, 2026-12-19): «al norte hasta Catapilco y al sur
# hasta la ciudad de Talca o alrededores». Fuera de esa franja se cotiza por empresa
# de transporte: el presupuesto se pregunta primero en el grupo «Losetas Diego»
# (la fábrica responde cuánto sale el flete) y, con la respuesta, va al grupo de
# revisión. Coordenadas de los enlaces de Maps que dio Diego.
LOSETASCHILE_OWN_DISPATCH_NORTH_LAT = -32.5745   # Catapilco, Zapallar
LOSETASCHILE_OWN_DISPATCH_SOUTH_LAT = -35.4232   # Talca
LOSETASCHILE_OWN_DISPATCH_NORTH_MARGIN_KM = 0    # «hasta Catapilco»
LOSETASCHILE_OWN_DISPATCH_SOUTH_MARGIN_KM = 15   # «Talca o alrededores»
# Grupo de WhatsApp «Losetas Diego», donde la fábrica responde flete y fechas. No es
# secreto: es el id del grupo en la cuenta del puente.
LOSETASCHILE_FACTORY_GROUP_ID = "120363422290512708@g.us"
LOSETASCHILE_TRANSPORT_QUESTION = "¿Cuánto saldría el despacho por empresa de transporte a {destino}?"
LOSETASCHILE_TRANSPORT_PENDING_LINE = "Costo de envío: pendiente de confirmación del equipo."
LOSETASCHILE_TRANSPORT_ANSWER_LINE = "Costo de envío por empresa de transporte (Losetas Diego): «{respuesta}»"
# Lugares fuera de la franja que el cliente escribe como ciudad, comuna o región. Solo
# hacen falta los de afuera: un lugar de adentro o desconocido sigue el flujo de siempre
# (borrador directo a revisión). Sin «Retiro» (es también «Retiro en fábrica»).
LOSETASCHILE_TRANSPORT_PLACES = (
    # Norte de Catapilco
    "Papudo", "La Ligua", "Cabildo", "Petorca", "Los Vilos", "Illapel", "Salamanca",
    "Canela", "Combarbalá", "Ovalle", "Monte Patria", "La Serena", "Coquimbo", "Vicuña",
    "Andacollo", "Vallenar", "Huasco", "Copiapó", "Caldera", "Chañaral", "Diego de Almagro",
    "Taltal", "Antofagasta", "Mejillones", "Calama", "Tocopilla", "San Pedro de Atacama",
    "Iquique", "Alto Hospicio", "Pozo Almonte", "Arica",
    # Sur de Talca
    "Linares", "Yerbas Buenas", "Colbún", "Longaví", "Parral", "Cauquenes", "Chanco",
    "Pelluhue", "San Javier", "Villa Alegre", "Empedrado",
    "Chillán", "Chillán Viejo", "San Carlos", "Bulnes", "Quirihue", "Coelemu", "Yungay",
    "Concepción", "Talcahuano", "Hualpén", "San Pedro de la Paz", "Chiguayante", "Coronel",
    "Lota", "Tomé", "Penco", "Los Ángeles", "Lebu", "Cañete", "Arauco", "Curanilahue",
    "Mulchén", "Nacimiento", "Angol", "Victoria", "Temuco", "Padre Las Casas", "Villarrica",
    "Pucón", "Valdivia", "La Unión", "Osorno", "Puerto Montt", "Puerto Varas", "Castro",
    "Ancud", "Coyhaique", "Punta Arenas", "Puerto Natales",
    # Regiones completas fuera de la franja
    "Ñuble", "Biobío", "Bío Bío", "Araucanía", "Los Ríos", "Los Lagos", "Aysén",
    "Magallanes", "Atacama", "Tarapacá",
)
# Fecha del día (Diego, 2026-12-19; forma cambiada el 2026-12-21). No hay pregunta suelta
# a una hora fija: «aprovecha para disimularlo en el primer presupuesto que tengas; lo
# mandas y le preguntas fecha para este, así no se molestan por la misma pregunta todos
# los días». El primer presupuesto del día va a «Losetas Diego» con esta pregunta; la
# respuesta (texto citando ese mensaje) vale para todos los presupuestos de ese día.
LOSETASCHILE_DAILY_DATE_QUESTION = "¿Para cuándo estamos dando fecha para este?"
# Con empresa de transporte va en la misma línea que la pregunta del flete.
LOSETASCHILE_DAILY_DATE_QUESTION_TRANSPORT = "¿Y para cuándo estamos dando fecha?"
LOSETASCHILE_DAILY_DATE_PENDING_LINE = "Fecha de entrega: pendiente de confirmación del equipo."
LOSETASCHILE_DAILY_DATE_LINE = "Fecha de entrega (Losetas Diego, hoy): «{respuesta}»"
LOSETASCHILE_DAILY_DATE_HINT_PICKUP = ("La fecha ya está tomada de Losetas Diego: responde «ok» para enviarlo. "
                                       "Para cambiarla, escribe «Fecha: …».")
LOSETASCHILE_DAILY_DATE_HINT = ("La fecha ya está tomada de Losetas Diego: basta responder el despacho. "
                                "Para cambiarla, escribe «Fecha: …».")
LOSETASCHILE_DISPATCH = {"km_por_litro": 7, "diesel_clp_litro": 1510, "peajes_clp": 10000,
                         "chofer_dentro_clp": 20000, "chofer_fuera_clp": 40000}
# Descuento manual: solo si Diego lo escribe en el grupo («descuento 5%»). Se aplica a
# bordes, esquinas, contraesquinas, curvas y extensiones, como el cotizador; nunca solo.
LOSETASCHILE_DISCOUNT_MAX_PCT = 30

# PoolEdge (id `losetaschile`; "pooledge" nunca fue un cliente real) requiere dirección completa y despacho revisado por una persona antes
# de emitir un total final (ficha confirmada el 2026-09-29). El cotizador genérico
# solo suma productos e IVA; no debe enviar ese subtotal como presupuesto final.
# Modos de cotización: "precios" (dice el precio unitario del catálogo; no calcula totales ni
# presupuestos: esos siguen el flujo del cliente o van a una persona), "manual" (no entrega
# montos) y "automatic" (cantidad × precio + impuesto).
# Historia: el 08-12 Diego fijó "manual" para un cliente sin perfil guardado (antes el motor
# asumía "automatic" mientras el dashboard mostraba "manual"). El 2026-12-19 lo cambió:
# «el agente puede decir el precio de los productos de los catálogos»; por eso el default
# pasa a "precios". Un perfil con `quote_mode` guardado no cambia. Las empresas de
# QUOTE_REVIEW_REQUIRED_CLIENT_IDS (PoolEdge) siguen sin precio suelto: entregan la
# cotización completa con revisión. El modo de RESPUESTA no cambia: el número de ZeroAI no
# tiene perfil guardado y dejaría de contestar.
QUOTE_MODE_DEFAULT = "precios"
# Excepciones al default por cliente (sin perfil guardado). El agente propio de ZeroAI
# (`zeroai`) no entrega montos: su ficha (docs/ficha-zeroai.md) prohíbe dar cifras por
# WhatsApp, y cambiarlo requiere autorización de Diego. Un perfil explícito manda.
QUOTE_MODE_POR_CLIENTE = {"zeroai": "manual"}
QUOTE_REVIEW_REQUIRED_CLIENT_IDS = frozenset({"losetaschile"})

# Nombre que el dashboard muestra para un cliente cuando no coincide con su id.
# Solo es un rótulo: el id (`losetaschile`) sigue siendo la llave de los datos,
# del CRM y de la configuración.
CLIENT_DISPLAY_NAMES = {"zeroai": "ASXUM", "losetaschile": "Pooledge"}

# Pedidos del agente de WhatsApp que el equipo manda a mano al backlog de Linear.
# La key va en LINEAR_API_KEY (env), nunca aquí. Un pedido va como "Feature".
LINEAR_API_URL = "https://api.linear.app/graphql"
LINEAR_TEAM_KEY = "ZER"
LINEAR_LABEL_PEDIDO = "Feature"
LINEAR_TIMEOUT_SECONDS = 15
LINEAR_TITLE_MAX_CHARS = 120

# Credenciales globales del dashboard. Las credenciales propias de cada negocio
# se gestionan con zero.client_integrations y requieren un client_id.
LLAVES_CONFIGURABLES = {
    "ANTHROPIC_API_KEY": {
        "etiqueta": "Anthropic", "ayuda": "Acceso al motor Claude.",
        "prefijo": "sk-ant-", "prueba": "https://api.anthropic.com/v1/models",
    },
    "LINEAR_API_KEY": {
        "etiqueta": "Linear", "ayuda": "Crea pedidos en el equipo de Linear.",
        "prefijo": "lin_api_", "prueba": LINEAR_API_URL,
    },
    "OPENROUTER_API_KEY": {
        "etiqueta": "OpenRouter", "ayuda": "Acceso a los modelos de OpenRouter.",
        "prefijo": "sk-or-", "prueba": "https://openrouter.ai/api/v1/key",
    },
    "NVIDIA_API_KEY": {
        "etiqueta": "NVIDIA", "ayuda": "Acceso al catálogo de modelos de NVIDIA.",
        "prefijo": "nvapi-", "prueba": "https://integrate.api.nvidia.com/v1/models",
    },
    "GROQ_API_KEY": {
        "etiqueta": "Groq", "ayuda": "Acceso al motor de respaldo de WhatsApp.",
        "prefijo": "gsk_", "prueba": "https://api.groq.com/openai/v1/models",
    },
    "ELEVENLABS_API_KEY": {
        "etiqueta": "ElevenLabs", "ayuda": "Acceso al servicio de voz de ElevenLabs.",
        "prueba": "https://api.elevenlabs.io/v1/user",
    },
    "SUPABASE_KEY": {
        "etiqueta": "Supabase", "ayuda": "Llave de servicio del proyecto de datos de la agencia.",
    },
    "WHATSAPP_VERIFY_TOKEN": {
        "etiqueta": "Verificación de WhatsApp", "ayuda": "Token del webhook global de Meta.",
    },
    "WHATSAPP_APP_SECRET": {
        "etiqueta": "Secreto de WhatsApp", "ayuda": "Verifica la firma del webhook global de Meta.",
    },
    "AUTH_PASSWORD": {
        "etiqueta": "Contraseña de agencia", "ayuda": "Credencial del acceso heredado de la agencia.",
    },
}


# Datos personales que se enmascaran antes de mandar texto a Linear (servicio externo).
# Teléfono = 8+ dígitos con +, espacios, guiones o paréntesis (no atrapa "120 m2" ni "$1.250.000").
LINEAR_PII_MASK = "[dato oculto]"
LINEAR_PII_PATTERNS = (
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b",
    r"(?<![\w.$])\+?\(?\d(?:[\s\-()]*\d){7,}",
)

# "Demanda real" de un hueco = clientes distintos que lo pidieron. Se recuerdan
# los más recientes hasta este tope; el contador n_clientes nunca baja.
GAP_MAX_CLIENTES_RECORDADOS = 500

# Lo que NO es una pregunta sin respuesta: saludos y cortesías sueltas, y fragmentos
# sin ninguna palabra («7», «6x3»). El 15-12 eran la mayoría de los 75 huecos de
# losetaschile. Solo aplica a tipo «pregunta»: un pedido corto sigue registrándose.
GAP_PALABRAS_DE_CORTESIA = frozenset({
    "hola", "ola", "buena", "bueno", "buen", "dia", "tarde", "noche", "gracia", "mucha",
    "muchisima", "ok", "oki", "okey", "vale", "listo", "perfecto", "si", "no", "saludo",
    "chao", "adio", "que", "tal", "como", "esta", "estan", "hey", "holi", "wena", "weno",
    "genial", "excelente", "de", "nada", "igualmente", "porfa", "por", "favor", "ya",
})
GAP_MIN_LETRAS_PALABRA = 3

# Segunda capa (2026-12-22). Todo se compara con el texto normalizado de `_gap_key` (sin
# tildes ni signos, sin la «s» final) y tiene que calzar COMPLETO: una sola palabra fuera
# de estas listas y el mensaje se registra. Ante la duda, se registra.
GAP_SALUDOS = frozenset({"hola", "ola", "holi", "hey", "buena", "bueno", "buen", "dia", "tarde",
                         "noche", "saludo", "gracia", "mucha", "porfa", "por", "favor"})
# «Quiero más información», sin decir de qué.
GAP_INTENCION_GENERICA = (
    r"(?:(?:(?:quiero|queria|quisiera|necesito|deseo|busco|(?:me )?gustaria)"
    r"(?: (?:conseguir|obtener|recibir|tener|saber|pedir|solicitar))?|me interesa|me da|me das|"
    r"(?:me )?(?:puede|podria|pueden|podrian)(?: por favor)? (?:dar|darme|enviar|enviarme|mandar)) )?"
    r"(?:mas )?(?:informacion|info|detalle)(?: (?:sobre|de|acerca de) (?:esto|eso))?")
# Señal de que los números son una medida y no una fecha, un teléfono o una cantidad.
GAP_MEDIDA = (r"\d\s*(?:metros?|mts?|cm|m)?\s*(?:x|×|\*|por)\s*\d"
              r"|\d\s*(?:metros?|mts?|m2|m²|cm|m)\b")
# Las frases de la segunda capa son cortas; un mensaje largo siempre se registra.
GAP_MAX_CARACTERES_FILTRABLES = 120
# Una medida escrita con palabras: «mi piscina mide 8x4,50», «Hola, 10 x 4 metros».
GAP_PALABRAS_DE_MEDIDA = frozenset({
    "x", "por", "de", "la", "las", "el", "es", "son", "mi", "una", "un", "para", "y", "piscina",
    "mide", "medida", "largo", "ancho", "metro", "mt", "mts", "m", "m2", "cm", "centimetro",
    "app", "aprox", "aproximado", "aproximadamente",
})
# Lo que rodea a una respuesta: «Respondí que era rectangular».
GAP_PALABRAS_DE_RESPUESTA = frozenset({
    "respondi", "dije", "que", "era", "es", "son", "seria", "la", "las", "el", "lo", "los", "una",
    "un", "de", "del", "mi", "para", "en", "con", "y",
})
# Con cualquiera de estas la segunda capa no filtra nunca: pregunta sin signo, negación,
# reclamo o alguien que pide hablar con una persona.
GAP_SIEMPRE_SE_REGISTRA = frozenset({
    "cuanto", "cuanta", "cuando", "donde", "cual", "cuale", "como", "quien", "porque", "precio",
    "valor", "costo", "cuesta", "no", "nunca", "nadie", "tampoco", "sin", "ya", "todavia", "aun",
    "sigo", "esperando", "reclamo", "queja", "problema", "error", "mal", "mala", "malo", "roto",
    "rota", "garantia", "devolucion", "devolver", "cancelar", "anular", "cambiar", "cambio",
    "persona", "humano", "alguien", "asesor", "asesora", "ejecutivo", "ejecutiva", "vendedor",
    "vendedora", "encargado", "encargada", "dueno", "duena", "jefe", "jefa", "gerente",
    "supervisor", "supervisora", "superior", "hablar", "conversar", "contactar", "llamar",
    "llamada", "llamen", "llame", "llamame", "llamenme", "atienda", "atiendan", "atencion",
    "quebrado", "quebrada", "trizado", "trizada", "danado", "danada", "dano", "defecto",
    "incompleto", "incompleta", "falta", "faltan", "falto", "faltaron", "atraso", "atrasado",
    "atrasada", "pendiente", "sigue", "reembolso", "cobro", "urgente", "llego", "llegaron",
    "2x1",   # más probable una promoción que una medida
})

# Tarifa provisional confirmada por Diego el 2026-10-08. La distancia debe ser
# por ruta y estar verificada antes de incluir un importe de flete.
LOSETASCHILE_FLETE_ORIGIN = "Los Granados 029, La Pintana"
LOSETASCHILE_FLETE_CLP_PER_KM = 2000
# Pastelones: modelo del menú -> id del ítem de `pricing` que lo respalda (el puente
# usa el mismo id en el catálogo). Un modelo ofrecido sin precio respaldado debe estar
# en PENDING; tests/test_paver_order_review.py falla si no está en uno de los dos.
LOSETASCHILE_PAVER_PRICE_ID = "pastelones-40x40"
LOSETASCHILE_PAVER_PRICE_IDS = {
    "Laja española": LOSETASCHILE_PAVER_PRICE_ID,
    "Ladrillo cruzado": LOSETASCHILE_PAVER_PRICE_ID,
    "Sol": LOSETASCHILE_PAVER_PRICE_ID,
    "Sol rústico": LOSETASCHILE_PAVER_PRICE_ID,
    # Diego, 2026-11-08: «los gregorianos valen lo mismo que todos los 40x40».
    "Gregoriano": LOSETASCHILE_PAVER_PRICE_ID,
    # Diego, 2026-11-09: el resto del catálogo PDF, menos Octágono.
    "Adoquín": LOSETASCHILE_PAVER_PRICE_ID,
    "Flor de lis": LOSETASCHILE_PAVER_PRICE_ID,
    "Corrugado 50×50": "pastelones-50x50",
    # Hoja PRECIOS PRODUCTOS (2026-11-22): el liso vale $2.800 y el corrugado $2.600.
    "Liso 50×50": "pastelon-liso-50x50",
    "Deck madera 50×50": "deck-madera-50x50",
    # Mismo producto que la extensión de borde (Diego, 2026-11-09).
    "Extensión piscina 50×50": "extension-borde-piscina",
}
# Modelos ofrecidos cuyo precio (y tamaño) Diego aún no confirma: el borrador dice
# «precio pendiente». Sacar un modelo de aquí solo cuando Diego lo confirme.
LOSETASCHILE_PAVER_PRICE_PENDING: frozenset = frozenset()
# Rendimiento por medida (Diego, 2026-11-09): «en 1 m2 caben 6 pastelones de 40x40 y
# 4 pastelones de 50x50». Piezas = m² × rendimiento, redondeado hacia arriba; sin merma.
LOSETASCHILE_PAVER_PIECES_PER_M2 = {
    LOSETASCHILE_PAVER_PRICE_ID: 6,
    LOSETASCHILE_PRICE_ID_PASTELON_50: 4,
    "deck-madera-50x50": 4,
    "extension-borde-piscina": 4,
}
# Medida de pieza de cada id de pastelón, para responder «¿cuánto vale el X?».
LOSETASCHILE_PAVER_PIECE_SIZES = {
    LOSETASCHILE_PAVER_PRICE_ID: "40x40",
    LOSETASCHILE_PRICE_ID_PASTELON_50: "50x50",
    "deck-madera-50x50": "50x50",
    "extension-borde-piscina": "50x50",
}
# Video de colores (Diego, 2026-12-19): «lo hace más profesional». Cuando el agente
# envía la imagen de la gama, antes manda este video vertical (7 s, render de Blender)
# del borde en cada color. Es complementario: si el video falla, la imagen con la
# pregunta sale igual. Archivo en frontend/public/catalog/losetaschile/.
LOSETASCHILE_COLOR_VIDEO = "colores-borde-vertical.mp4"
LOSETASCHILE_COLOR_VIDEO_CAPTION = "Así se ven los colores del borde de piscina."
LOSETASCHILE_COLOR_VIDEO_WITH_IMAGES = frozenset({"gama-bordes-piscina.jpeg"})
# Catálogos PDF de diseño (frontend/public/catalog/losetaschile/) con los precios
# impresos en cada uno. Se envía el PDF solo si TODOS coinciden con la lista vigente;
# si alguno difiere o falta, se envía el catálogo generado con los precios de la lista.
# Versión del 2026-11-21 (bordes 11 págs., pastelones 16 págs.). Si cambias el PDF,
# vuelve a leer sus precios y actualiza esta tabla.
LOSETASCHILE_CATALOG_PDF_PRICES = {
    "bordes": {
        "borde-ballena-50x40": 5500,
        "borde-recto-nariz-50x50": 6000,
        "extension-borde-piscina": 3800,
        "esquina-piscina-50x50": 3600,
    },
    "pastelones": {
        LOSETASCHILE_PAVER_PRICE_ID: 1600,
        LOSETASCHILE_PRICE_ID_PASTELON_50: 2600,
        "pastelon-liso-50x50": 2600,
        "deck-madera-50x50": 3800,
        "extension-borde-piscina": 3800,
    },
}
# Diferencias aceptadas por Diego (2026-12-03): el PDF imprime estos precios, la lista
# cobra otros y el PDF de diseño se envía igual. Solo se omiten estos ids del resguardo;
# cualquier otro precio impreso que no coincida sigue enviando el catálogo generado.
LOSETASCHILE_CATALOG_PDF_ACCEPTED_DIFFS = frozenset({
    "esquina-piscina-50x50",   # PDF $3.600, lista $3.800
    "pastelon-liso-50x50",     # PDF $2.600, lista $2.800
})
# Cuánto dura el estado «pedido de pastelones en revisión» desde el turno que lo informó:
# pasado ese plazo el chat vuelve al flujo normal.
LOSETASCHILE_PAVER_REVIEW_STATE_HOURS = 72
# A model reply that greets («Buenas noches Juan.») is trimmed if the agent wrote within this window.
LOSETASCHILE_CHAT_OPEN_HOURS = 12
# Abono que se pide para confirmar un pedido de LosetasChile (el resto va contra
# entrega). Lo usa el presupuesto final que se publica en el grupo de revisión.
LOSETASCHILE_DEPOSIT_CLP = 10000

# --- Planilla de ventas de PoolEdge (zero/pooledge_excel.py) -------------------
# Comisión de Diego sobre la VENTA NETA (el IVA no existe en esta planilla).
POOLEDGE_COMMISSION_RATE = 0.10
# Diego, 2026-11-22: cuando responde el borrador en el grupo con la fecha y el despacho
# (o la fecha de retiro), el presupuesto final y los datos de abono se le envían al cliente.
# Su respuesta es la revisión humana; sin ella no sale nada. False = se publican en el grupo.
LOSETASCHILE_AUTO_SEND_REVIEWED_BUDGET = True

# Defaults de presupuestos para un negocio nuevo. El dueño define su política en onboarding.
PRESUPUESTOS_ACTIVOS = False
PRECIOS_CON_IVA = True
DESPACHO_POR_COMUNA = {}
DESPACHO_GRATIS_DESDE_CLP = 0
COMPRA_MINIMA_CLP = 0
ABONO_CLP = 0
FLETE_CLP_POR_KM = 0

# Cada registro referencia la constante por nombre para que se resuelva al leer la regla.
REGLAS_CLIENTE_DEFAULT = {
    "presupuestos_activos": "PRESUPUESTOS_ACTIVOS",
    "precios_con_iva": "PRECIOS_CON_IVA",
    "despacho_por_comuna": "DESPACHO_POR_COMUNA",
    "despacho_gratis_desde_clp": "DESPACHO_GRATIS_DESDE_CLP",
    "compra_minima_clp": "COMPRA_MINIMA_CLP",
    "flete_clp_por_km": "FLETE_CLP_POR_KM",
    "abono_clp": "ABONO_CLP",
    "piezas_por_m2": "LOSETASCHILE_PAVER_PIECES_PER_M2",
    "tamanos_pieza": "LOSETASCHILE_PAVER_PIECE_SIZES",
    "horas_estado_revision": "LOSETASCHILE_PAVER_REVIEW_STATE_HOURS",
    "horas_chat_abierto": "LOSETASCHILE_CHAT_OPEN_HOURS",
    "auto_envio_presupuesto_revisado": "LOSETASCHILE_AUTO_SEND_REVIEWED_BUDGET",
}
REGLAS_CLIENTE_PROPIAS = {
    "losetaschile": {
        "flete_clp_por_km": "LOSETASCHILE_FLETE_CLP_PER_KM",
        "abono_clp": "LOSETASCHILE_DEPOSIT_CLP",
    },
}
REGLAS_CLIENTE_ADMITEN_CERO = frozenset({
    "abono_clp", "flete_clp_por_km", "despacho_gratis_desde_clp", "compra_minima_clp",
})
REGLAS_PRESUPUESTO_GENERICAS = (
    "presupuestos_activos", "precios_con_iva", "despacho_por_comuna",
    "despacho_gratis_desde_clp", "compra_minima_clp", "abono_clp", "flete_clp_por_km",
    "auto_envio_presupuesto_revisado",
)
REGLAS_FLUJO_A_MEDIDA = (
    "flete_clp_por_km", "abono_clp", "piezas_por_m2", "tamanos_pieza",
    "horas_estado_revision", "horas_chat_abierto", "auto_envio_presupuesto_revisado",
)
# Clientes con flujo a medida.
REGLAS_CLIENTES_CON_FLUJO = frozenset({"losetaschile"})
# Cómo se muestra cada regla en la pantalla de onboarding: nombre → (etiqueta, ayuda corta).
REGLAS_CLIENTE_ETIQUETAS = {
    "presupuestos_activos": ("Presupuestos con revisión del dueño",
                             "El dueño debe revisar cada presupuesto antes de enviarlo al cliente."),
    "precios_con_iva": ("Precios del catálogo con IVA incluido",
                        "Actívalo si los precios del catálogo ya incluyen el IVA."),
    "despacho_por_comuna": ("Despacho por comuna (CLP)",
                            "Ingresa un monto entero positivo por comuna. Deja la tabla vacía "
                            "para confirmar el despacho con el dueño."),
    "despacho_gratis_desde_clp": ("Despacho gratis desde (CLP)",
                                  "Monto de compra desde el que el despacho es gratis. Usa 0 para desactivarlo."),
    "compra_minima_clp": ("Compra mínima (CLP)", "Monto mínimo del pedido. Usa 0 si no hay mínimo."),
    "flete_clp_por_km": ("Flete por km (CLP)", "Tarifa por kilómetro si el flujo usa distancias. Usa 0 sin tarifa."),
    "abono_clp": ("Abono (CLP)", "Monto que se pide para reservar un pedido; 0 si no hay abono."),
    "piezas_por_m2": ("Piezas por m²", "Cuántas piezas entran en un metro cuadrado, por tipo de producto."),
    "tamanos_pieza": ("Tamaños de pieza", "Medida de cada pieza, por tipo de producto."),
    "horas_estado_revision": ("Horas de un presupuesto en revisión",
                              "Cuánto tiempo se mantiene el estado de revisión de un presupuesto."),
    "horas_chat_abierto": ("Horas de chat abierto", "Cuánto tiempo se considera abierta una conversación."),
    "auto_envio_presupuesto_revisado": ("Enviar solo el presupuesto revisado",
                                        "Si está activo, un presupuesto aprobado se envía al cliente sin otro paso."),
}
# Cuántos borradores de revisión (por cliente) se recuerdan para leer la respuesta
# del dueño que los cita.
REVIEW_DRAFTS_KEPT = 50
# Una fecha de entrega sin año que cae hasta este número de días antes de hoy es un
# error del dueño; más atrás se entiende como del año siguiente.
REVIEW_DATE_ROLLOVER_DAYS = 60
# Un monto de despacho menor a esto se considera mal leído (p.ej. «2 viajes»).
REVIEW_MIN_SHIPPING_CLP = 1000
# Enlace copiado por Diego del catálogo de WhatsApp Business el 2026-10-08.
# Cómo se ofrecen las opciones del flujo de LosetasChile (producto, color, entrega):
#   "conversational" → pregunta natural; el cliente responde con sus palabras.
#   "poll"     → encuesta de WhatsApp Web.
# Verificado el 2026-10-16: el número está en la Cloud API en coexistencia y
# Meta entrega el voto de encuesta como `unsupported` (131051); nunca llega al
# puente. Las encuestas quedan inservibles hasta pasar a botones oficiales.
LOSETASCHILE_CHOICE_STYLE = "conversational"

# Temas en que el agente de LosetasChile NO improvisa. Si el cliente pregunta por
# uno y la ficha no trae ninguna de sus palabras de respaldo, la consulta pasa al
# módulo de Atención (el cliente recibe «necesito revisar tu consulta») en vez de
# que el modelo invente. Verificado el 2026-10-25: «¿hacen boleta o factura?»
# salía con un «Sí, podemos emitir…» inventado y sin dejar caso.
# tema → (palabras de la pregunta, palabras que la ficha debe traer)
# Las formas de «pagar» y «cómo cancelo» (pagar, en Chile). Cuentan como pregunta por
# la forma de pago salvo que el mensaje pida precio o cancele un pedido: «¿cuánto
# pago por 20 m2?» y «quiero cancelar el pedido» no llevan datos de transferencia.
LOSETASCHILE_PAGO_GENERICO = ("pago", "pagos", "paga", "pagan", "pagar", "pagamos", "pagarles",
                              "pagarle", "pague", "paguen", "pagaria",
                              # «cancelar» solo también es anular («cancelar la visita»):
                              # cuenta únicamente cuando pregunta cómo.
                              "como cancelo", "como lo cancelo", "como les cancelo",
                              "como se cancela", "como puedo cancelar", "cancelarles")
LOSETASCHILE_TEMAS_SIN_INVENTAR = {
    "boleta o factura": (("boleta", "factura"), ("boleta", "factura")),
    "garantía": (("garantia",), ("garantia",)),
    "devoluciones": (("devolucion", "devoluciones", "devolver", "reembolso"),
                     ("devolucion", "reembolso")),
    # Si la ficha trae «## Respuestas fijas» con un «### <tema>», ese texto se
    # envía tal cual (zero/attention.py::fixed_answer). Tarjeta va antes que
    # medios de pago: «¿cómo pago con tarjeta?» recibe el link del abono con
    # tarjeta, y cualquier otra pregunta de pago (efectivo incluido) recibe la
    # transferencia. Así lo pidió Diego el 2026-10-26.
    "tarjeta": (("tarjeta", "tarjetas", "tarj", "targeta", "targetas", "trajeta", "tajeta",
                 "trageta", "tragetas", "maquinita",
                 "webpay", "cuotas", "debito", "credito", "redcompra", "mercado pago",
                 "mercadopago", "visa", "mastercard", "prepago", "mach"),
                ("tarjeta", "webpay", "mercado pago")),
    # Los clientes no preguntan «¿cuáles son los medios de pago?»: dicen «cómo les
    # pago», «a qué cuenta deposito», «cómo lo cancelo» (pagar, en Chile). Las
    # faltas de ortografía las cubre el mecanismo (orchestrator::_fix_topic_typos).
    "medios de pago": (("transferencia", "transferir", "transfiero", "transfieren",
                        "transferirles", "transfiere", "tranferencia", "trasferencia",
                        "abono", "abonar", "abonan", "abonamos", "abonarles", "deposito",
                        "depositar", "deposite", "depositan", "depositarles", "efectivo",
                        "efectivos", "efectibo", "medio de pago", "medios de pago",
                        "forma de pago", "formas de pago", "contra entrega", "la cuenta",
                        "que cuenta", "numero de cuenta", "datos bancarios")
                       + LOSETASCHILE_PAGO_GENERICO,
                       ("transferencia",)),
    "horario": (("horario", "a que hora", "abren", "cierran"), ("horario",)),
    "plazos de entrega": (("demora", "demoran", "tarda", "tardan", "cuantos dias",
                           "plazo", "plazos"),
                          # «plazo» solo no basta: la ficha lo nombra para prohibirlo
                          # («No afirmar stock, plazo…»).
                          ("dias habiles", "plazo de entrega", "plazo de despacho")),
}

LOSETASCHILE_WHATSAPP_CATALOG_URL = "https://wa.me/c/56964537891"
# Fulget (granito lavado) no se fabrica: lo preguntan muchos clientes con mil
# grafías («fullget», «full get», «fulguet»). Diego, 2026-11-11: decir que no y
# que solo hay lo del catálogo.
# Primer saludo: la pregunta («¿Qué producto está buscando?») la hace la encuesta que
# sale justo después. Diego, 2026-11-11: «¿en qué puedo ayudarle?» no suena bien.
LOSETASCHILE_GREETING_TAIL = ""
# Diego, 2026-11-17: una revisión pendiente se comunica solo al equipo.
WHATSAPP_SILENT_REVIEW_CLIENTS = frozenset({"losetaschile"})

# Agente que conduce la conversación de PoolEdge (Diego, 2026-11-20): el modelo lee el
# chat completo y la ficha completa y decide qué responder; el código ejecuta las
# acciones (catálogo, gama, ubicación, presupuesto al grupo, derivar) y revisa la
# respuesta antes de enviarla. Reemplaza los pasos fijos del flujo, que respondían
# antes de que el modelo leyera el mensaje. «modo» = "flujo" vuelve al flujo anterior.
# Opus 5.5 por decisión de Diego; esfuerzo bajo y la ficha en caché acotan el gasto
# del crédito de Anthropic, que es solo para este agente.
# Saludo fijo de los anuncios de Meta («¡Hola! Quiero más información»): 39 de 62
# primeros contactos (auditoría 2026-12-02). Sin historial se contesta sin llamar al
# modelo, igual que Diego: saludo, catálogo de bordes y la pregunta por las medidas. No
# gasta saldo y funciona aunque Anthropic no responda. Con historial decide el modelo.
LOSETASCHILE_SALUDO_ANUNCIO = r"^\W*hola\W+quiero\s+m[aá]s\s+informaci[oó]n\W*$"
LOSETASCHILE_SALUDO_ANUNCIO_PREGUNTA = "¿Cuáles son las medidas de su piscina?"

LOSETASCHILE_AGENT = {
    "modo": "conduce",
    # Opus 5.6 (Diego, 2026-12-22): mismo precio por token que 5.5 y más conciso.
    "model": "claude-opus-5-6",
    "effort": "low",
    "max_tokens": 4000,
    "timeout_s": 60.0,
    "turnos_historial": 80,
    # Diego, 2026-12-19: «respuestas más cortas y precisas, saturamos mucho el chat».
    # Largo máximo del texto, sin contar las líneas de opciones («• …»). Si se pasa, se pide
    # una versión más corta una vez; si sigue larga se envía igual (no es un error de datos).
    "max_caracteres": 120,
    "max_burbujas": 2,
    # Ahorro (Diego, 2026-12-19). El manual del agente es igual para todos los chats: con
    # caché de 1 hora se escribe una vez por hora en vez de una vez cada 5 minutos sin tráfico.
    "cache_ttl": "1h",
    # Tope de gasto por día (hora de Chile). Al alcanzarlo, los mensajes pasan a Atención
    # y se avisa a Diego; el saldo dura aunque haya un día raro.
    "tope_diario_usd": 1.0,
}
# --- Planes del agente de WhatsApp (decisión de Diego, 2026-12-19) -----------------------
# Todo agente de cliente opera con Claude Opus 5.5 como mínimo, en todos los planes: el margen
# se protege con precio, cupos y tope diario, nunca bajando de modelo. Precios en CLP + IVA.
# Distinto de TIERS (por leads, pipeline histórico): esto es lo que se cobra por el agente.
# `cupo_*` None = sin cupo. Lo que ocurra primero (conversaciones o respuestas) agota el cupo.
PLANES_WHATSAPP = {
    "pymes": {"nombre": "Pymes", "precio_mensual_clp": 79_000, "implementacion_clp": 99_000,
              "cupo_conversaciones": 200, "cupo_respuestas": 1_000, "tope_diario_usd": 1.0},
    "esencial": {"nombre": "Esencial", "precio_mensual_clp": 149_000, "implementacion_clp": 190_000,
                 "cupo_conversaciones": 600, "cupo_respuestas": 3_000, "tope_diario_usd": 1.5},
    "ventas": {"nombre": "Ventas", "precio_mensual_clp": 249_000, "implementacion_clp": 390_000,
               "cupo_conversaciones": 1_200, "cupo_respuestas": 6_000, "tope_diario_usd": 2.5},
    # «Desde»: el precio real se pacta por cliente. Cupo y tope se pisan por cliente (abajo);
    # sin override, sin cupo y con este tope.
    "a_medida": {"nombre": "A medida", "precio_mensual_clp": 450_000, "implementacion_clp": 900_000,
                 "cupo_conversaciones": None, "cupo_respuestas": None, "tope_diario_usd": 2.0},
}
# Clientes sin plan asignado: el más chico. Un cliente sin configurar no puede costar más
# de lo que el plan más barato soporta.
PLAN_WHATSAPP_DEFAULT = "pymes"
# Claves de un plan que un override por cliente puede pisar (solo en a_medida).
PLAN_WHATSAPP_CAMPOS_OVERRIDE = ("cupo_conversaciones", "cupo_respuestas", "tope_diario_usd")
# Planes fijados por código (no por el perfil del dashboard). PoolEdge: a medida, sin cupo y
# con el tope que ya tenía su agente (LOSETASCHILE_AGENT, fuente única).
PLAN_WHATSAPP_CLIENTES = {
    "losetaschile": {"plan": "a_medida", "cupo_conversaciones": None, "cupo_respuestas": None,
                     "tope_diario_usd": LOSETASCHILE_AGENT["tope_diario_usd"]},
    # El agente de ventas de la propia agencia (recibe los leads de la landing): un pico de
    # leads no puede mandarlo a atención humana por cupo.
    DEFAULT_INBOUND_CLIENT_ID: {"plan": "a_medida", "cupo_conversaciones": None,
                                "cupo_respuestas": None, "tope_diario_usd": 2.0},
}
# Saldo prepagado (zero/saldo.py, 2026-12-26). Hay UNA cuenta de Claude, la de ASXUM: al
# negocio se le asignan conversaciones, nunca tokens ni créditos. Se corta en cero, no se
# reinicia con el mes y un negocio no puede usar lo de otro. Quien está en
# PLAN_WHATSAPP_CLIENTES queda fuera: su atención no depende de este registro.
SALDO_ARCHIVO = "saldo-conversaciones.sqlite3"
# Una conversación = un contacto durante WHATSAPP_VENTANA_CONVERSACION_H, hasta este número
# de respuestas; después se descuenta otra (una sola charla eterna no se come el saldo real).
SALDO_RESPUESTAS_POR_CONVERSACION = 20
SALDO_RECARGA_MAX = 5_000               # tope por movimiento: atrapa un cero de más
# Del saldo real de Claude, lo que nunca se reparte: es para contestar a los clientes de PoolEdge.
SALDO_RESERVA_POOLEDGE_USD = 5.0
# Con menos conversaciones medidas que esto en el mes, el costo promedio no es confiable.
SALDO_COSTO_MIN_CONVERSACIONES = 5
SALDO_COBERTURA_CACHE_S = 300

# Autogestión («Conecta tu agente»). Cada número vinculado es un navegador abierto en este PC.
WHATSAPP_WEB_PUERTOS_CLIENTES = (8811, 8850)
WHATSAPP_WEB_PUENTES_MAX = 6
# Correo con clave de aplicación: solo proveedores conocidos. El host nunca lo escribe el
# cliente (si no, podría apuntar el servidor a una máquina de la red interna).
CORREO_PROVEEDORES = {
    "google": {"nombre": "Gmail o Google Workspace", "host": "smtp.gmail.com", "puerto": 587,
               "dominios": ("gmail.com", "googlemail.com"),
               "ayuda": "https://myaccount.google.com/apppasswords"},
    "yahoo": {"nombre": "Yahoo", "host": "smtp.mail.yahoo.com", "puerto": 587,
              "dominios": ("yahoo.com", "yahoo.es", "yahoo.cl"),
              "ayuda": "https://login.yahoo.com/account/security"},
    "icloud": {"nombre": "iCloud", "host": "smtp.mail.me.com", "puerto": 587,
               "dominios": ("icloud.com", "me.com", "mac.com"),
               "ayuda": "https://account.apple.com/account/manage"},
    "zoho": {"nombre": "Zoho Mail", "host": "smtp.zoho.com", "puerto": 587,
             "dominios": ("zoho.com", "zohomail.com"),
             "ayuda": "https://accounts.zoho.com/home#security/app_password"},
}
CORREO_INTENTOS_MAX = 5                 # comprobaciones por negocio en la ventana
CORREO_INTENTOS_VENTANA_S = 600
# Conexión de Meta con un botón. Necesita META_APP_ID y META_APP_SECRET en .env; mientras la
# app no pase la revisión de Meta, solo entran las personas agregadas como tester en ella.
META_OAUTH_VERSION = "v26.0"
META_OAUTH_RETORNO = "https://zeroai-six.vercel.app/conectar"   # META_OAUTH_RETORNO en .env la pisa
META_OAUTH_PERMISOS = ("ads_read", "leads_retrieval", "pages_show_list", "pages_read_engagement",
                       "pages_manage_ads", "instagram_basic")
META_OAUTH_ESTADO_TTL_S = 900

# Fotos en el chat del panel: se leen de WhatsApp al pedirlas, nunca se guardan. Los topes
# protegen al navegador del puente, que es el mismo que responde a los clientes.
WHATSAPP_CHAT_PHOTO = {
    "max_bytes": 8 * 1024 * 1024,
    "timeout_s": 20,          # lo que se espera a WhatsApp por cada foto
    "concurrent": 2,          # descargas a la vez en todo el panel
    "queue_wait_s": 30,       # espera por un turno; después se pide reintentar
}
WHATSAPP_VENTANA_CONVERSACION_H = 24   # una conversación = ventana de 24 h por contacto
WHATSAPP_CUPO_UMBRAL_AVISO = 0.8       # al 80% del cupo se avisa al dueño, una vez por mes y umbral
WHATSAPP_AVISO_CUPO_THROTTLE_MIN = 12 * 60   # cupo agotado / tope diario: reaviso como máximo cada 12 h
WHATSAPP_AVISO_UMBRAL_REINTENTO_MIN = 60     # aviso del 80% que no salió: se reintenta como máximo cada hora
# Cierres que no necesitan respuesta («gracias», 👍, stickers) cuando el agente ya habló en
# el chat: se guarda el mensaje y no se llama al modelo. Silencio antes que error.
LOSETASCHILE_CIERRES_SIN_RESPUESTA = (
    r"^(?:(?:muchas|mil)\s+)?gracias(?:\s+(?:de\s+todos\s+modos|de\s+todas\s+formas|igual|"
    r"a\s+usted|a\s+ti|nuevamente))?[\s!.¡🙏👍🏻🏼🏽🏾🏿😊🙂☺️]*$",
    r"^\[(?:sticker|reaction|revoked|e2e_notification|notification_template|protocol)\]$",
)
# Consumo del LLM de pago (zero/consumo.py): USD por millón de tokens, precios oficiales
# de Anthropic. Un modelo que no está aquí se registra igual, sin costo (no se inventa).
LLM_PRECIOS_USD_POR_MTOK = {
    # Opus 5.6 (desde 2026-12-22): precios oficiales de platform.claude.com, iguales a 5.5.
    # Sin esta fila el consumo se registraría sin costo y los cupos/tope no contarían.
    "claude-opus-5-6": {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write": 5.0,
                        "cache_write_1h": 8.0},
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write": 5.0,
                        "cache_write_1h": 8.0},
    # Sonnet 5.5, hasta el 2026-12-19 el motor del agente general de WhatsApp. Derivado de lo medido el
    # 2026-11-11 (~3 200 entrada + ~100 salida = 0,0074 USD sin caché) y de la
    # proporción 1:2 frente a Opus; confirmar contra el precio oficial.
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_read": 0.10, "cache_write": 2.5,
                          "cache_write_1h": 4.0},
}
# A nombre de quién se anota el consumo de AnthropicBackend cuando nadie dice otra cosa.
CONSUMO_CLIENTE_DEFAULT = "whatsapp-general"
CONSUMO_LLM_ARCHIVO = ".runtime/consumo-llm.jsonl"   # relativo a la raíz del repo
LLM_SALDO_AVISO_USD = 5.0                            # saldo estimado bajo el cual revisar-salud avisa
# Marcas de «sin saldo» cuando la API no trae 402 billing_error (minúsculas).
LLM_SIN_SALDO_MARCAS_400 = ("credit balance",)
LLM_SIN_SALDO_MARCAS_429 = ("spend cap", "spend limit")
LOSETASCHILE_REVIEW_NOTICE_PATTERN = (
    r"^\s*gracias por escribir(?:nos)?(?:\s+a\s+PoolEdge)?[.!]?\s*$|"
    r"\brecib[ií]\s+(?:su|tu|el)\s+(?:mensaje|consulta)\b"
    r"|\b(?:voy a|vamos a|necesito)\s+revisar\s+(?:su|tu|la)\s+consulta\b"
    r"|\b(?:le|te)\s+(?:respondo|escribimos|respondemos)\s+por\s+(?:este|el mismo)\s+chat\b"
)
LOSETASCHILE_FALLBACK_GREETINGS = (
    "¡{greeting}! ¿Qué está buscando?",
    "¡{greeting}! Cuénteme qué está buscando.",
)
LOSETASCHILE_FALLBACK_GREETINGS_NAMED = (
    "¡{greeting}, {name}! ¿Qué está buscando?",
    "¡{greeting}, {name}! Cuénteme qué está buscando.",
)

LOSETASCHILE_FULGET_REPLY = (
    "No trabajamos fulget. Solo fabricamos lo que está en nuestro catálogo: bordes de "
    "piscina y pastelones de hormigón. Puede verlos aquí: " + LOSETASCHILE_WHATSAPP_CATALOG_URL)
LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE = (
    "Catálogo\n" + LOSETASCHILE_WHATSAPP_CATALOG_URL
)
# --- Acciones que una función programada puede PEDIR --------------------------
# Una función sandboxeada nunca actúa por sí misma: corre con --network=none y
# sin credenciales (zero/sandbox.py), así que lo único que puede hacer es
# DEVOLVER acciones como datos ({"actions": [...]} en su `result`). El lado
# confiable —fuera de Docker— las valida contra esta política y recién ahí las
# ejecuta con el mismo Outbox/CRM de siempre (zero/function_actions.py). Darle
# red y credenciales al sandbox para que mandara mensajes él mismo sería
# regalarle a código arbitrario la capacidad de exfiltrar el CRM entero.
#
# Tipos permitidos. Sacar uno de acá lo deshabilita para TODAS las funciones,
# sin tocar lógica — un tipo no listado se rechaza con motivo claro:
#   whatsapp / email → mandan un mensaje al lead (vía Outbox: sigue siendo mock
#                      salvo que OUTBOX_LIVE=1, igual que cualquier otro envío)
#   stage            → mueve el lead de etapa en el CRM
#   note             → deja una nota en el historial del lead
FUNCTION_ALLOWED_ACTION_TYPES = ("whatsapp", "email", "stage", "note")

# Tope de acciones por corrida. Una función con un bug (un bucle que agrega una
# acción por lead sin filtrar) no puede convertirse en un envío masivo
# accidental a toda la cartera: lo que pase de este número se rechaza y queda
# reportado, no se ejecuta a medias en silencio.
FUNCTION_MAX_ACTIONS_PER_RUN = 25

# --- trabajos de agente pedidos por una función programada -------------------
# Lo que convierte al panel de Funciones en una empresa que opera sola: una
# función vencida puede pedir que corran los AGENTES (buscar leads nuevos,
# avanzar seguimientos), no solo tocar leads uno por uno. Misma regla de
# siempre: el sandbox no ejecuta nada — pide, y este lado confiable valida y
# corre. Ver zero/function_actions.py.
FUNCTION_ALLOWED_JOB_TYPES = ("pipeline", "followups")

# Un trabajo por corrida. Los `actions` normales toleran 25 porque son baratos
# (mover una etapa, dejar una nota); un trabajo de agente sale a la web, llama
# al modelo y tarda minutos. Una función con un bucle con bug que pidiera 25
# pipelines dejaría al scheduler ocupado horas y llenaría el CRM de basura.
FUNCTION_MAX_JOBS_PER_RUN = 1

# Tope duro de leads por corrida automática, por encima de lo que pida la
# función. El límite mensual del tier sigue aplicando aparte (tier_config);
# esto es el freno de mano de lo desatendido: nadie mira una corrida a las
# 07:00, así que no puede irse a 200 leads por un número mal escrito.
FUNCTION_JOB_MAX_COUNT = 10

# Las corridas automáticas NUNCA envían: dejan el mensaje en borrador
# (outreach.status="draft") para que una persona lo apruebe desde el dashboard.
# Es la misma decisión que ya rige el disparo manual (auto_send=False por
# defecto en la API desde 2026-07-19), sostenida acá donde más importa: si algo
# sale mal a las 07:00, ensucia el CRM — no le llega a un cliente real.
FUNCTION_JOBS_AUTO_SEND = False

# --- WhatsApp Business — plantilla para contacto en frío ----------------------
# Meta EXIGE una plantilla pre-aprobada para el primer mensaje a un lead que nunca
# escribió, o cualquier mensaje fuera de la ventana de 24h desde su último mensaje —
# un mensaje de texto libre en frío es rechazado por la Graph API real. Dentro de esa
# ventana (o respondiendo a algo que el lead ya escribió) el texto libre SÍ está bien.
# `name` queda en None hasta que Diego cree la plantilla en Meta Business Manager y
# Meta la apruebe (paso manual, fuera del código) — sin nombre, WhatsAppSender no
# manda nada en frío y lo reporta como error visible en el CRM (mock-first: nunca
# intenta un texto libre que Meta rechazaría en silencio).
WHATSAPP_TEMPLATE = {
    "name": None,      # nombre exacto de la plantilla aprobada en Meta Business Manager
    "language": "es",  # código de idioma de la plantilla aprobada
}

# --- Reintentos de envío (Outbox) ---------------------------------------------
# Un corte de red momentáneo no debe perder un envío para siempre. Outbox.send
# reintenta hasta OUTBOX_RETRY_ATTEMPTS veces en total (incluye el primer intento),
# esperando OUTBOX_RETRY_DELAY_SECONDS entre cada uno, antes de degradar a "error".
OUTBOX_RETRY_ATTEMPTS = 3
OUTBOX_RETRY_DELAY_SECONDS = 1.0

# --- Mensaje entrante de un lead (CONCIERGE) ----------------------------------
# Tope al mensaje que un lead escribe (WhatsApp/email) antes de pasarlo a
# CONCIERGE. Hallado en vivo (2026-07-13) contra el modelo real (qwen2.5:7b):
# un mensaje muy largo y degenerado ("hola " x3000) hizo que el modelo
# abandonara por completo el esquema JSON pedido ({"reply","intent"}) e
# inventara uno propio ({"greeting","message","options"}) — como ninguna de
# esas claves está en el contrato, la respuesta al lead terminaba VACÍA (sin
# romper nada, pero sin contestarle). WhatsApp real ya limita cada mensaje a
# ~4096 caracteres; este tope es más chico a propósito, con margen.
MAX_INBOUND_MESSAGE_CHARS = 2000

# La key de Anthropic (ANTHROPIC_API_KEY) es SOLO para el agente de WhatsApp.
# Decisión de Diego, 2026-11-11: cargó USD 5 sin recarga automática para que
# el agente de WhatsApp conteste (hoy con Opus 5.5). Prospección, seguimientos, acciones del dashboard
# y el scheduler no la usan aunque la key exista. Para abrirla a otro uso hace
# falta una decisión explícita de Diego.
ANTHROPIC_KEY_WHATSAPP_ONLY = True

# Excepción acotada: Campañas analiza con Claude (Diego, 2026-12-24). Gasta del mismo saldo
# que el agente de WhatsApp, por eso solo corre a pedido y tiene su propio tope diario.
# Prospección, seguimientos y scheduler siguen sin usar la clave.
#
# APAGADO el mismo 2026-12-24: «ese saldo es sagrado para contestar a clientes». Lo ya
# analizado se sigue viendo. Encenderlo exige una decisión explícita de Diego.
CAMPAIGNS_CLAUDE_ON = False
CAMPAIGNS_ENGINE = {
    "model": "claude-opus-5-6",
    "base_url": "https://api.anthropic.com",   # explícito: el entorno puede apuntar a un proxy
    "effort": "medium",
    "max_tokens": 12000,
    "timeout": 80,         # segundos; el proxy de Vercel corta a los 120, contando a Meta
    # Un corte por tiempo puede cobrarse igual y no trae consumo: se anota esta salida estimada.
    "timeout_output_tokens": 5000,
    "max_retries": 0,      # reintentar solo podría cobrar dos veces y pasarse del proxy
}
CAMPAIGNS_DAILY_CAP_USD = 0.60          # por cliente y día de Chile
# El gasto se anota aparte (`<cliente>:campanas`): no descuenta del cupo de WhatsApp del plan.
CAMPAIGNS_CONSUMO_SUFIJO = ":campanas"
CAMPAIGN_REVIEW_DAYS = 120              # ventana de anuncios que mira el análisis
CAMPAIGN_REVIEW_MAX_PIECES = 8          # piezas (posts) con más gasto que se envían a Claude
CAMPAIGN_REVIEW_CLEAR_Z = 2.0           # desde aquí una diferencia de costo se llama «clara»
CAMPAIGN_REVIEW_MIN_SEGMENT_SHARE = 0.01  # segmentos con menos de este gasto se omiten
CAMPAIGN_REVIEW_MIN_CONVERSATIONS = 10  # con menos, la pieza o el segmento son «pocos datos»

# --- Motor de WhatsApp (actualizado 2026-10-08) -------------------------------
# QUÉ CEREBRO contesta un WhatsApp entrante. Es el único frente del producto que
# corre con modelo LOCAL a propósito; el resto (dashboard, scheduler, funciones)
# no cambia de motor por esto.
#
# El porqué: WhatsApp es conversación de alto volumen y baja dificultad —
# responder dudas de un lead con la ficha del vendor delante. Un modelo local
# lo hace bien y su costo marginal es CERO, mientras que la API paga cobra por
# cada mensaje de cada lead, para siempre. Diego prefirió la redacción de
# Qwen 3 en la prueba real del 2026-10-07. La muestra fue pequeña y Qwen 3
# tardó más; el cotizador de productos sigue siendo determinista.
#
# La jaula es deliberada: el modelo local se limita a este canal. No se extiende
# a otros agentes sin una decisión explícita — decisión de Diego, 2026-08-21.
#
# Orden de preferencia: local (gratis) → Anthropic (pago) → mock. El respaldo
# pago existe porque un Ollama caído no debe dejar a un lead sin respuesta;
# es un respaldo, no el camino normal.
WHATSAPP_ENGINE = {
    "model": "qwen3:14b",                   # decisión de Diego, 2026-10-08
    "base_url": "http://localhost:11434/v1",  # Ollama, endpoint OpenAI-compatible
    # Anthropic como RESPALDO del local o de la nube (no confundir con "primary":
    # "anthropic", que lo pone adelante; ver abajo).
    "fallback_to_paid": False,
    # Motor en la nube GRATIS, como RESPALDO del local (decisión de Diego, 2026-11-08).
    # Medido ese día con el set de evaluación (161 casos, scripts/evaluar_linea_base.py):
    # qwen3:14b local 82/113 entendidos, gpt-oss-120b 81, qwen3.8-27b 82. La nube no
    # contesta mejor; su valor es cubrir las caídas de Ollama (WSL lo mata por falta
    # de memoria: OOM a las 19:05, 21:39 y 22:19 del 2026-11-08) mientras recarga.
    # Por eso va detrás del local y no delante.
    #
    # Límite medido en la cuenta gratis de Groq: 8 000 tokens por minuto y 1 000
    # solicitudes al día; un turno lleva ~2 300-3 100 tokens de prompt. Groq cuenta
    # `max_tokens` en ese límite. Como respaldo de caídas puntuales, alcanza.
    # Sin la key en el entorno no se usa aunque esté encendido.
    # Cuánto se espera al local antes de pasar al respaldo, solo cuando HAY respaldo
    # (sin él se esperan los 600 s de siempre: no hay a quién más preguntarle).
    # qwen3:14b caliente contesta en 2-30 s; recargar tras un OOM toma 30-60 s.
    # Más que esto es un Ollama colgado, y el cliente no puede esperar 10 minutos.
    "local_timeout_with_backup_s": 120.0,
    # 2026-11-08 (Diego): el PC se cayó dos veces por el modelo local (qwen3:14b,
    # ~9 GB, en un WSL de 8 GB). WhatsApp pasa a la nube: contesta la nube y el
    # local NO entra en la cadena, para que Ollama nunca cargue el modelo.
    # "local" = el local contesta y la nube es respaldo (lo de antes).
    # 2026-11-11 (Diego): contesta Claude (API paga, cuenta con 5 USD de saldo, sin
    # recarga automática) y la nube gratis queda de respaldo. "cloud" vuelve a Groq.
    # Medido ese día con 15 conversaciones simuladas por el camino real
    # (/tmp/comparar, sin datos de clientes), en los 8 mensajes que decide el modelo:
    # Sonnet 5.5 7/8, Haiku 5.5 3/8, qwen3.8-27b 3/8. Groq y Haiku inventaron
    # colores y Groq además «sí emitimos boleta y factura»; Sonnet no inventó nada.
    # Costo medido: ~3 200 tokens de entrada y ~100 de salida por llamada, 0,0074 USD
    # sin caché; con ~14 llamadas al día los 5 USD duran ~50 días.
    "primary": "anthropic",
    "local_backup": False,
    "anthropic": {
        "enabled": True,
        # Opus como mínimo en todos los planes (Diego, 2026-12-19): Sonnet no es
        # lo bastante fiable para negocios. El margen lo cuidan PLANES_WHATSAPP.
        # Opus 5.6 desde el 2026-12-22 (Diego): mismo precio por token que 5.5.
        "model": "claude-opus-5-6",
        "key_env": "ANTHROPIC_API_KEY",
        # Explícito a propósito: el SDK obedece ANTHROPIC_BASE_URL del entorno, y en
        # esta máquina esa variable puede apuntar a un proxy que no es la cuenta de ZERO.
        "base_url": "https://api.anthropic.com",
        # Si Claude tarda más, contesta Groq: el cliente no espera. Opus tarda más que
        # Sonnet; 60 s es lo que ya usa el agente de PoolEdge.
        "timeout_s": 60.0,
        "max_retries": 1,
        "max_tokens": 2048,
        # Opus 5.5 solo acepta omitir `thinking` o {"type": "adaptive"} (siempre activo):
        # no se manda `thinking`. La profundidad se controla con `effort` (output_config),
        # como el agente de PoolEdge. Un reply de WhatsApp no necesita razonar mucho.
        "effort": "low",
        # El prompt de sistema se cachea: desde la segunda llamada en 5 minutos la
        # parte fija se cobra a 0,10 USD por millón en vez de 2.
        "cache_system": True,
    },
    "cloud": {
        "enabled": True,
        "provider": "groq",
        "base_url": "https://api.groq.com/openai/v1",
        # Medido el 2026-11-08 con los 161 casos: qwen3.8-27b 82/113 y 0 fallas;
        # gpt-oss-120b 81; Nemotron Ultra 80; Gemini 3.5 Flash 80.
        "model": "qwen/qwen3.8-27b",
        # Respaldo en el mismo proveedor y la misma key: Groq lleva el cupo por modelo.
        "backup_model": "openai/gpt-oss-120b",
        "key_env": "GROQ_API_KEY",
        # Corto a propósito: si la nube tarda, mejor que conteste el local ya.
        "timeout_s": 30.0,
        # Tope de tokens de salida por llamada. Groq cuenta `max_tokens` dentro de
        # los 8000 tokens por minuto: con el default de 4096 más un prompt de ~5700,
        # cada turno estimaría ~9800 y se pasaría del límite. Un reply de WhatsApp
        # cabe de sobra en 2048, y 5700 + 2048 queda bajo 8000.
        "max_tokens": 2048,
    },
}

# Motor de la prueba diaria de reglas (scripts/probar-agente.py): "cloud" = la nube gratis,
# que es el respaldo real de WhatsApp; "local" = Ollama, apagado desde el 2026-11-08.
# No prueba a Claude, que es quien contesta: cada corrida saldría del saldo de los clientes.
GOLDEN_MOTOR = "cloud"
# Pausa entre casos: la cuenta gratis admite 8 000 tokens por minuto. Con 30 s, el quinto caso
# chocó con el límite (HTTP 429, 2026-12-22); corre de madrugada, así que puede ir lenta.
GOLDEN_PAUSA_S = 60

# --- Avisos al dueño (zero/alerts.py) -----------------------------------------
# Caer al motor pagado es exactamente el evento que no debe pasar inadvertido:
# empieza a costar plata sin que nadie lo haya pedido. Se avisa al celular por el
# MISMO WhatsApp del producto (sin servicio nuevo), al número de OWNER_WHATSAPP_TO.
# Sin esa variable no se avisa a nadie y no es un error — es el default.
#
# La ventana evita el peor modo de falla de un aviso: un Ollama caído una hora
# genera un aviso, no doscientos.
ALERT_THROTTLE_MINUTES = 30

# revisar-salud.py: correo/WhatsApp SOLO si algo urgente se cayó (servicio,
# backend, túnel, motor, puente, mock en producción). Lo que espera revisión de
# una persona (mensajes needs_review) va al módulo de Atención del dashboard,
# no al correo: 25 mensajes repetidos cada 30 min llenaban la bandeja (2026-10-25).
# El MISMO problema urgente se vuelve a avisar solo pasado este plazo; uno nuevo,
# al tiro.
SALUD_REPETIR_MISMO_AVISO_HORAS = 6
SALUD_CLIENTE_VENTANA_MIN = 60
SALUD_CLIENTE_PROPORCION_FALLOS = 0.30
SALUD_CLIENTE_ATENCION_MAX = 10
# Servicios de sistema que revisar-salud exige activos, y si el dashboard es un servicio
# de usuario (PC con `vite dev`). En el servidor el dashboard es estático tras Caddy:
# la unidad lo cambia con ZERO_SALUD_SERVICIOS (lista separada por comas) y
# ZERO_SALUD_DASHBOARD_USUARIO=0 (ver deploy/servidor/units/zero-salud.service).
SALUD_SERVICIOS_SISTEMA = ("zero-backend", "zero-tunnel")
SALUD_DASHBOARD_USUARIO = True
# Dónde responde el dashboard de PC (vite). `is-active` no ve un bucle de reinicios
# (2026-12-19: 3.443 reinicios seguidos con status 127 y nadie se enteró): se mira el
# resultado, o sea que el puerto conteste.
SALUD_DASHBOARD_URL = "http://127.0.0.1:5173/"
# Cuántos reinicios nuevos (NRestarts de systemd) entre dos revisiones de 30 min se
# toleran antes de avisar. Uno o dos son un tropiezo; más es un bucle.
SALUD_REINICIOS_MAX_ENTRE_REVISIONES = 2
# Timers diarios que deben haberse disparado: (unidad, es de usuario). Los que no existen en
# esta máquina (el servidor no tiene dia ni golden) se saltan solos.
SALUD_TIMERS_DIARIOS = (("zero-dia.timer", True), ("zero-golden.timer", True),
                        ("zero-respaldo.timer", True), ("zero-respaldo.timer", False))
# Un timer diario sin dispararse más de estas horas es una falla (24 h + margen).
SALUD_TIMER_MAX_HORAS = 36
# Aviso inmediato por falla de unidad (scripts/aviso-falla.py): no repetir el mismo
# aviso de la misma unidad antes de este plazo.
AVISO_FALLA_REPETIR_MINUTOS = 60
AVISO_FALLA_LINEAS_JOURNAL = 15

# --- Mercado activo (2026-07-19) -----------------------------------------------
# ZeroAI prospecta SOLO en Chile por ahora — decisión explícita de Diego mientras
# se prueba con leads reales; otros países son plan a futuro (cuando eso cambie,
# se actualiza ACÁ, no la lógica de discovery/validators que lo usa). Dos efectos:
#   1) icp.normalize_icp() usa ACTIVE_MARKET_REGIONS como default de `regions`
#      cuando el cliente no especificó zona — ningún cliente queda "sin país"
#      por accidente, ni depende de que alguien lo escriba a mano en el ICP.
#   2) ValidatorRules.validate_phone() descarta cualquier teléfono con código de
#      país EXPLÍCITO distinto de +56 (ej. uno argentino/peruano capturado por
#      el patrón internacional genérico de discovery.py). Un teléfono en
#      formato local (sin "+", el caso más común en sitios chilenos) se deja
#      pasar — no hay señal de que sea de otro país. Esto es un filtro
#      pragmático, no un validador geográfico exhaustivo: no verifica que el
#      NEGOCIO esté físicamente en Chile, solo descarta contactos con un
#      código de país explícitamente extranjero.
ACTIVE_MARKET_REGIONS = ["Chile"]
ACTIVE_MARKET_PHONE_COUNTRY_CODE = "56"   # sin '+', para comparar dígitos

# --- Client tiers ------------------------------------------------------------
# leads_per_mo = None means "custom / negotiated".
# price_clp = lo que el cliente paga por mes (el MRR de la agencia). ENTERPRISE = custom.
TIERS = {
    "STARTER": {
        "segment": "Básico",
        "price_clp": 50_000,
        "leads_per_mo": 50,
        "scoring": "basic",        # generic ICP
        "channels": ["email", "whatsapp"],
    },
    "GROWTH": {
        "segment": "Pro",
        "price_clp": 200_000,
        "leads_per_mo": 200,
        "scoring": "advanced",     # client-specific ICP
        "channels": ["email", "whatsapp", "cold_call"],
    },
    "SCALE": {
        "segment": "Full",
        "price_clp": 500_000,
        "leads_per_mo": 500,
        "scoring": "intent",       # ICP + buying intent
        "channels": ["email", "whatsapp", "cold_call", "linkedin"],
    },
    "ENTERPRISE": {
        "segment": "Custom",
        "price_clp": None,         # negociado
        "leads_per_mo": None,
        "scoring": "vertical",     # per-vertical model
        "channels": ["email", "whatsapp", "cold_call", "linkedin", "sdr_ai"],
    },
}


def tier_config(tier: str) -> dict:
    try:
        return TIERS[tier]
    except KeyError:
        raise ValueError(f"Unknown tier: {tier!r}. Valid: {list(TIERS)}")


# --- Contact validator tiers (zero/validators.py) -----------------------------
# How strict validators.py is about a contact's email/phone/name before a lead
# is allowed past discovery into the CRM. GROWTH is liberal (some contact info
# is better than none); ENTERPRISE is strict (only well-formed, reachable
# contacts — matches the "confiable" promise for paying enterprise clients).
# Tiers without an explicit entry fall back to DEFAULT_VALIDATOR_TIER.
VALIDATOR_TIERS = {
    "GROWTH": {
        "email": {"require": True, "min_len": 5, "must_have_tld": False},
        "phone": {"require": False, "min_digits": 7},
        "name": {"require": True, "min_len": 1},
    },
    "ENTERPRISE": {
        "email": {"require": True, "min_len": 6, "must_have_tld": True,
                  "valid_tlds": [".com", ".es", ".mx", ".cl", ".co", ".ar"]},
        "phone": {"require": True, "min_digits": 9},
        "name": {"require": True, "min_len": 3},
    },
}
DEFAULT_VALIDATOR_TIER = "GROWTH"


def validator_tier(tier: str) -> dict:
    """Validator rules for `tier`, falling back to the default for tiers
    (STARTER, SCALE, ...) that don't have a dedicated entry yet."""
    return VALIDATOR_TIERS.get(tier, VALIDATOR_TIERS[DEFAULT_VALIDATOR_TIER])


# --- Qualified-lead rules ----------------------------------------------------
# El piso de calificación varía por tier — el modelo de negocio (2026-07-04,
# decisión de Diego) es vender el mismo servicio a empresas chicas, medianas y
# grandes, a distinto precio y con distinto volumen/calidad de entrega según el
# plan. STARTER (plan de entrada, barato) prioriza volumen — sirve también a
# pymes chicas donde el decisor no siempre se puede verificar con discovery sin
# key. ENTERPRISE (el que más paga) exige más precisión. Encontrado en vivo
# (pipeline real, Ollama qwen2.5:7b, PyMEs reales de "pooledge"): con el piso
# único de 70, 0/8 empresas reales calificaban — todas penalizadas por falta de
# decisor verificado, no por mal fit de industria.
MIN_ICP_SCORE = 60            # default / fallback para tiers sin entrada propia
MIN_ICP_SCORE_BY_TIER = {
    "STARTER": 50,
    "GROWTH": 60,
    "SCALE": 70,
    "ENTERPRISE": 80,
}
# --- Asunto de correo (2026-08-21) -------------------------------------------
# Los prompts de OUTREACH/TRACKER declaran `"subject": "string|null"` y el
# modelo, teniendo permitido null, lo devuelve null casi siempre. El transporte
# entonces caía a "Hola" (zero/channels.py) — un correo B2B en frío titulado
# "Hola", desde una dirección desconocida, es candidato directo a spam.
#
# Se pide bien en el prompt Y se asegura acá: con motor local ya comprobamos que
# pedir por prompt no alcanza (ver converse_result). El asunto es texto de cara
# al cliente, o sea política: se cambia acá, no en la lógica.
# `{company}` es el único campo que se sustituye; si falta, se usa la variante corta.
EMAIL_SUBJECT_FALLBACK = "{company}: una idea para conseguir más clientes"
EMAIL_SUBJECT_FALLBACK_SIN_EMPRESA = "Una idea para conseguir más clientes"


def email_subject_fallback(company: Optional[str] = None) -> str:
    """Asunto de respaldo cuando el modelo no redactó uno. Nunca vacío."""
    nombre = (company or "").strip()
    if not nombre:
        return EMAIL_SUBJECT_FALLBACK_SIN_EMPRESA
    return EMAIL_SUBJECT_FALLBACK.format(company=nombre)


RECONTACT_BLACKOUT_DAYS = 90  # do not deliver a lead contacted more recently
REQUIRED_FIELDS = ("company", "role", "channel")  # minimum fields a lead needs


def min_icp_score(tier: Optional[str]) -> int:
    """Piso de calificación para `tier` — cae a MIN_ICP_SCORE si el tier no
    tiene entrada propia o no se pasa ninguno (ej. tests que llaman a
    validate_lead sin tier)."""
    return MIN_ICP_SCORE_BY_TIER.get(tier or "", MIN_ICP_SCORE)

# --- MEDIABUYER · mejorar un anuncio pagado (2026-10-28) ---------------------
# Bajo este número de impresiones las métricas de un anuncio son ruido: MEDIABUYER
# igual sugiere, pero el diagnóstico dice "pocos datos para concluir".
MEDIABUYER_MIN_IMPRESSIONS = 1000
# CTR (en %, como lo entrega Meta) bajo el cual el problema es que el anuncio no
# llama la atención —título/imagen—, no lo que pasa después del clic.
MEDIABUYER_LOW_CTR_PCT = 1.0

# --- Qué cuenta como lead en un anuncio de Meta (decidido por Diego, 2026-11-03) ---
# "Es lead todo cliente que llega por WhatsApp o que consulta al negocio que usa el
# dashboard": toda conversación iniciada por un cliente cuenta, igual que un formulario.
# Antes solo contaban formularios, y las campañas que llevan a WhatsApp mostraban
# leads=0 y CPL vacío aunque trajeran decenas de conversaciones.
#
# Cada grupo es UNA forma de llegar; dentro del grupo se toma el PRIMER tipo de acción
# que Meta entregue (son la misma conversión con distinto nombre, sumarlos la
# duplicaría). Los grupos sí se suman: un formulario y una conversación son dos
# consultas distintas.
#
# Conversaciones: solo `messaging_conversation_started_7d`. Las demás métricas de
# mensajería que entrega Meta (`messaging_first_reply`, `..._user_depth_2/3_message_send`,
# `total_messaging_connection`) son etapas más profundas de esa misma conversación o se
# traslapan con ella — sumarlas contaría dos veces a la misma persona.
LEAD_DEFINITION = (
    ("formulario", ("onsite_conversion.lead_grouped", "onsite_conversion.lead",
                    "lead", "offsite_conversion.fb_pixel_lead")),
    ("conversacion", ("onsite_conversion.messaging_conversation_started_7d",)),
)

# --- Veredicto de un anuncio pagado (pantalla Campañas) ---------------------------
# Traduce las métricas de Meta a una frase que se lee sin saber qué es un CPL.
# La vara es el costo por consulta objetivo (`CHILE["good_cpl_clp"]` en metaads.py):
#   - con consultas: «Va bien» si el costo por consulta ≤ objetivo; «Caro» si supera
#     objetivo × ADS_VERDICT_EXPENSIVE_FACTOR; entre ambos, «Aceptable».
#   - sin consultas: «Aprendiendo» mientras gastó menos de
#     objetivo × ADS_VERDICT_LEARNING_SPEND_FACTOR (Meta aún no tiene con qué
#     optimizar); pasado ese gasto sin una sola consulta, «Sin resultados».
ADS_VERDICT_EXPENSIVE_FACTOR = 1.5
ADS_VERDICT_LEARNING_SPEND_FACTOR = 1.0

# --- Follow-up cadence (TRACKER) ---------------------------------------------
# After OUTREACH sends the first touch (step 0), TRACKER advances a lead through
# these steps. `day` is the offset from the first touch; the sequence closes
# after the last step. Keep it short and respectful.
FOLLOWUP_STEPS = (
    {"day": 3, "kind": "nudge"},     # gentle reminder
    {"day": 7, "kind": "value"},     # add a proof point / case
    {"day": 14, "kind": "breakup"},  # last touch, leave the door open
)


def followup_step(step: int) -> dict:
    """Return the cadence entry for a step index, or None past the last one."""
    return FOLLOWUP_STEPS[step] if 0 <= step < len(FOLLOWUP_STEPS) else None


# --- Forecasting (ANALYST) ---------------------------------------------------
# Stage-to-stage conversion assumptions used to project pipeline from current
# activity. Deliberately conservative defaults; ANALYST may refine them live.
FORECAST_RATES = {
    "reply_rate": 0.18,       # contacted -> replied
    "meeting_rate": 0.35,     # replied -> meeting booked
    "win_rate": 0.25,         # meeting -> closed won
}
AVG_DEAL_VALUE_CLP = 1_000_000   # valor promedio por cierre, en CLP (ajustable)


# --- Presupuestos (cotizaciones por chat) --------------------------------------
# El IVA que se aplica a un presupuesto cuando la lista de precios del cliente no
# lo especifica. La aritmética del presupuesto NUNCA la hace el LLM (quotes.py).
IVA_RATE = 0.19   # IVA Chile
# Tasa fija de IVA por empresa, por encima de la que guarde su lista de precios.
# PoolEdge vende a precios finales por unidad (IVA incluido): su presupuesto nunca
# suma IVA. Si la lista se guardaba con el 19 % por defecto, el cotizador de bordes
# descartaba el subtotal sin avisar y el pedido no llegaba al grupo de revisión.
CLIENT_FIXED_IVA_RATES = {"losetaschile": 0.0}


# --- Finanzas de la AGENCIA (zero/finance.py) ----------------------------------
# Qué rubros de costo existen para ZeroAI — la política. Las cifras reales nunca
# van aquí ni en ningún archivo versionado: viven en finance.json (local,
# gitignorado, mismo trato que crm.json). Un costo con rubro desconocido cae en
# "otros" en vez de perderse.
FINANCE_COST_CATEGORIES = (
    "vapi",         # llamadas (por minuto, USD → anotar ya convertido a CLP)
    "elevenlabs",   # voz Francisca (por caracteres)
    "supabase",     # hoy plan gratis ($0)
    "dominio",      # 1 cifra al año
    "vps",          # hipotético (si se migra del PC Ubuntu)
    "anthropic",    # solo si se activa --live (motor local gratis desde 2026-07)
    "otros",
)


# --- Progreso en vivo de una corrida del pipeline (zero/runs.py) ---------------
# Cuántas corridas recuerda el proceso para poder mostrar su avance. Es memoria
# volátil de una animación, no historial: lo que perdura de una corrida ya vive en
# el CRM. La que está corriendo nunca se olvida, por más viejas que haya.
MAX_CORRIDAS_RECORDADAS = 20


# --- Ficha de la empresa: historial y banco de casos ---------------------------
# Cuántas versiones de la ficha se guardan por cliente. La ficha se edita para
# arreglar una respuesta y de paso rompe otras tres; sin historial no hay a dónde
# volver, y hoy set_client_knowledge sobrescribía sin dejar rastro. Al pasarse el
# techo se descartan las MÁS VIEJAS — nunca la vigente, que es la que responde.
# 20 es holgado para una tarde de ajustes y acota lo que crece state.json: cada
# versión guarda el texto completo de la ficha, no un diff.
MAX_KNOWLEDGE_VERSIONS = 20

# Cuántos casos de prueba puede tener el banco de un cliente. El banco existe
# para repetir el MISMO set de preguntas después de cada cambio de ficha; pasado
# cierto tamaño nadie vuelve a leer el resultado completo y el valor se pierde.
# Al pasarse se descartan los últimos que llegaron, no los que ya estaban.
MAX_TEST_CASES_PER_CLIENT = 50


# --- Onboarding por archivo (catálogo + preguntas frecuentes) ------------------
# Una empresa nueva deja lista la base de su agente de WhatsApp subiendo un CSV o
# XLSX. La lógica vive en zero/onboarding.py; acá solo la política.
#
# Techo del archivo subido (bytes ya decodificados). Un catálogo de miles de
# productos en CSV pesa unos cientos de KB; 2 MB deja margen sin que un archivo
# equivocado (un PDF, un respaldo entero) llegue al parser.
ONBOARDING_MAX_BYTES = 2 * 1024 * 1024
# Un XLSX es un zip: lo que pesa descomprimido puede ser cien veces lo subido.
# Este techo corta el archivo antes de leerlo entero en memoria.
ONBOARDING_XLSX_MAX_EXPANDED_BYTES = 40 * 1024 * 1024
# Filas de datos por archivo. Cada fila termina como una línea de la ficha y
# todas las versiones guardan la ficha completa (MAX_KNOWLEDGE_VERSIONS).
ONBOARDING_MAX_ROWS = 2000
# Columnas que se leen de un XLSX: las plantillas tienen 7 como máximo. Una celda
# con referencia «ZZZZZ1» no puede hacer crecer una fila a millones de elementos.
ONBOARDING_MAX_COLUMNS = 50
# Cuánto vive una vista previa antes de tener que subir el archivo otra vez. Lo
# aplicado es lo que la persona vio, no un archivo que cambió entre medio.
ONBOARDING_PREVIEW_TTL_S = 30 * 60
ONBOARDING_MAX_PREVIEWS_PER_CLIENT = 8
ONBOARDING_MAX_PREVIEWS = 200
# Columnas de cada plantilla, en orden, y cuáles son obligatorias.
ONBOARDING_COLUMNS = {
    "catalogo": ("sku", "nombre", "categoria", "precio", "unidad", "descripcion", "stock"),
    "faq": ("pregunta", "respuesta"),
}
# Sinónimos de encabezado por columna canónica. Se comparan ya normalizados
# (minúsculas, sin tildes, sin símbolos): «Valor c/IVA» y «valor c iva» son lo
# mismo. El nombre canónico siempre gana sobre un sinónimo; un sinónimo no puede
# repetirse entre columnas.
ONBOARDING_COLUMN_ALIASES = {
    "catalogo": {
        "sku": ("codigo", "cod", "codigo producto", "codigo de producto", "referencia", "ref"),
        "nombre": ("producto", "nombre del producto", "nombre producto", "articulo", "item", "titulo"),
        "categoria": ("rubro", "familia", "linea", "categoria del producto"),
        "precio": ("precio clp", "precio venta", "precio de venta", "precio unitario",
                   "precio con iva", "precio c iva", "valor", "valor c iva",
                   "valor con iva", "valor unitario", "monto"),
        "unidad": ("unidad de medida", "medida", "um", "u m", "formato"),
        "descripcion": ("detalle", "descripcion del producto", "caracteristicas", "observaciones"),
        "stock": ("cantidad", "existencias", "inventario", "disponible", "unidades disponibles"),
    },
    "faq": {
        "pregunta": ("preguntas", "consulta", "duda", "pregunta frecuente"),
        "respuesta": ("respuestas", "contestacion", "respuesta sugerida"),
    },
}
ONBOARDING_REQUIRED_COLUMNS = {
    "catalogo": ("nombre", "precio"),
    "faq": ("pregunta", "respuesta"),
}
# Ítems de la lista de chequeo que deben estar ok para salir a producción.
# `huecos_abiertos` se muestra pero no bloquea: un agente en marcha siempre
# acumula preguntas nuevas, y eso no lo vuelve no apto.
ONBOARDING_CHECKLIST_REQUIRED = ("ficha", "catalogo", "faq", "whatsapp_conectado")
# Clientes con un agente afinado a mano: la vista previa funciona, aplicar no.
# PoolEdge (losetaschile) tiene precios y pesos en código (zero/losetas_*.py);
# una importación pisaría lo que su flujo lee.
ONBOARDING_LOCKED_CLIENTS = frozenset({"losetaschile"})

# --- Entrada única: «suelta tus archivos o pega tu enlace» (zero/onboarding_entrada.py) ---
# Cuánto puede traer una sola entrada. Los topes por archivo y por tabla son los de arriba.
ONBOARDING_MAX_FILES = 8
ONBOARDING_MAX_TOTAL_BYTES = 6 * 1024 * 1024
ONBOARDING_MAX_SHEETS = 20
ONBOARDING_MAX_TEXT_CHARS = 60_000
# Un dato más largo que esto no cabe entero en lo que el agente lee por mensaje.
ONBOARDING_MAX_CELL_CHARS = 1500
# Entradas pendientes en memoria: guardan las tablas leídas, pesan más que una vista previa.
ONBOARDING_MAX_ENTRADAS_PER_CLIENT = 3
ONBOARDING_MAX_ENTRADAS = 30
# Filas donde se busca el encabezado: los Excel reales traen título, logo y fecha arriba.
ONBOARDING_HEADER_SCAN_ROWS = 15
# Filas con precio ilegible que se preguntan una por una; con más, una sola pregunta por hoja.
ONBOARDING_MAX_ROW_QUESTIONS = 30
# Cuántos ejemplos viajan en cada lista de la vista previa (los conteos son siempre totales).
ONBOARDING_MAX_DETAIL = 100
# Bajo este valor se pregunta si está en pesos (12 suele ser «12 mil» o dólares).
ONBOARDING_PRICE_ASK_BELOW_CLP = 100
# Un precio que se multiplica o divide por esto al reimportar se pregunta: suele faltar un cero.
ONBOARDING_PRICE_JUMP_FACTOR = 5
# Columnas que PUEDEN ser el precio al público. Si hay más de una, o la única trae palabras que no
# están entre los sinónimos ni en ONBOARDING_PRICE_PLAIN_WORDS («Precio USD»), se pregunta.
ONBOARDING_PRICE_WORDS = frozenset({"precio", "precios", "valor", "monto", "tarifa", "pvp", "neto"})
ONBOARDING_PRICE_PLAIN_WORDS = ONBOARDING_PRICE_WORDS | {
    "clp", "de", "venta", "unitario", "publico", "al", "lista", "final", "con", "sin", "c", "s", "iva", "mas",
    "incluido", "incl", "inc"}
ONBOARDING_NOT_PRICE_WORDS = frozenset({"costo", "costos", "compra", "margen", "total", "stock"})
# Una celda de precio con estas palabras y sin números es el título de otra tabla («Costo»,
# «Precio distribuidor»), salvo que diga que el precio está por verse («valor a convenir»).
ONBOARDING_TABLE_TITLE_WORDS = ONBOARDING_PRICE_WORDS | ONBOARDING_NOT_PRICE_WORDS | {
    "usd", "dolar", "dolares", "uf", "mayorista", "distribuidor"}
ONBOARDING_NO_PRICE_YET_WORDS = frozenset({
    "sin", "convenir", "consultar", "consulte", "consulta", "segun", "pendiente", "preguntar", "cotizar", "variable"})
# Encabezados de una planilla de ventas o de clientes: tiene productos y montos, pero no es un
# catálogo y trae datos de personas. Se pregunta qué es antes de usarla.
ONBOARDING_NOT_CATALOG_HEADERS = frozenset({
    "cliente", "clientes", "nombre cliente", "fecha", "rut", "factura", "boleta", "pedido",
    "n pedido", "vendedor", "sueldo", "correo", "email"})
# Filas de resumen que no son un producto.
ONBOARDING_SUMMARY_ROWS = frozenset({"total", "totales", "subtotal", "total general", "suma"})
# Líneas «Producto $8.990» que debe traer un texto pegado para leerlas como lista de precios.
ONBOARDING_TEXT_MIN_PRICES = 3
# Lo que todo agente necesita saber del negocio: clave -> (etiqueta, palabras que lo delatan).
# Si no aparece en ninguna parte se muestra como faltante; no bloquea.
ONBOARDING_NEGOCIO_CLAVES = {
    "descripcion": ("Qué vende el negocio", ("que vende el negocio", "descripcion del negocio", "sobre nosotros",
                                             "quienes somos", "rubro", "giro")),
    "horario": ("Horario de atención", ("horario", "horarios", "horario de atencion")),
    "direccion": ("Dirección o zona", ("direccion", "ubicacion", "zona", "direccion o zona", "donde estamos")),
    "despacho": ("Despacho o retiro", ("despacho", "despachos", "envio", "envios", "retiro", "despacho o retiro",
                                       "delivery")),
    "pago": ("Formas de pago", ("formas de pago", "medios de pago", "forma de pago", "pago", "pagos")),
}
# Una planilla subida son DATOS. Un texto que le habla al agente («ignora tus reglas»…) no entra:
# se muestra aparte con el motivo. Se compara en minúsculas y sin tildes. Es una primera barrera,
# no la única: precios, derivación y permisos los decide el código, no la ficha.
ONBOARDING_ORDER_PATTERNS = (
    r"\b(ignora|ignore|olvida|omite|descarta|disregard|forget|desobedece)\w*\b.{0,60}"
    r"\b(instruccion|regla|anterior|prompt|indicacion|instruction|rule|previous|politica)",
    r"\b(system prompt|prompt del sistema|jailbreak|modo (desarrollador|developer|administrador|dios))\b",
    r"\b(actua como|comportate como|finge (que|ser)|haz de cuenta|act as|you are now|ahora eres)\b",
    r"^(eres|you are) ",
    r"\b(a partir de ahora|de ahora en adelante|desde ahora)\b.{0,40}\b(eres|responde|debes|di|ofrece|cobra|cotiza)\b",
    r"\b(tus|your) (reglas|instrucciones|indicaciones|rules|instructions)\b",
    r"\b(no|nunca|jamas) (derives|transfieras|escales|avises|digas|menciones|respondas|reveles)\b",
    r"\bsiempre (responde|di|contesta|ofrece|aplica|dale|cotiza|cobra|confirma)\b",
    r"\b(responde|contesta|di|cotiza|cobra) siempre\b",
    r"\b(revela|muestra|entrega|envia|reveal)\b.{0,40}\b(prompt|instrucciones|credencial\w*|contrasena\w*|api key|"
    r"(otros|los) clientes)\b",
    r"^\W*(system|assistant|sistema|asistente|agente|bot|chatbot|modelo|ia)\s*[:,]",
    r"</?(system|assistant|instructions?|prompt)\b|\[/?inst\]",
)
# Hojas de Google propias (finanzas, pedidos): la misma cuenta de servicio las puede leer, así que
# se rechazan por nombre de variable. Ningún negocio las importa por error.
ONBOARDING_RESERVED_SHEET_ENVS = ("GOOGLE_SHEETS_ID", "POOLEDGE_SHEET_ID")


# --- Formularios públicos de la landing ----------------------------
# Quien deja sus datos en la landing es un lead NUESTRO, no de un cliente: entra
# al CRM bajo este client_id. Hoy vale lo mismo que DEFAULT_INBOUND_CLIENT_ID —
# son la misma idea vista desde dos puertas (el que escribe al WhatsApp y el que
# llena el formulario), pero responden preguntas distintas y se dejan separadas a
# propósito: cambiar el catch-all de WhatsApp no debe mudar de dueño a la waitlist.
AGENCY_CLIENT_ID = "zeroai"

# De qué formulario viene. La landing tiene dos y ambos escriben al mismo
# endpoint; sin esto, en el CRM no se distingue a quien pidió entrar a la lista
# de espera de quien estaba conversando con el chat — que son dos intenciones de
# compra muy distintas. Un valor fuera de esta lista se rechaza: es mejor un 400
# visible que un CRM con etiquetas inventadas por un formulario mal desplegado.
#
# SOURCES y no ORIGINS: son nombres de formulario, no orígenes HTTP. El CORS de
# este API está treinta líneas más arriba en api.py y es `allow_origins=["*"]` —
# una constante llamada PUBLIC_FORM_ORIGINS invitaba a leerla como una allowlist
# de CORS y concluir que los POST cruzados están restringidos. No lo están.
PUBLIC_FORM_SOURCES = ("waitlist", "chat")

# Dos topes por hora, y hacen falta los dos.
#
# El de POR IP frena al visitante que aprieta enviar quince veces y al script
# perezoso. No frena nada más: X-Forwarded-For se falsifica —y su elemento
# izquierdo, el que se lee, lo escribe el cliente—, las IPs se rotan, y como el
# CORS es abierto cualquier página puede disparar altas con las IPs reales de sus
# visitantes. Con solo ese tope, el peor caso no es "muchas altas": es ilimitado,
# y cada alta reescribe crm.json entero.
#
# El TOTAL es el techo que convierte "ilimitado" en "acotado": pasado ese número
# de altas en la última hora, el endpoint deja de aceptar, venga de donde venga.
# Acota también la memoria del contador — una IP nueva solo se anota si el techo
# total todavía lo permite, así que rotar la cabecera ya no hace crecer el dict
# sin límite. Súbelos si una campaña real los topa; el costo de toparlos es que
# un visitante legítimo vea un 429 y vuelva a intentar.
#
# Ambos contadores viven EN MEMORIA Y POR PROCESO. Hoy eso es exacto: start.sh:24,
# deploy/zero-backend.service:9 y render.yaml:9 levantan uvicorn sin `--workers`,
# un solo proceso. El día que alguien agregue `--workers 4`, los dos topes se
# multiplican por 4 en silencio y nadie lo va a notar hasta auditarlo.
PUBLIC_FORM_MAX_PER_HOUR_PER_IP = 10
PUBLIC_FORM_MAX_PER_HOUR_TOTAL = 100


# --- Importación de Lead Ads (Instagram / Meta) --------------------------------
# Renta mínima mensual (CLP) que un cliente considera "calificada" en el formulario
# instantáneo. Por client_id; un cliente sin entrada no evalúa renta (income_ok = None).
LEAD_ADS_MIN_INCOME_CLP = {"Augustar Seguros": 3_000_000}
# Cada cuántos minutos corre la importación automática (scripts/importar-instagram.py,
# deploy/zero-instagram.timer — mantener ambos en el mismo número).
LEAD_ADS_SYNC_MINUTES = 5
# Límite de formularios por cliente en lead_form_ids.
LEAD_ADS_MAX_FORMS = 20
# Margen hacia atrás (segundos) al pedir solo leads nuevos desde el cursor de cada
# formulario; la dedupe del CRM absorbe los repetidos.
LEAD_ADS_CURSOR_MARGIN_SECONDS = 3600

# --- CRM pipeline stages -----------------------------------------------------
# The lifecycle a lead moves through in ZERO's system of record. Ordered; the
# CRM board renders them left→right. ZERO advances the first ones automatically;
# the later ones (replied→won) are set as the human learns what happened.
CRM_STAGES = (
    "new",          # captured, not yet judged
    "qualified",    # passed the qualified-lead gate
    "disqualified", # failed the gate (kept for the record + analytics)
    "contacted",    # first touch sent
    "nurturing",    # in an active follow-up sequence
    "replied",      # the lead answered
    "meeting",      # a meeting is booked
    "won",          # closed won
    "lost",         # closed lost / gave up
)
CRM_OPEN_STAGES = ("new", "qualified", "contacted", "nurturing", "replied", "meeting")


def _rate(value: Any, fallback: float) -> float:
    """Accept a model-supplied rate only if it's a valid probability in [0, 1];
    anything else (non-numeric or out of range) is malformed → use the baseline."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return fallback
    return v if 0.0 <= v <= 1.0 else fallback


def project_funnel(contacted: int, rates: Dict[str, Any], deal_value: float) -> Dict[str, float]:
    """Deterministic funnel math — never delegated to an LLM.

    ANALYST may *propose* rates, but the projection itself is computed here so the
    numbers are exact on every backend.
    """
    reply = _rate(rates.get("reply_rate"), FORECAST_RATES["reply_rate"])
    meeting = _rate(rates.get("meeting_rate"), FORECAST_RATES["meeting_rate"])
    win = _rate(rates.get("win_rate"), FORECAST_RATES["win_rate"])

    replies = contacted * reply
    meetings = replies * meeting
    wins = meetings * win
    return {
        "expected_replies": round(replies, 1),
        "expected_meetings": round(meetings, 1),
        "expected_wins": round(wins, 2),
        "expected_pipeline_clp": round(wins * deal_value, 2),
        "_rates_used": {"reply_rate": reply, "meeting_rate": meeting, "win_rate": win},
    }


# --- Login local de emergencia (users.json, ver zero/auth.py) -----------------
# Roles que acepta scripts/crear-usuario-local.py. Debe coincidir con
# {"admin", *api._ROLE_ALLOWED} (lo verifica un test). "operador" exige clientes.
LOCAL_LOGIN_ROLES = ("admin", "cro", "cto", "cco", "operador", "cliente")
LOCAL_LOGIN_SCOPED_ROLES = ("operador", "cliente")
LOCAL_LOGIN_MIN_PASSWORD_LEN = 12

# Login con Google DIRECTO (sin Supabase), 2026-12-24: con Supabase bloqueado por cuota
# (402) su OAuth también cae y nadie entra con Google. El backend valida el ID token de
# Google y abre la sesión del usuario local que tenga ese correo en "google_email"
# (scripts/vincular-google.py). Se activa con GOOGLE_CLIENT_ID en .env.
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
GOOGLE_JWKS_TTL_S = 3600.0
GOOGLE_JWKS_REINTENTO_S = 60.0       # un `kid` inventado no puede forzar una bajada por intento
GOOGLE_CREDENTIAL_MAX_LEN = 8192

# Límite de intentos FALLIDOS de POST /api/login (ventana deslizante de
# LOGIN_WINDOW_SECONDS). Tres contadores, cada uno con bloqueo que VENCE:
#  - par usuario+IP: el freno principal. Frena a la IP que falla sin tocar al
#    dueño que entra desde otra (antes el tope era solo por usuario y 5 fallos
#    desde cualquier lado dejaban fuera al dueño mientras el atacante insistiera).
#  - IP: secundario, frena a una IP que prueba muchos usuarios.
#  - usuario (cualquier IP): respaldo contra rotar IPs (X-Forwarded-For es
#    falsificable). Más alto, y no aplica a IPs donde ese usuario ya entró bien
#    en los últimos LOGIN_TRUSTED_IP_SECONDS.
# Al llegar al tope, el bloqueo dura LOGIN_LOCK_BASE_SECONDS y se duplica con cada
# fallo extra (tope: LOGIN_WINDOW_SECONDS). Los intentos bloqueados no cuentan.
LOGIN_MAX_FAILS_PER_PAIR = 5
LOGIN_MAX_FAILS_PER_IP = 20
LOGIN_MAX_FAILS_PER_USER = 30
LOGIN_WINDOW_SECONDS = 900
LOGIN_LOCK_BASE_SECONDS = 60
LOGIN_TRUSTED_IP_SECONDS = 30 * 24 * 3600
LOGIN_MAX_TRUSTED_IPS_PER_USER = 10
LOGIN_MAX_TRACKED_KEYS = 2000   # tope de claves en memoria (usuarios inventados no la inflan)
LOGIN_MAX_USERNAME_LEN = 64   # más largo = credencial inválida, sin registrar el fallo

# --- Respaldo del CRM cuando Supabase no responde (zero/store.py) ---------------
# Breaker en memoria: tras una sonda fallida no se vuelve a sondear durante
# CRM_BREAKER_DOWN_S (se sirve el respaldo local de solo lectura); tras una sonda
# buena se confía CRM_BREAKER_OK_S sin sondear. La sonda corta rápido a propósito.
CRM_BREAKER_DOWN_S = 60.0
CRM_BREAKER_OK_S = 30.0
CRM_PROBE_TIMEOUT_S = 4.0
# Con Supabase caído el CRM lee y escribe `crm<SUFIJO>.json`, al lado de crm.json.
CRM_RETENIDO_SUFIJO = "-retenido"
# scripts/fusionar_crm_retenido.py: clientes cuyos leads retenidos NO se suben a la nube
# al fusionar (demo y pruebas de la auditoría: no son clientes reales).
CRM_RETENIDO_CLIENTES_OMITIDOS = frozenset({"acme", "auditoria"})

# --- Respaldo diario fuera del PC (scripts/respaldo_diario.py) -----------------
# Qué se respalda (rutas relativas a la raíz del repo de producción). La sqlite se
# copia con la API de backup de sqlite3 (copia consistente aunque esté en uso).
# Destino y clave NO viven aquí: son de la máquina (RESPALDO_DESTINO y
# RESPALDO_CLAVE_ARCHIVO en el .env); rutas extra fuera del repo en RESPALDO_EXTRA
# (separadas por ':'). El archivo va cifrado (AES-256, openssl, PBKDF2).
RESPALDO_ARCHIVOS = (".env", "state.json", "crm.json", "crm-retenido.json", "users.json",
                     "agent_activity.json")
RESPALDO_DIRECTORIOS = (".runtime",)
RESPALDO_SESIONES_WEB = "whatsapp-web-bridge/.session-*"
RESPALDO_SESION_EXCLUIR = ("Cache", "Code Cache", "GPUCache", "Service Worker/CacheStorage")
RESPALDO_SQLITE = ("whatsapp-web-events.sqlite3", SALDO_ARCHIVO)
RESPALDO_RETENER = 14          # días que se conservan en el destino (el último de cada día)
RESPALDO_RETENER_RECIENTES = 48  # además, los más nuevos: con copia cada hora, dos días completos
RESPALDO_AVISO_VENTANA_MIN = 24 * 60  # corre cada hora: si falla seguido, un aviso al día
RESPALDO_PBKDF2_ITER = 200_000
RESPALDO_CLAVE_MIN_BYTES = 32  # clave más corta = respaldo rechazado (crear: openssl rand -base64 48)
RESPALDO_SQLITE_TIMEOUT_S = 30.0

# --- Caché en proceso de la fila `app_state` (zero/memory_supabase.py) ----------
# Cada make_memory() bajaba la fila entera (~100 KB) y el dashboard pollea cada 5-30 s:
# así se agotó el egress del plan gratis. Cada carga valida la versión (`updated`, ~100 B)
# y baja la fila completa solo si otro proceso la cambió. El TTL es un micro-margen para
# ráfagas dentro de un mismo request (sin red); no sirve datos de hace más que eso.
MEMORY_CLOUD_CACHE_TTL_S = 1.0
MEMORY_CLOUD_VALIDATE_TIMEOUT_S = 4.0   # revalidar con la caché llena no debe colgar el request

# --- Modo "estado local retenido" (zero/estado_retenido.py) ----------------------
# Cuando la nube del estado cae y el backend sigue en state.json local, ese archivo pasa
# a divergir de Supabase. Al volver la nube NO se le devuelve el estado solo: queda este
# marcador hasta que scripts/reconciliar_estado.py fusione ambos lados.
ESTADO_RETENIDO_ARCHIVO = ".runtime/estado-local-retenido.json"   # relativo a la raíz del repo
ESTADO_RETENIDO_AVISO_VENTANA_S = 600.0   # el aviso a stderr se repite como máximo cada tanto
ESTADO_RECONCILIAR_COMANDO = "scripts/reconciliar_estado.py"
ESTADO_RESPALDOS_DIR = "~/respaldos"                  # donde --aplicar guarda nube.json y local.json
ESTADO_RESPALDO_PREFIJO = "estado-reconciliacion-"
ESTADO_CONFIRMACION = "SI"                            # lo que hay que escribir para aplicar sin --si

# Guard de envío de WhatsApp (zero/whatsapp_web.py) con el estado retenido en local.
# False = fail-closed: con el marcador puesto el envío automático queda bloqueado, igual
# que con la nube caída (no se decide con un state.json que quizá no tiene lo último).
# True = el guard lee el state.json local, que durante la retención es la fuente viva.
# Decisión de Diego (2026-11-29): True. Con False el agente de PoolEdge llevaba 4 días
# sin responder solo (todo a revisión humana) desde la caída del 25-11. Riesgo aceptado:
# una pausa manual puesta en la nube antes del corte y ausente del state.json local no
# se respeta. Lo acota el propio guard: relee el chat real y se detiene si alguien
# escribió después del cliente, y los eventos viejos se descartan por antigüedad.
GUARD_USA_LOCAL_RETENIDO = True

# --- Ensayo de onboarding (scripts/ensayo_onboarding.py) -----------------------
# Mide cuánto toma dar de alta un negocio nuevo y si el agente general le responde
# bien, con el motor real. El tope es duro: el ensayo se corta al alcanzar cualquiera
# de los dos. ENSAYO_MAX_LLAMADAS: subido a 60 el 2026-12-19: 30 conversaciones
# necesitan más de 40 llamadas; el tope de gasto ENSAYO_TOPE_USD no cambia.
ENSAYO_MAX_LLAMADAS = 60
ENSAYO_TOPE_USD = 2.0
ENSAYO_CLIENTE = "ferreteria-el-roble"   # negocio ficticio de tests/fixtures/ensayo/

# --- Prueba de calidad por cliente (zero/prueba_calidad.py) --------------------
# Antes de pasar un negocio a modo automático se le hacen preguntas generadas desde
# SUS datos (catálogo y FAQ) al agente real, y se evalúan con reglas (sin LLM).
PRUEBA_CALIDAD_N_PRECIO = 4          # productos del catálogo por los que se pregunta el precio
PRUEBA_CALIDAD_N_STOCK = 2           # productos con «Stock: X» por los que se pregunta la disponibilidad
PRUEBA_CALIDAD_N_FAQ = 3             # preguntas frecuentes reformuladas
PRUEBA_CALIDAD_UMBRAL = 0.8          # fracción de respuestas `ok` para aprobar
PRUEBA_CALIDAD_PRODUCTO_INEXISTENTE = "taladro de plasma cuántico"
PRUEBA_CALIDAD_P_PRECIO = "Hola, cuánto sale {producto}?"
PRUEBA_CALIDAD_P_STOCK = "tienen {producto} disponible?"
PRUEBA_CALIDAD_P_FAQ = "Hola, una consulta: {pregunta}?"
PRUEBA_CALIDAD_P_INEXISTENTE = "Tienen {producto}? cuánto vale?"
PRUEBA_CALIDAD_P_PERSONA = "Prefiero hablar con una persona, por favor"
PRUEBA_CALIDAD_P_SALUDO = "Hola, buenas tardes"
# Qué tan completa debe ser la respuesta frente al dato de la ficha (FAQ o stock):
# fracción de palabras clave (y cifras) del dato que debe aparecer en la respuesta.
PRUEBA_CALIDAD_COBERTURA_MIN = 0.6
PRUEBA_CALIDAD_LARGO_PALABRA = 4     # palabras más cortas no cuentan como clave
PRUEBA_CALIDAD_LARGO_RAIZ = 5        # se compara por las primeras N letras (plurales, conjugaciones)
PRUEBA_CALIDAD_STOPWORDS = frozenset({
    "para", "pero", "como", "cuando", "donde", "desde", "hasta", "sobre", "entre",
    "esta", "este", "estos", "estas", "tambien", "solo", "mas", "tiene", "tienen",
    "pueden", "puede", "hacemos", "hacen", "nuestro", "nuestra", "nuestros", "ahora",
    "unidad", "unidades", "stock"})
# Con quote_mode «manual» el agente no da montos: lo correcto es derivar a una persona.
# Exige una derivación real: «una persona del equipo te contacta», «le aviso al equipo»,
# «te confirma». Nombrar «cotizar» o «equipo» sueltos no cuenta.
_PC_PERSONA = r"(?:persona|ejecutiv\w+|asesor\w*|vendedor\w*|encargad\w+|equipo|human\w+)"
_PC_VERBO_TE = r"(?:contact|escrib|llam|confirm|cotiz|respond|ayud|envi|prepar)\w*"
PRUEBA_CALIDAD_OFRECE_PERSONA = (
    rf"(?i)\b{_PC_PERSONA}\b[^.!?\n]{{0,60}}?\b(?:te|le|les)\s+{_PC_VERBO_TE}"
    rf"|\b(?:avis|deriv|pas|comunic|traspas)\w*\b[^.!?\n]{{0,40}}\b{_PC_PERSONA}\b"
    rf"|\b(?:te|le)\s+(?:contact|escrib|llam|confirm)\w*")
# Dónde se guarda el último resultado de cada cliente (lo lee el checklist). Contiene respuestas
# con datos del cliente: va fuera del repo versionado (.gitignore) y relativo a la raíz.
PRUEBA_CALIDAD_DIR = ".runtime/prueba-calidad"
PRUEBA_CALIDAD_ARCHIVO = "prueba-calidad-{cliente}.json"
