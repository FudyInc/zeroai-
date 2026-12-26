'use strict'

const http = require('node:http')
const crypto = require('node:crypto')
const fs = require('node:fs')
const path = require('node:path')
// Parche sobre whatsapp-web.js 1.34.7 (2026-10-15). La librería registra sus
// callbacks en la página con exposeFunctionIfAbsent; si uno falla (p.ej. el que
// emite `ready`), el error muere dentro de la página y el puente queda en
// `connecting` sin rastro. Aquí: (1) todo error de esos callbacks se registra, y
// (2) exposeFunction se reintenta ante carreras de frames ("Target closed",
// contexto destruido), el mismo arreglo propuesto upstream (issue #201946 /
// PR #201958). Tiene que cargarse ANTES que el Client: Client.js desestructura
// la función al importarse.
const wwebPuppeteer = require('whatsapp-web.js/src/util/Puppeteer')
wwebPuppeteer.exposeFunctionIfAbsent = async function exposeFunctionIfAbsent(page, name, fn) {
  const logged = async (...args) => {
    try { return await fn(...args) } catch (err) {
      console.error(`WhatsApp Web (${name}): ${err && err.stack ? err.stack : err}`)
      throw err
    }
  }
  for (let attempt = 1; ; attempt += 1) {
    try {
      if (await page.evaluate(n => !!window[n], name)) return
      await page.exposeFunction(name, logged)
      return
    } catch (err) {
      const transient = /Target closed|detached Frame|Execution context was destroyed/i.test(String(err && err.message))
      if (!transient || attempt >= 5) throw err
      console.error(`WhatsApp Web: reintento ${attempt} de exponer ${name}: ${err.message}`)
      await new Promise(resolve => setTimeout(resolve, 500 * attempt))
    }
  }
}
const { Client, LocalAuth, MessageMedia, Poll } = require('whatsapp-web.js')
const QRCode = require('qrcode')
const { serializedVoterId } = require('./delivery-poll')
const { polls, pollForQuestion } = require('./poll-definitions')
const { isCustomerMessageType } = require('./customer-message')
const { stableMessageId } = require('./message-id')
const { safeTypingMs } = require('./humanize')
const { sendGuarded } = require('./send-guard')
const { chatAliases } = require('./chat-aliases')
const { readChatMessages } = require('./chat-history')
const { servePhoto } = require('./chat-media')
const { recentInbound, recoveryWindow, canForward, RECOVERY_DELAYS_MS, READY_GRACE_MS } = require('./recovery')
const recoverySeconds = recoveryWindow(process.env.WHATSAPP_WEB_RECOVERY_SECONDS)
const { CATALOGS, makeCatalogPdf } = require('./catalog-document')
const { actsFor } = require('./account-scope')
const { sendInboxReply } = require('./inbox-reply')
const { configuredReviewGroupIds } = require('./review-groups')

const host = '127.0.0.1'
const port = Number(process.env.WHATSAPP_WEB_BRIDGE_PORT || 8810)
const secret = process.env.WHATSAPP_WEB_BRIDGE_TOKEN
const backend = process.env.WHATSAPP_WEB_BACKEND_URL || 'http://127.0.0.1:8800/api/webhooks/whatsapp-web'
if (!secret || secret.length < 32) {
  console.error('WHATSAPP_WEB_BRIDGE_TOKEN must be set to at least 32 characters')
  process.exit(1)
}

let state = 'starting'
let readyAt = 0
let qrDataUrl = null
let lastError = null
let account = null
let messageEvents = 0
let forwardedMessages = 0
const recentEvents = []
let voteEvents = 0
const recoveredIds = new Set()
let readinessTimer = null
let restartingConnection = false
const sessionDir = path.resolve(process.env.WHATSAPP_WEB_SESSION_DIR || path.join(__dirname, '.session'))
const pendingFile = path.resolve(process.env.WHATSAPP_WEB_PENDING_FILE || path.join(sessionDir, 'inbound-pending.json'))
const clientId = process.env.WHATSAPP_WEB_CLIENT_ID || ''
const catalogImages = new Set([
  'gama-bordes-piscina.jpeg',
  'borde-recto-nariz-50x50.png', 'ladrillo-cruzado-40x40.jpeg',
  'sol-40x40.jpeg', 'sol-rustico-40x40.jpeg',
  'adoquin-40x40.jpeg', 'laja-espanola-40x40.jpeg',
  'gregioriano-40x40.jpeg',
  'dormiente-1-16x40.jpeg', 'dormiente-2-16x40.jpeg',
  'deck-50x50.jpeg', 'esquina-piscina-50x50.jpeg',
  'extension-borde-piscina-50x50.jpeg',
])
// Videos del catálogo (video de colores, config.LOSETASCHILE_COLOR_VIDEO).
const catalogVideos = new Set(['colores-borde-vertical.mp4'])
const catalogDir = path.resolve(__dirname, '../frontend/public/catalog/losetaschile')
// Catálogos PDF de diseño; solo se envían con static_pdf === true.
const CATALOG_PDFS = Object.freeze({
  bordes: 'catalogo-bordes-pooledge.pdf',
  pastelones: 'catalogo-pastelones-pooledge.pdf',
})
function loadPending() {
  try { return new Map(JSON.parse(fs.readFileSync(pendingFile, 'utf8')).map(item => [item.id, item])) }
  catch (err) {
    if (err.code === 'ENOENT') return new Map()
    throw err // A corrupt queue must be repaired, never silently replaced.
  }
}
const pending = loadPending()
let draining = false
function savePending() {
  fs.mkdirSync(path.dirname(pendingFile), { recursive: true, mode: 0o700 })
  const tmp = pendingFile + '.tmp'
  fs.writeFileSync(tmp, JSON.stringify([...pending.values()]), { mode: 0o600 })
  fs.renameSync(tmp, pendingFile)
}
const client = new Client({
  authStrategy: new LocalAuth({ dataPath: sessionDir }),
  puppeteer: {
    executablePath: process.env.WHATSAPP_WEB_CHROME || undefined,
    headless: true,
    args: ['--no-sandbox', '--disable-setuid-sandbox'],
  },
})

