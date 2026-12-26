'use strict'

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

// Reintentos del rescate tras `ready`: la sincronización de chats puede tardar minutos.
const RECOVERY_DELAYS_MS = [5000, 30000, 120000, 300000]

// La cola entrante solo se entrega al backend con WhatsApp listo y tras un margen: justo en
// `ready` los chats pueden no haber sincronizado y el backend no logra verificar el mensaje.
const READY_GRACE_MS = 20000

function canForward(state, msSinceReady) {
  return state === 'ready' && Number.isFinite(msSinceReady) && msSinceReady >= READY_GRACE_MS
}

module.exports = { recentInbound, recoveryWindow, canForward, RECOVERY_DELAYS_MS, READY_GRACE_MS }
