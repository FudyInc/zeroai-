'use strict'

const CHAT_ID = /^\d[\d-]{7,39}@(c\.us|lid|g\.us)$/
const MESSAGE_ID = /^(true|false)_[^_\s]+@[a-z.]+_[A-Za-z0-9]+(_[^\s]+)?$/
const GONE = 'Esta foto ya no está disponible en WhatsApp'
const SLOW = 'WhatsApp tardó demasiado en entregar la foto; intenta de nuevo'
const PAGE_GRACE_MS = 3000 // margen si la página ni siquiera atiende su propio límite

// Lee una foto de UN chat. Como en chat-history.js, se usa el modelo vivo y no
// getChatById. El mensaje se busca dentro de ese chat: si no está cargado se pide
// por id, y solo vale cuando el propio mensaje declara que es de ese chat.
// Devuelve { status: 200, data: Buffer } o { status, error }; nunca escribe en disco.
async function readChatPhoto(page, chatId, messageId, { maxBytes, timeoutMs, graceMs = PAGE_GRACE_MS }) {
  if (!CHAT_ID.test(chatId) || typeof messageId !== 'string' ||
      messageId.length > 200 || !MESSAGE_ID.test(messageId)) {
    return { status: 400, error: 'Consulta de foto inválida' }
  }
  if (![maxBytes, timeoutMs].every(n => Number.isSafeInteger(n) && n > 0)) {
    return { status: 400, error: 'Límites de foto inválidos' }
  }
  const reading = page.evaluate(async ({ chatId, messageId, maxBytes, timeoutMs }) => {
    const { Chat, Msg } = window.require('WAWebCollections')
    const chat = Chat.getModelsArray().find(item => item.id?._serialized === chatId)
    if (!chat) return { status: 404 }
    const remoteOf = id => typeof id?.remote === 'string' ? id.remote :
      id?.remote?._serialized || (id?.remote?.user && id?.remote?.server
        ? `${id.remote.user}@${id.remote.server}` : '')
    // Mismo id que entrega la lista de mensajes (chat-history.js::idOf).
    const idOf = item => {
      const id = item?.id
      if (typeof id === 'string') return id
      if (typeof id?._serialized === 'string') return id._serialized
      if (typeof id?.$1 === 'string') return id.$1
      return typeof id?.fromMe === 'boolean' && remoteOf(id) && id.id
        ? `${id.fromMe}_${remoteOf(id)}_${id.id}` : null
    }
    const chatOf = item => typeof item?.id === 'string' ? item.id.split('_')[1] : remoteOf(item?.id)

    const controller = new AbortController()
    let timer
    const expired = new Promise(resolve => {
      timer = setTimeout(() => { resolve({ status: 504 }); controller.abort() }, timeoutMs)
    })
    const read = async () => {
      let msg = chat.msgs.getModelsArray().find(item => idOf(item) === messageId)
      if (!msg) {
        // Un id que WhatsApp no reconoce es una foto que no está, no una falla.
        const found = await Promise.resolve(Msg.getMessagesById([messageId])).catch(() => null)
        msg = found?.messages?.find(item => idOf(item) === messageId && chatOf(item) === chatId)
      }
      if (!msg) return { status: 404 }
      if (msg.type === 'revoked') return { status: 404 } // borrada para todos
      if (msg.type !== 'image') return { status: 415 }
      if (Number(msg.size) > maxBytes) return { status: 413 }
      const stage = () => String(msg.mediaData?.mediaStage || '')
      if (!msg.mediaData || stage() === 'REUPLOADING') return { status: 404 }
      try {
        if (stage() !== 'RESOLVED') {
          // Esta descarga no se puede abortar: un reintento espera la misma, no suma otra.
          const inFlight = window.__zeroPhotoDownloads ||= new Map()
          if (!inFlight.has(messageId)) {
            inFlight.set(messageId, Promise.resolve(
              msg.downloadMedia({ downloadEvenIfExpensive: true, rmrReason: 1 })
            ).finally(() => inFlight.delete(messageId)))
          }
          await inFlight.get(messageId)
        }
        if (stage().includes('ERROR') || stage() === 'FETCHING') return { status: 404 }
        if (controller.signal.aborted) return { status: 504 }
        if (!msg.directPath || !msg.mediaKey) return { status: 404 }
        const qpl = { addAnnotations() { return this }, addPoint() { return this } }
        const bytes = await window.require('WAWebDownloadManager').downloadManager
          .downloadAndMaybeDecrypt({
            directPath: msg.directPath, encFilehash: msg.encFilehash, filehash: msg.filehash,
            mediaKey: msg.mediaKey, mediaKeyTimestamp: msg.mediaKeyTimestamp,
            type: msg.type, signal: controller.signal, downloadQpl: qpl,
          })
        const size = bytes?.byteLength ?? bytes?.size
        if (!size) return { status: 404 }
        // WhatsApp no siempre informa el tamaño: se mide antes de sacarla de la página.
        if (size > maxBytes) return { status: 413 }
        return { status: 200, data: await window.WWebJS.arrayBufferToBase64Async(bytes) }
      } catch (err) {
        if ([404, 410].includes(err?.status) || stage().includes('ERROR')) return { status: 404 }
        throw err
      }
    }
    try { return await Promise.race([read(), expired]) } finally { clearTimeout(timer) }
  }, { chatId, messageId, maxBytes, timeoutMs })

  let timer
  const stuck = new Promise(resolve => {
    timer = setTimeout(resolve, timeoutMs + graceMs, { status: 504 })
  })
  let result
  try { result = await Promise.race([reading, stuck]) } finally { clearTimeout(timer) }
  if (result.status === 200) return { status: 200, data: Buffer.from(result.data, 'base64') }
  return {
    status: result.status,
    error: { 404: GONE, 413: 'La foto supera el tamaño permitido',
             415: 'Este mensaje no es una foto', 504: SLOW }[result.status],
  }
}

// GET /chats/:id/media?message_id=&max_bytes=&timeout_ms= (los topes vienen de zero/config.py)
async function servePhoto(page, encodedChatId, params, res) {
  const send = (status, type, data) => {
    res.writeHead(status, { 'Content-Type': type, 'Content-Length': data.length, 'Cache-Control': 'no-store' })
    res.end(data)
  }
  const fail = (status, error) => send(status, 'application/json', Buffer.from(JSON.stringify({ error })))
  try {
    const photo = await readChatPhoto(page, decodeURIComponent(encodedChatId), params.get('message_id'),
      { maxBytes: Number(params.get('max_bytes')), timeoutMs: Number(params.get('timeout_ms')) })
    if (photo.status !== 200) return fail(photo.status, photo.error)
    // Bytes sin tipo: quien los publica (zero/whatsapp_web.py) lo decide por el contenido.
    send(200, 'application/octet-stream', photo.data)
  } catch (err) {
    console.error('WhatsApp Web foto:', err.message)
    fail(502, 'No se pudo consultar WhatsApp Web')
  }
}

module.exports = { readChatPhoto, servePhoto }