// Cuánto se tolera fuera de `ready` antes de reiniciar la conexión. Existe por
// el mensaje perdido del 2026-10-13, cuando el puente quedó más de diez minutos
// en `connecting` sin que nadie se enterara. El primer valor, 120 s, resultó
// más corto que una sincronización fría legítima: el 2026-10-14 mató al puente
// cuatro veces seguidas antes de que alcanzara a conectar, y systemd lo
// relanzaba en bucle. El umbral tiene que ser mayor que la sincronización más
// lenta que se considera normal y menor que el bloqueo que se quiere detectar.
const readyTimeoutMs = Math.max(
  60000, Number(process.env.WHATSAPP_WEB_READY_TIMEOUT_MS) || 300000)

async function restartBridge(reason) {
  if (restartingConnection) return
  restartingConnection = true
  lastError = reason
  console.error(lastError)
  const forceExit = setTimeout(() => process.exit(1), 10000)
  try { await client.destroy() } catch (err) { console.error('Bridge cleanup:', err.message) }
  clearTimeout(forceExit)
  process.exit(1)
}

function watchReadiness() {
  if (restartingConnection) return
  clearTimeout(readinessTimer)
  readinessTimer = setTimeout(() => {
    if (!['starting', 'connecting', 'disconnected', 'error', 'auth_failed'].includes(state)) return
    void restartBridge(`WhatsApp Web quedó en ${state} durante ` +
      `${Math.round(readyTimeoutMs / 1000)} segundos; reiniciando el puente`)
  }, readyTimeoutMs)
  readinessTimer.unref()
}

// `ready` es una etiqueta, no una prueba de vida. El 2026-10-15 el puente quedó
// `ready` con la página de WhatsApp Web desprendida ("detached Frame"): no leía
// ni enviaba, y el watchdog de arriba no lo veía porque solo mira la etiqueta.
// Esta sonda ejecuta algo trivial en la página cada minuto; tras varias fallas
// seguidas reinicia el puente. Varias, no una: un evaluate puede fallar suelto
// durante una recarga legítima de WhatsApp Web.
const livenessIntervalMs = 60000
const livenessMaxFailures = 3
let livenessFailures = 0
setInterval(async () => {
  if (state !== 'ready' || restartingConnection) { livenessFailures = 0; return }
  try {
    await Promise.race([
      client.pupPage.evaluate(() => !!window.require('WAWebCollections').Chat),
      new Promise((_, reject) => setTimeout(() => reject(new Error('sin respuesta en 20 s')), 20000)),
    ])
    livenessFailures = 0
  } catch (err) {
    livenessFailures += 1
    console.error(`WhatsApp Web: sonda de vida falló (${livenessFailures}/${livenessMaxFailures}): ${err.message}`)
    if (livenessFailures >= livenessMaxFailures) {
      void restartBridge(`WhatsApp Web marcado ready pero sin responder ${livenessMaxFailures} ` +
        'veces seguidas; reiniciando el puente')
    }
  }
}, livenessIntervalMs).unref()

async function recoverRecentMessages() {
  if (state !== 'ready') return
  try {
    const cutoff = Math.floor(Date.now() / 1000) - recoverySeconds
    const rawCached = await client.pupPage.evaluate(since => {
      const outgoing = msg => typeof msg.id === 'string' ? msg.id.startsWith('true_') : !!msg.id?.fromMe
      const jid = value => typeof value === 'string' ? value : value?._serialized ||
        (value?.user && value?.server ? `${value.user}@${value.server}` : '')
      const keyParts = id => typeof id === 'string' ? id : {
        _serialized: typeof id?._serialized === 'string' ? id._serialized : undefined,
        $1: typeof id?.$1 === 'string' ? id.$1 : undefined,
        fromMe: typeof id?.fromMe === 'boolean' ? id.fromMe : undefined,
        remote: jid(id?.remote), id: typeof id?.id === 'string' ? id.id : undefined }
      return window.require('WAWebCollections').Chat.getModelsArray()
        .filter(chat => /^\d{8,20}@(c\.us|lid)$/.test(chat.id?._serialized || ''))
        .flatMap(chat => {
          const messages = chat.msgs?.getModelsArray?.() || []
          const lastOutgoingTimestamp = messages.reduce((latest, msg) =>
            outgoing(msg) ? Math.max(latest, msg.t || 0) : latest, 0)
          return messages
            .filter(msg => !outgoing(msg) && (msg.t || 0) >= since)
            .map(msg => ({ key: keyParts(msg.id),
              // Chat 1 a 1: quien escribe es el chat. msg.from no siempre trae _serialized.
              from: chat.id._serialized, fromMe: false,
              timestamp: msg.t || 0, type: msg.type || '',
              body: msg.type === 'chat' ? String(msg.body || '') : '',
              lastOutgoingTimestamp }))
        })
      }, cutoff)
    // El id se arma en Node con el mismo helper que los mensajes en vivo: en algunas
    // versiones de WhatsApp Web `_serialized` no viaja y el rescate descartaba todo.
    const cached = rawCached.map(({ key, ...message }) => ({ ...message, id: stableMessageId(key) || '' }))
    const candidates = recentInbound(cached, Math.floor(Date.now() / 1000), recoverySeconds)
      .filter(message => isCustomerMessageType(message.type))
    let queued = 0
    for (const candidate of candidates) {
      if (recoveredIds.has(candidate.id)) continue
      try {
        const message = candidate.type === 'chat'
          ? { id: { _serialized: candidate.id }, from: candidate.from,
              fromMe: false, type: 'chat', body: candidate.body, timestamp: candidate.timestamp,
              getContact: () => client.getContactById(candidate.from) }
          : await client.getMessageById(candidate.id)
        if (!message || message.fromMe) continue
        // El candidato salió de los mensajes de este chat: su `from` puede venir vacío o en
        // otro formato (@c.us en un chat @lid), así que se fija el del chat.
        message.from = candidate.from
        const payload = await normalizeMessage(message)
        if (!payload) continue
        queuePayload(payload)
        recoveredIds.add(candidate.id)
        queued += 1
      } catch (err) {
        console.error('Could not recover cached inbound:', err.message)
      }
    }
    // Siempre se anota: sin este conteo una caché vacía y un id roto se veían iguales.
    const withoutId = cached.filter(message => !message.id).length
    console.info(`Recovery: ${cached.length} cached inbound, ${withoutId} without id, ` +
      `${candidates.length} candidates, ${queued} queued`)
  } catch (err) {
    lastError = `Recuperación entrante: ${err.message}`
    console.error(lastError)
  }
}

