'use strict'

const { stableMessageId } = require('./message-id')
const { isCustomerMessageType } = require('./customer-message')

const CHAT_ID = /^\d{8,20}@(c\.us|lid)$/

function recentInbound(messages, nowSeconds, maxAgeSeconds = 1800,
                       limit = Number.MAX_SAFE_INTEGER) {
  const seen = new Set()
  return (Array.isArray(messages) ? messages : [])
    .filter(message => {
      if (!message || message.fromMe || typeof message.id !== 'string' || !message.id ||
          typeof message.from !== 'string' || !CHAT_ID.test(message.from) ||
          !Number.isFinite(message.timestamp) ||
          message.timestamp < nowSeconds - maxAgeSeconds ||
          message.timestamp > nowSeconds + 60 || seen.has(message.id)) return false
      if (Number.isFinite(message.lastOutgoingTimestamp) &&
          message.timestamp < message.lastOutgoingTimestamp) return false
      seen.add(message.id)
      return true
    })
    .sort((a, b) => a.timestamp - b.timestamp)
    .slice(-limit)
}

// Ventana de rescate en segundos; un valor ausente o inválido deja los 30 minutos de siempre.
function recoveryWindow(raw) {
  const seconds = Number(raw)
  return Number.isFinite(seconds) && seconds > 0 ? seconds : 1800
}

// Corre dentro de la página: autocontenida. Devuelve las partes del id por separado porque
// WhatsApp Web ya no siempre trae `_serialized`; con solo ese campo no se rescataba nada.
function readCachedInbound(since) {
  const jid = value => typeof value === 'string' ? value
    : value?._serialized || (value?.user && value?.server ? `${value.user}@${value.server}` : '')
  const isMine = msg => typeof msg.id === 'string' ? msg.id.startsWith('true_') : !!msg.id?.fromMe
  return window.require('WAWebCollections').Chat.getModelsArray()
    .map(chat => ({ chat, chatId: jid(chat.id) }))
    .filter(({ chatId }) => /^\d{8,20}@(c\.us|lid)$/.test(chatId))
    .flatMap(({ chat, chatId }) => {
      const messages = chat.msgs?.getModelsArray?.() || []
      const lastOutgoingTimestamp = messages.reduce((latest, msg) =>
        isMine(msg) ? Math.max(latest, msg.t || 0) : latest, 0)
      return messages.filter(msg => !isMine(msg) && (msg.t || 0) >= since).map(msg => ({
        rawId: typeof msg.id === 'string' ? msg.id : {
          _serialized: msg.id?._serialized, $1: msg.id?.$1, fromMe: msg.id?.fromMe,
          remote: jid(msg.id?.remote) || chatId, id: msg.id?.id },
        // En un chat individual el remitente es el propio chat.
        from: chatId, fromMe: false, timestamp: msg.t || 0, type: msg.type || '',
        body: msg.type === 'chat' ? String(msg.body || '') : '', lastOutgoingTimestamp,
      }))
    })
}

// El mismo id que usa el mensaje en vivo: así el backend descarta lo que ya procesó.
function withStableIds(raw) {
  const customer = raw.filter(message => isCustomerMessageType(message.type))
  const messages = customer.map(({ rawId, ...message }) => ({ ...message, id: stableMessageId(rawId) || '' }))
    .filter(message => message.id)
  return { messages, withoutId: customer.length - messages.length }
}

module.exports = { recentInbound, recoveryWindow, readCachedInbound, withStableIds }
