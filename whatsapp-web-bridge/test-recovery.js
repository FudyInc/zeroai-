'use strict'

const assert = require('node:assert/strict')
const { recentInbound, recoveryWindow, canForward, RECOVERY_DELAYS_MS, READY_GRACE_MS } = require('./recovery')
const { stableMessageId } = require('./message-id')

const now = 10000
const messages = [
  { id: 'old', from: '56911111111@c.us', fromMe: false, timestamp: 1000 },
  { id: 'newer', from: '56911111111@lid', fromMe: false, timestamp: 9999 },
  { id: 'outbound', from: '56911111111@lid', fromMe: true, timestamp: 9998 },
  { id: 'group', from: '123456789@g.us', fromMe: false, timestamp: 9997 },
  { id: 'earlier', from: '56911111111@c.us', fromMe: false, timestamp: 9990 },
  { id: 'newer', from: '56911111111@lid', fromMe: false, timestamp: 9999 },
  { id: 'future', from: '56911111111@lid', fromMe: false, timestamp: 10090 },
  { id: 'answered', from: '56911111111@lid', fromMe: false,
    timestamp: 9995, lastOutgoingTimestamp: 9996 },
  { id: 'unanswered', from: '56911111111@lid', fromMe: false,
    timestamp: 9997, lastOutgoingTimestamp: 9996 },
  { id: 'same-second', from: '56911111111@lid', fromMe: false,
    timestamp: 9996, lastOutgoingTimestamp: 9996 },
]

assert.deepEqual(recentInbound(messages, now).map(message => message.id),
  ['earlier', 'same-second', 'unanswered', 'newer'])
assert.deepEqual(recentInbound(messages, now, 7200, 1).map(message => message.id), ['newer'])
assert.deepEqual(recentInbound(null, now), [])

// PC apagado de 10:49 a 18:21 (2026-12-25): lo escrito a las 10:58 se rescata con 12 h.
const apagado = [
  { id: 'sin-respuesta', from: '56911111111@lid', fromMe: false, timestamp: 100000 - 26600,
    lastOutgoingTimestamp: 100000 - 27200 },
  { id: 'ya-respondido', from: '56922222222@lid', fromMe: false, timestamp: 100000 - 26600,
    lastOutgoingTimestamp: 100000 - 60 },
  { id: 'ayer', from: '56933333333@lid', fromMe: false, timestamp: 100000 - 50000 },
]
assert.deepEqual(recentInbound(apagado, 100000).map(message => message.id), [])
assert.deepEqual(recentInbound(apagado, 100000, recoveryWindow('43200')).map(message => message.id),
  ['sin-respuesta'])
assert.equal(recoveryWindow(undefined), 1800)
assert.equal(recoveryWindow('abc'), 1800)

// 2026-12-26: sin `_serialized` el id quedaba vacío y el rescate no recuperaba nada en todo
// diciembre. Con las piezas de la llave, el id se arma igual que en los mensajes en vivo.
const sinSerialized = { fromMe: false, remote: '11111111111111@lid', id: '3EB0ABCDEF123456' }
const id = stableMessageId(sinSerialized)
assert.equal(id, 'false_11111111111111@lid_3EB0ABCDEF123456')
assert.deepEqual(recentInbound([{ id, from: '11111111111111@lid', fromMe: false, timestamp: 9000 }], now, 43200)
  .map(message => message.id), [id])
assert.deepEqual(recentInbound([{ id: stableMessageId({}) || '', from: '11111111111111@lid',
  fromMe: false, timestamp: 9000 }], now, 43200), [])

// La cola espera a WhatsApp listo; el rescate se reintenta hasta 5 minutos después.
assert.equal(canForward('ready', READY_GRACE_MS), true)
assert.equal(canForward('ready', 2000), false)  // 2 s tras arrancar: el caso del 26-12
assert.equal(canForward('ready', NaN), false)
for (const state of ['starting', 'connecting', 'scan_qr', 'disconnected']) {
  assert.equal(canForward(state, 10 * READY_GRACE_MS), false)
}
assert.ok(RECOVERY_DELAYS_MS.length >= 3 && Math.max(...RECOVERY_DELAYS_MS) >= 120000)
console.log('recovery selection OK')