const salesInbox = require('./sales-inbox').attachSalesInbox(client, sessionDir)

client.on('qr', async qr => {
  state = 'scan_qr'
  clearTimeout(readinessTimer)
  account = null
  try { qrDataUrl = await QRCode.toDataURL(qr) } catch (err) { lastError = err.message }
})
client.on('authenticated', () => { state = 'connecting'; qrDataUrl = null; watchReadiness() })
client.on('ready', () => {
  state = 'ready'
  clearTimeout(readinessTimer)
  qrDataUrl = null
  lastError = null
  account = client.info?.wid?.user || null
  readyAt = Date.now()
  // WhatsApp Web termina de sincronizar los chats después de `ready`: se reintenta más tarde.
  // recoveredIds evita encolar dos veces el mismo mensaje.
  for (const ms of RECOVERY_DELAYS_MS) setTimeout(() => { void recoverRecentMessages() }, ms).unref()
  // Lo que llegó antes de `ready` esperó en la cola; se entrega pasado el margen de
  // sincronización (el setInterval de 10 s también lo hace).
  setTimeout(() => { if (pending.size) void drainPending() }, READY_GRACE_MS + 1000).unref()
})
client.on('auth_failure', message => { state = 'auth_failed'; lastError = String(message); watchReadiness() })
client.on('disconnected', reason => { state = 'disconnected'; account = null; lastError = String(reason); watchReadiness() })

async function forward(message) {
  const raw = JSON.stringify(message)
  const signature = crypto.createHmac('sha256', secret).update(raw).digest('hex')
  for (let attempt = 0; attempt < 4; attempt++) {
    try {
      const response = await fetch(backend, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Zero-Signature': `sha256=${signature}` },
        body: raw,
        signal: AbortSignal.timeout(10000),
      })
      if (response.ok) return true
      lastError = `Backend respondió HTTP ${response.status}`
    } catch (err) { lastError = `Backend: ${err.message}` }
    await new Promise(resolve => setTimeout(resolve, 1000 * (attempt + 1)))
  }
  console.error('Inbound not delivered to ASXUM:', message.id, lastError)
  return false
}

async function normalizeMessage(msg) {
  const senderId = String(msg.from || '')
  if (msg.fromMe || (!senderId.endsWith('@c.us') && !senderId.endsWith('@lid'))) return null
  if (!isCustomerMessageType(msg.type)) return null
  try {
    let from = senderId.endsWith('@c.us') ? senderId.split('@')[0] : null
    if (!from) {
      const matches = await client.getContactLidAndPhone(senderId)
      from = matches?.[0]?.pn?.split('@')[0] || null
    }
    if (!from) {
      const contact = await msg.getContact()
      from = contact?.number || null
    }
    if (!/^\d{8,15}$/.test(from || '')) {
      lastError = 'No se pudo resolver el teléfono del remitente'
      return null
    }
    let body = msg.type === 'chat' ? msg.body : `[${msg.type || 'mensaje'}]`
    if (msg.type === 'location') {
      const lat = msg.location?.latitude
      const lon = msg.location?.longitude
      if (typeof lat === 'number' && typeof lon === 'number' &&
          Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) {
        body = `[location] https://www.google.com/maps?q=${lat.toFixed(6)},${lon.toFixed(6)}`
      }
    }
    let contact = null
    try { contact = await msg.getContact() } catch (_) { /* Nombre opcional. */ }
    const profileName = String(contact?.pushname || msg?._data?.notifyName || '')
      .replace(/\s+/g, ' ').trim().slice(0, 80)
    const stableId = stableMessageId(msg.id)
    if (!stableId) {
      // Sin id real no se reenvía: un id repetido descarta todos los mensajes.
      lastError = 'Mensaje entrante sin id estable de WhatsApp'
      console.error(lastError)
      return null
    }
    const payload = { id: clientId ? `${clientId}:${stableId}` : stableId,
      from, chat_id: senderId, text: body,
      timestamp: msg.timestamp,
      to_phone_id: account || client.info?.wid?.user || '' }
    // Click-to-WhatsApp referral: WhatsApp Web expone context en _data
    const ctx = msg._data?.context || msg._data?.referral
    if (ctx && (ctx.ad_id || ctx.source_id)) {
      payload.ad_id = String(ctx.ad_id || ctx.source_id)
    }
    if (/\p{L}/u.test(profileName)) payload.profile_name = profileName
    return payload
  } catch (err) {
    lastError = `Mensaje entrante: ${err.message}`
    console.error(lastError)
  }
  return null
}

async function forwardMessage(msg) {
  const payload = await normalizeMessage(msg)
  if (!payload) return false
  const delivered = await forward(payload)
  if (delivered) forwardedMessages += 1
  return delivered
}

async function drainPending() {
  if (draining) return
  draining = true
  try {
    while (pending.size) {
      // Sin `ready` el backend no puede leer el chat para verificarlo y deja el mensaje sin
      // respuesta (2026-12-26: un cliente escribió 2 s después de arrancar). Se espera.
      if (!canForward(state, Date.now() - readyAt)) break
      const message = pending.values().next().value
      if (await forward(message)) {
        pending.delete(message.id)
        savePending()
        forwardedMessages += 1
      } else {
        await new Promise(resolve => setTimeout(resolve, 5000))
      }
    }
  } catch (err) {
    lastError = `Cola entrante: ${err.message}`
    console.error(lastError)
  } finally { draining = false }
}

function queuePayload(payload) {
  if (!payload || !payload.id || pending.has(payload.id)) return
  pending.set(payload.id, payload)
  savePending()
  void drainPending()
}

async function queueMessage(msg) {
  queuePayload(await normalizeMessage(msg))
}

client.on('message', msg => {
  messageEvents += 1
  const senderId = String(msg.from || '')
  recentEvents.unshift({ at: new Date().toISOString(), sender_kind: senderId.split('@')[1] || '', type: msg.type || '', from_me: !!msg.fromMe })
  recentEvents.length = Math.min(recentEvents.length, 10)
  void queueMessage(msg).catch(err => { lastError = `Cola entrante: ${err.message}`; console.error(lastError) })
})

// Grupo interno de revisión de presupuestos: se reenvían sus mensajes de texto
// (recibidos y los escritos desde la cuenta vinculada). Sin ids, no hace nada.
const reviewGroupIds = configuredReviewGroupIds(process.env)
const reviewSeen = new Set()
const bridgeSent = new Set()
const reviewSetLimit = 500
const reviewOwnDelayMs = 1500
function rememberBounded(set, value) {
  set.add(value)
  if (set.size > reviewSetLimit) set.delete(set.values().next().value)
}

function jidText(value) {
  if (typeof value === 'string') return value
  return typeof value?._serialized === 'string' ? value._serialized : ''
}

function reviewChatId(msg) {
  // Cada fuente puede venir como objeto sin _serialized: nunca '[object Object]'.
  return jidText(msg.id?.remote) ||
    jidText(msg.fromMe ? msg.to : msg.from) || ''
}

async function forwardReviewGroupMessage(msg) {
  const id = messageId(msg)
  const chatId = reviewChatId(msg)
  if (!reviewGroupIds.has(chatId)) return
  if (!id || msg.type !== 'chat' || reviewSeen.has(id)) {
    if (!id) {
      lastError = 'Grupo de revisión: mensaje sin id estable de WhatsApp'
      console.error(lastError)
    }
    return
  }
  rememberBounded(reviewSeen, id)
  // message_create puede dispararse antes de que sendMessage devuelva el id.
  if (msg.fromMe) await new Promise(resolve => setTimeout(resolve, reviewOwnDelayMs))
  let quotedId = null
  let quotedText = null
  if (msg.hasQuotedMsg) {
    try {
      const quoted = await msg.getQuotedMessage()
      quotedId = messageId(quoted)
      quotedText = typeof quoted?.body === 'string' ? quoted.body : null
    } catch (err) {
      const stanza = msg._data?.quotedStanzaID
      if (stanza) quotedId = `false_${chatId}_${stanza}`
    }
  }
  const payload = { kind: 'review_group', id, chat_id: chatId, from_me: !!msg.fromMe,
    sent_by_bridge: bridgeSent.has(id), author: msg.author || null, text: String(msg.body || ''),
    quoted_id: quotedId, quoted_text: quotedText, timestamp: msg.timestamp,
    to_phone_id: account || client.info?.wid?.user || '' }
  queuePayload(payload)
}

client.on('message_create', msg => {
  if (!reviewGroupIds.size) return
  void forwardReviewGroupMessage(msg).catch(err => {
    lastError = `Grupo de revisión: ${err.message}`
    console.error(lastError)
  })
})

// Lo que el dueño escribe desde el teléfono a un cliente: el backend lo agrega al
// historial y aplica la pausa configurada para ese chat. Lo que envía el propio
// puente (respuestas del agente, encuestas, imágenes) nunca se reenvía.
const ownerSeen = new Set()
const bridgeSending = new Set()
function noteBridgeSending(chatId, text) {
  if (!String(text || '').trim()) return
  const key = `${chatId}\n${String(text || '').trim()}`
  bridgeSending.add(key)
  setTimeout(() => bridgeSending.delete(key), 120000).unref?.()
}

async function forwardOwnerMessage(msg) {
  if (!msg.fromMe) return
  const chatId = jidText(msg.to) || jidText(msg.id?.remote)
  if (!/^\d{8,20}@(c\.us|lid)$/.test(chatId)) return
  const id = messageId(msg)
  if (!id || bridgeSent.has(id) || ownerSeen.has(id)) return
  const text = msg.type === 'chat' ? String(msg.body || '') : ''
  if (text.trim() && bridgeSending.has(`${chatId}\n${text.trim()}`)) return
  rememberBounded(ownerSeen, id)
  let phone = chatId.endsWith('@c.us') ? chatId.split('@')[0] : null
  if (!phone) {
    try {
      const matches = await client.getContactLidAndPhone(chatId)
      phone = matches?.[0]?.pn?.split('@')[0] || null
    } catch (_) { phone = null }
  }
  if (!/^\d{8,15}$/.test(phone || '')) return
  queuePayload({ kind: 'owner_message', id: clientId ? `${clientId}:${id}` : id,
    chat_id: chatId, to: phone, type: msg.type || '', text: text.slice(0, 4096),
    timestamp: msg.timestamp, to_phone_id: account || client.info?.wid?.user || '' })
}

client.on('message_create', msg => {
  // Let per-send confirmation listeners mark bridge-generated messages first.
  queueMicrotask(() => {
    void forwardOwnerMessage(msg).catch(err => {
      lastError = `Mensaje del dueño: ${err.message}`
      console.error(lastError)
    })
  })
})

function noteVote(poll, choice, reject) {
  recentEvents.unshift({ at: new Date().toISOString(), type: 'vote', poll: poll || null,
                         choice: choice || null, forwarded: !reject, reason: reject || undefined })
  recentEvents.length = Math.min(recentEvents.length, 10)
  if (reject) console.error(`Voto de encuesta descartado (${poll || '?'}): ${reject}`)
}

client.on('vote_update', vote => {
  voteEvents += 1
  void (async () => {
    if (!actsFor(clientId, 'losetaschile')) return
    const poll = vote.parentMessage
    const chatId = poll?.to?._serialized || String(poll?.to || '')
    const voterId = serializedVoterId(vote.voter)
    const selected = vote.selectedOptions || []
    const choice = selected.length === 1 ? selected[0]?.name : null
    const pollId = messageId(poll)
    const question = poll?.pollName || poll?.body || ''
    const options = (poll?.pollOptions || []).map(option => option.name)
    const pollKey = pollForQuestion(question, options)
    const definition = polls[pollKey]
    // Un voto descartado sin rastro es una falla disimulada: el cliente hizo
    // clic y nada pasó. Cada voto queda en /diagnostics con su motivo.
    const reject = !poll?.fromMe ? 'encuesta ajena' :
      poll.type !== 'poll_creation' ? `tipo ${poll?.type}` :
      !definition ? `encuesta desconocida: ${question}` :
      !pollId ? 'sin id de encuesta' :
      !/^\d{8,20}@(c\.us|lid)$/.test(chatId) ? `chat no válido: ${chatId.split('@')[1] || '?'}` :
      !/^\d{8,20}@(c\.us|lid)$/.test(voterId) ? `votante no válido: ${voterId.split('@')[1] || '?'}` :
      !definition.options.includes(choice) ? (selected.length ? `opción no reconocida: ${choice}` : 'voto retirado') :
      null
    noteVote(pollKey, choice, reject)
    if (reject) return
    const syntheticId = 'delivery-poll:' + crypto.createHash('sha256')
      .update(JSON.stringify([pollId, voterId, choice])).digest('hex')
    const payload = await normalizeMessage({
      id: { _serialized: syntheticId }, from: voterId, fromMe: false,
      type: 'chat', body: choice,
      getContact: () => client.getContactById(voterId),
    })
    if (!payload) return noteVote(pollKey, choice, 'no se resolvió el teléfono del votante')
    if (chatId.endsWith('@c.us') && payload.from !== chatId.split('@')[0]) {
      return noteVote(pollKey, choice, 'votante distinto del chat')
    }
    if (chatId.endsWith('@lid') && voterId !== chatId) {
      const matches = await client.getContactLidAndPhone(chatId)
      const chatPhone = matches?.[0]?.pn?.split('@')[0]
      if (!chatPhone || payload.from !== chatPhone) return noteVote(pollKey, choice, 'votante distinto del chat')
    }
    payload.chat_id = chatId
    queuePayload(payload)
  })().catch(err => { lastError = `Voto de encuesta: ${err.message}`; console.error(lastError) })
})

function respond(res, status, body) {
  const data = Buffer.from(JSON.stringify(body))
  res.writeHead(status, { 'Content-Type': 'application/json', 'Content-Length': data.length, 'Cache-Control': 'no-store' })
  res.end(data)
}

function summary(chat) {
  const last = chat.lastMessage
  return {
    id: chat.id?._serialized || '',
    name: chat.name || chat.id?.user || 'Sin nombre',
    isGroup: !!chat.isGroup,
    unreadCount: chat.unreadCount || 0,
    timestamp: last?.timestamp || chat.timestamp || null,
    lastMessage: last ? (last.type === 'chat' ? last.body : `[${last.type || 'archivo'}]`) : '',
    lastFromMe: !!last?.fromMe,
  }
}

async function selectedChat(id) {
  if (!/^[^/]{1,100}@(c\.us|g\.us|lid)$/.test(id)) return null
  return await client.pupPage.evaluate(chatId => {
    const chat = window.require('WAWebCollections').Chat.getModelsArray()
      .find(item => item.id?._serialized === chatId)
    if (!chat) return null
    return {
      id: chatId,
      name: chat.formattedTitle || chat.name || chat.id?.user || 'Sin nombre',
      isGroup: chatId.endsWith('@g.us'),
      unreadCount: chat.unreadCount || 0,
      timestamp: chat.t || null,
    }
  }, id)
}

function messageId(message) {
  const stable = stableMessageId(message?.id)
  if (stable) return stable
  const id = message?.id?._serialized || message?.id?.toString?.()
  return typeof id === 'string' && id !== '[object Object]' ? id : null
}

function aliasesFor(chatId) {
  return chatAliases(chatId, id => client.getContactLidAndPhone(id))
}

async function sendAndConfirm(chatId, content, options, matchesCreated, expectedType, expectedBody, guard = {}) {
  // Antes de la guarda: entre su última lectura del chat y el envío no cabe otra espera.
  const aliases = await aliasesFor(chatId)
  return sendGuarded(guard, {
    typing: async () => {},
    latestId: async () => {
      const messages = await readChatMessages(client.pupPage, chatId, 1)
      return messages[messages.length - 1]?.id
    },
    send: async () => {
  let confirmCreated
  const created = new Promise(resolve => { confirmCreated = resolve })
  const onCreated = message => {
    const destination = message.to?._serialized || String(message.to || '')
    const id = messageId(message)
    if (message.fromMe && aliases.has(destination) && id && matchesCreated(message)) {
      rememberBounded(bridgeSent, id)
      confirmCreated({ id, ack: message.ack ?? null })
    }
  }
  client.on('message_create', onCreated)
  for (const id of aliases) noteBridgeSending(id, expectedType === 'chat' ? expectedBody : '')
  try {
    const startedAt = Math.floor(Date.now() / 1000)
    const sent = await client.sendMessage(chatId, content, {
      sendSeen: false, waitUntilMsgSent: true, ...options,
    })
    const sentId = messageId(sent)
    let confirmed = sentId ? { id: sentId, ack: sent.ack ?? null } : await Promise.race([
      created, new Promise(resolve => setTimeout(() => resolve(null), 3000)),
    ])
    if (!confirmed?.id) {
      confirmed = await client.pupPage.evaluate((ids, kind, body, since) => {
        const chats = window.require('WAWebCollections').Chat.getModelsArray()
          .filter(item => ids.includes(item.id?._serialized))
          const message = chats.flatMap(chat => chat.msgs?.getModelsArray?.() || [])
            .find(item => item.id?.fromMe && item.type === kind &&
              (kind === 'image' || kind === 'document' ? item.caption || item.body :
                kind === 'poll_creation' ? (item.pollName || item.body) : item.body) === body &&
              (item.t || 0) >= since)
        const rawId = message?.id?._serialized || message?.id?.toString?.()
        return rawId && rawId !== '[object Object]'
          ? { id: rawId, ack: message.ack ?? null } : null
      }, [...aliases], expectedType, expectedBody, startedAt)
    }
    if (!confirmed?.id) return null // Outcome unknown. Never retry automatically.
    rememberBounded(bridgeSent, confirmed.id)
    return confirmed
  } finally { client.off('message_create', onCreated) }
    },
  })
}

// Teléfono real de un chat individual; los @lid se resuelven con WhatsApp Web.
async function chatPhone(chatId) {
  if (chatId.endsWith('@c.us')) return chatId.split('@')[0]
  if (!chatId.endsWith('@lid')) return null
  const matches = await client.getContactLidAndPhone(chatId)
  return matches?.[0]?.pn?.split('@')[0] || null
}

async function prepareMediaSend() {
  // whatsapp-web.js spreads MediaData into the outgoing Msg. Its private
  // __x_id can replace the Msg ID and make image sends fail before creation.
  // Preserve that field for MediaData, but keep it out of the object spread.
  // See wwebjs/whatsapp-web.js#201922. Reapply after a Web page reload.
  await client.pupPage.evaluate(() => {
    const api = window.WWebJS
    if (api?.__zeroMediaIdPatch) return
    if (typeof api?.processMediaData !== 'function') {
      throw new Error('WhatsApp Web media processor unavailable')
    }
    const original = api.processMediaData
    api.processMediaData = async function (...args) {
      const mediaData = await original.apply(this, args)
      const id = Object.getOwnPropertyDescriptor(mediaData, '__x_id')
      if (id?.enumerable) {
        if (!id.configurable) throw new Error('WhatsApp Web media ID cannot be isolated')
        Object.defineProperty(mediaData, '__x_id', { ...id, enumerable: false })
      }
      return mediaData
    }
    api.__zeroMediaIdPatch = true
  })
}

const server = http.createServer(async (req, res) => {
  if (req.headers.authorization !== `Bearer ${secret}`) return respond(res, 401, { error: 'unauthorized' })
  const url = new URL(req.url, 'http://127.0.0.1')
  if (req.method === 'GET' && req.url === '/status') {
    return respond(res, 200, { state, qr: qrDataUrl, account, error: lastError, pendingInbound: pending.size, salesInbox })
  }
  if (req.method === 'GET' && req.url === '/diagnostics') {
    try {
      const recentChats = state === 'ready' ? await client.pupPage.evaluate(() => {
        const chats = window.require('WAWebCollections').Chat.getModelsArray()
        return chats.map(chat => {
          const messages = chat.msgs?.getModelsArray?.() || []
          const last = messages.sort((a, b) => (b.t || 0) - (a.t || 0))[0]
          return {
            kind: String(chat.id?._serialized || '').split('@')[1] || '',
            timestamp: chat.t || null,
            cached_messages: messages.length,
            last_message_at: last?.t || null,
            last_message_from_me: last?.id?.fromMe ?? null,
            last_message_kind: String(last?.from?._serialized || '').split('@')[1] || '',
            last_message_type: last?.type || null,
          }
        }).sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0)).slice(0, 10)
      }) : []
      return respond(res, 200, { state, messageEvents, voteEvents, forwardedMessages, pendingInbound: pending.size, recentEvents, recentChats })
    } catch (err) { return respond(res, 500, { error: err.message, messageEvents, forwardedMessages, recentEvents }) }
  }
  const mediaPath = url.pathname.match(/^\/chats\/([^/]+)\/media$/)
  if (req.method === 'GET' && mediaPath) {
    if (state !== 'ready') return respond(res, 503, { error: 'WhatsApp Web is not ready' })
    return servePhoto(client.pupPage, mediaPath[1], url.searchParams, res)
  }
  if (url.pathname === '/chats' || /^\/chats\/[^/]+\/messages$/.test(url.pathname)) {
    if (state !== 'ready') return respond(res, 503, { error: 'WhatsApp Web is not ready' })
    try {
      if (req.method === 'GET' && url.pathname === '/chats') {
        // getChats() serializes every chat, including groups. One stale group
        // can reject the whole list on current WhatsApp Web builds.
        const chats = await client.pupPage.evaluate(() =>
          window.require('WAWebCollections').Chat.getModelsArray()
            .map(chat => {
              const messages = chat.msgs?.getModelsArray?.() || []
              const last = messages.reduce((newest, msg) => !newest || (msg.t || 0) > (newest.t || 0) ? msg : newest, null)
              const id = chat.id?._serialized || ''
              return {
                id,
                name: chat.formattedTitle || chat.name || chat.id?.user || 'Sin nombre',
                isGroup: id.endsWith('@g.us'),
                unreadCount: chat.unreadCount || 0,
                timestamp: last?.t || chat.t || null,
                lastMessage: last ? (last.type === 'chat' ? String(last.body || '') : `[${last.type || 'archivo'}]`) : '',
                lastFromMe: !!last?.id?.fromMe,
              }
            })
        )
        return respond(res, 200, { chats: chats.sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0)).slice(0, 200) })
      }
      const match = url.pathname.match(/^\/chats\/([^/]+)\/messages$/)
      if (!match) return respond(res, 405, { error: 'method not allowed' })
      const chat = await selectedChat(decodeURIComponent(match[1]))
      if (!chat) return respond(res, 404, { error: 'Chat no encontrado' })
      if (req.method === 'GET') {
        const limit = Math.min(100, Math.max(1, Number(url.searchParams.get('limit')) || 50))
        const messages = await readChatMessages(client.pupPage, chat.id, limit)
        return respond(res, 200, { chat, messages })
      }
      if (req.method === 'POST') {
        let raw = ''
        for await (const chunk of req) {
          raw += chunk
          if (raw.length > 20000) return respond(res, 413, { error: 'Mensaje demasiado largo' })
        }
        const text = String(JSON.parse(raw).text || '').trim()
        if (!text || text.length > 4096) return respond(res, 400, { error: 'Mensaje inválido' })
        // El panel ya registra esta respuesta y pausa el chat: no se reenvía como del dueño.
        // sendAndConfirm marca el envío como propio y lo confirma aunque
        // sendMessage devuelva undefined; sin confirmación responde 202, no 502.
        const out = await sendInboxReply(jidText(chat.id), text, { sendAndConfirm, resolvePhone: chatPhone })
        return respond(res, out.status, out.body)
      }
      return respond(res, 405, { error: 'method not allowed' })
    } catch (err) {
      console.error('WhatsApp Web inbox:', err)
      return respond(res, 502, { error: 'No se pudo consultar WhatsApp Web' })
    }
  }
  if (req.method === 'POST' && req.url === '/replay-latest') {
    if (state !== 'ready') return respond(res, 503, { error: 'WhatsApp Web is not ready' })
    try {
      const message = await client.pupPage.evaluate(() => {
        const chats = window.require('WAWebCollections').Chat.getModelsArray()
        const messages = chats.flatMap(chat => chat.msgs?.getModelsArray?.() || [])
        const latest = messages.filter(msg => !msg.id?.fromMe && msg.type === 'chat')
          .sort((a, b) => (b.t || 0) - (a.t || 0))[0]
        if (!latest) return null
        return { id: latest.id?._serialized || latest.id?.id || null, from: latest.from?._serialized,
          fromMe: latest.id?.fromMe, type: latest.type, body: latest.body, timestamp: latest.t }
      })
      if (message && !message.id && message.from && message.body && message.timestamp) {
        message.id = 'replay-' + crypto.createHash('sha256')
          .update(JSON.stringify([message.from, message.timestamp, message.body])).digest('hex')
      }
      if (!message || !message.id || !message.from || (Date.now() / 1000 - message.timestamp) > 1800) {
        return respond(res, 409, { error: 'No recent inbound message to replay',
          found: !!message, id_present: !!message?.id, from_present: !!message?.from,
          body_chars: message?.body?.length || 0,
          age_seconds: message?.timestamp ? Math.round(Date.now() / 1000 - message.timestamp) : null })
      }
      const delivered = await forwardMessage(message)
      return respond(res, delivered ? 200 : 502, { delivered, error: delivered ? null : lastError })
    } catch (err) {
      lastError = `Replay: ${err.message}`
      return respond(res, 502, { error: lastError })
    }
  }
  if (req.method === 'POST' && (req.url === '/send-group' || req.url === '/send-catalog-image' ||
                                req.url === '/send-catalog-video' ||
                                req.url === '/send-catalog-document' ||
                                req.url === '/send-delivery-poll' || req.url === '/send-poll')) {
    if (state !== 'ready') return respond(res, 503, { error: 'WhatsApp Web is not ready' })
    let raw = ''
    for await (const chunk of req) {
      raw += chunk
      if (raw.length > 20000) return respond(res, 413, { error: 'too large' })
    }
    try {
      const body = JSON.parse(raw)
      if (req.url === '/send-group') {
        const groupId = String(body.group_id || '')
        const text = String(body.text || '').trim()
        if (!/^[0-9-]{8,40}@g\.us$/.test(groupId) || !text || text.length > 4096) {
          return respond(res, 400, { error: 'invalid group or text' })
        }
        const group = await selectedChat(groupId)
        if (!group?.isGroup) return respond(res, 404, { error: 'group not found on this account' })
        const result = await sendAndConfirm(groupId, text, {}, message =>
          message.type === 'chat' && message.body === text, 'chat', text)
        if (result?.id) rememberBounded(bridgeSent, result.id)
        return result ? respond(res, 200, result)
          : respond(res, 502, { error: 'Group send outcome uncertain; review chat before retry' })
      }
      if (req.url === '/send-delivery-poll' || req.url === '/send-poll') {
        if (!actsFor(clientId, 'losetaschile')) return respond(res, 403, { error: 'poll not allowed for this account' })
        const number = String(body.to || '').replace(/\D/g, '')
        const chatId = String(body.chat_id || `${number}@c.us`)
        if (!/^\d{8,15}$/.test(number) || !/^\d{8,20}@(c\.us|lid)$/.test(chatId) ||
            (chatId.endsWith('@c.us') && chatId.split('@')[0] !== number)) {
          return respond(res, 400, { error: 'invalid poll recipient' })
        }
        const pollKey = req.url === '/send-delivery-poll' ? 'delivery' : String(body.poll_key || '')
        const definition = polls[pollKey]
        if (!definition) return respond(res, 400, { error: 'invalid poll type' })
        const poll = new Poll(definition.question, definition.options, { allowMultipleAnswers: false })
        const result = await sendAndConfirm(chatId, poll, {}, message =>
          message.type === 'poll_creation' &&
          (message.pollName === definition.question || message.body === definition.question),
        'poll_creation', definition.question, body)
        return result ? respond(res, 200, result)
          : respond(res, 502, { error: 'Poll send outcome uncertain; review chat before retry' })
      }
      if (req.url === '/send-catalog-document') {
        if (!actsFor(clientId, 'losetaschile')) return respond(res, 403, { error: 'catalog document not allowed for this account' })
        const number = String(body.to || '').replace(/\D/g, '')
        const chatId = String(body.chat_id || `${number}@c.us`)
        const category = String(body.category || '')
        const prices = body.prices
        if (!/^\d{8,15}$/.test(number) || !/^\d{8,20}@(c\.us|lid)$/.test(chatId) ||
            (chatId.endsWith('@c.us') && chatId.split('@')[0] !== number) ||
            !CATALOGS[category] || !prices || typeof prices !== 'object' || Array.isArray(prices)) {
          return respond(res, 400, { error: 'invalid catalog document request' })
        }
        // static_pdf: el backend ya comprobó que los precios impresos coinciden con la lista.
        const staticFile = body.static_pdf === true ? CATALOG_PDFS[category] : null
        const pdf = staticFile ? fs.readFileSync(path.resolve(catalogDir, staticFile))
          : await makeCatalogPdf(client.pupBrowser, category, prices, catalogDir)
        const caption = CATALOGS[category].title
        const filename = category === 'bordes' ? 'catalogo-bordes-de-piscina.pdf' : 'catalogo-pastelones.pdf'
        const media = new MessageMedia('application/pdf', pdf.toString('base64'), filename)
        await prepareMediaSend()
        const result = await sendAndConfirm(chatId, media,
          { caption, sendMediaAsDocument: true }, message =>
            message.type === 'document' && (message.caption === caption ||
              message._data?.caption === caption || message.filename === filename),
          'document', caption, body)
        return result ? respond(res, 200, result)
          : respond(res, 502, { error: 'Catalog document outcome uncertain; review chat before retry' })
      }
      if (req.url === '/send-catalog-video') {
        if (!actsFor(clientId, 'losetaschile')) return respond(res, 403, { error: 'catalog video not allowed for this account' })
        const number = String(body.to || '').replace(/\D/g, '')
        const chatId = String(body.chat_id || `${number}@c.us`)
        const video = String(body.video || '')
        const caption = String(body.caption || '').trim()
        if (!/^\d{8,15}$/.test(number) || !/^\d{8,20}@(c\.us|lid)$/.test(chatId) ||
            (chatId.endsWith('@c.us') && chatId.split('@')[0] !== number) ||
            !catalogVideos.has(video) || !caption || caption.length > 1024) {
          return respond(res, 400, { error: 'invalid recipient, catalog video or caption' })
        }
        const media = MessageMedia.fromFilePath(path.resolve(catalogDir, video))
        await prepareMediaSend()
        const result = await sendAndConfirm(chatId, media, { caption }, message =>
          message.type === 'video' && (message.caption === caption ||
            message._data?.caption === caption), 'video', caption, body)
        return result ? respond(res, 200, result)
          : respond(res, 502, { error: 'Video send outcome uncertain; review chat before retry' })
      }
      const number = String(body.to || '').replace(/\D/g, '')
      const chatId = String(body.chat_id || `${number}@c.us`)
      const image = String(body.image || '')
      const caption = String(body.caption || '').trim()
      if (!/^\d{8,15}$/.test(number) || !/^\d{8,20}@(c\.us|lid)$/.test(chatId) ||
          (chatId.endsWith('@c.us') && chatId.split('@')[0] !== number) ||
          !catalogImages.has(image) || !caption || caption.length > 1024) {
        return respond(res, 400, { error: 'invalid recipient, catalog image or caption' })
      }
      const imagePath = path.resolve(catalogDir, image)
      const media = MessageMedia.fromFilePath(imagePath)
      await prepareMediaSend()
      const result = await sendAndConfirm(chatId, media, { caption }, message =>
        message.type === 'image' && (message.caption === caption ||
          message._data?.caption === caption), 'image', caption, body)
      return result ? respond(res, 200, result)
        : respond(res, 502, { error: 'Image send outcome uncertain; review chat before retry' })
    } catch (err) {
      lastError = err.message
      return respond(res, 502, { error: `WhatsApp Web send failed: ${err.message}` })
    }
  }
  if (req.method !== 'POST' || req.url !== '/send') return respond(res, 404, { error: 'not found' })
  if (state !== 'ready') return respond(res, 503, { error: 'WhatsApp Web is not ready' })
  let raw = ''
  for await (const chunk of req) {
    raw += chunk
    if (raw.length > 20000) return respond(res, 413, { error: 'too large' })
  }
  try {
    const body = JSON.parse(raw)
    const number = String(body.to || '').replace(/\D/g, '')
    const text = String(body.text || '').trim()
    const chatId = body.chat_id || `${number}@c.us`
    if (!/^\d{8,15}$/.test(number) || !text || text.length > 4096) {
      return respond(res, 400, { error: 'invalid recipient or text' })
    }
    if (!/^\d{8,20}@(c\.us|lid)$/.test(chatId)) {
      return respond(res, 400, { error: 'invalid chat id' })
    }
    const typingMs = safeTypingMs(body.typing_ms)
    // Antes de la guarda: entre su última lectura del chat y el envío no cabe otra espera.
    const aliases = await aliasesFor(chatId)
    return await sendGuarded(body, {
      typing: async () => {
    if (typingMs > 0) {
      // Best-effort: a typing failure must never block the message itself.
      try {
        const chat = await client.getChatById(chatId)
        await chat.sendStateTyping()
        await new Promise(resolve => setTimeout(resolve, typingMs))
      } catch (err) {
        console.error(`typing indicator failed: ${err.message}`)
      }
    }
      },
      latestId: async () => {
        const messages = await readChatMessages(client.pupPage, chatId, 1)
        return messages[messages.length - 1]?.id
      },
      send: async () => {
    // This library can resolve sendMessage() with undefined after the message was
    // created in WhatsApp. Listen before sending so that result is not lost.
    let confirmCreated
    const created = new Promise(resolve => { confirmCreated = resolve })
    const onCreated = message => {
      const destination = message.to?._serialized || String(message.to || '')
      const id = messageId(message)
      if (message.fromMe && message.type === 'chat' && message.body === text &&
          aliases.has(destination) && id) {
        rememberBounded(bridgeSent, id)
        confirmCreated({ id, ack: message.ack ?? null })
      }
    }
    client.on('message_create', onCreated)
    for (const id of aliases) noteBridgeSending(id, text)
    try {
      const startedAt = Math.floor(Date.now() / 1000)
      const sent = await client.sendMessage(chatId, text, {
        sendSeen: false, waitUntilMsgSent: true,
        linkPreview: body.link_preview !== false,
      })
      const sentId = messageId(sent)
      let confirmed = sentId ? { id: sentId, ack: sent.ack ?? null } : await Promise.race([
        created, new Promise(resolve => setTimeout(() => resolve(null), 3000)),
      ])
      if (!confirmed?.id) {
        confirmed = await client.pupPage.evaluate((ids, body, since) => {
          const chats = window.require('WAWebCollections').Chat.getModelsArray()
            .filter(item => ids.includes(item.id?._serialized))
          const message = chats.flatMap(chat => chat.msgs?.getModelsArray?.() || [])
            .find(item => item.id?.fromMe && item.type === 'chat' &&
              item.body === body && (item.t || 0) >= since)
          const rawId = message?.id?._serialized || message?.id?.toString?.()
          return rawId && rawId !== '[object Object]'
            ? { id: rawId, ack: message.ack ?? null } : null
        }, [...aliases], text, startedAt)
      }
      if (!confirmed?.id) return respond(res, 502, { error: 'WhatsApp Web no confirmó el envío' })
      rememberBounded(bridgeSent, confirmed.id)
      return respond(res, 200, { id: confirmed.id, ack: confirmed.ack ?? null })
    } finally { client.off('message_create', onCreated) }
      },
    })
  } catch (err) {
    lastError = err.message
    return respond(res, 502, { error: `WhatsApp Web send failed: ${err.message}` })
  }
})

server.listen(port, host, () => console.log(`WhatsApp bridge listening on ${host}:${port}`))
watchReadiness()
client.initialize().catch(err => { state = 'error'; lastError = err.message; console.error(err); watchReadiness() })
if (pending.size) void drainPending()
setInterval(() => { if (pending.size) void drainPending() }, 10000).unref()
