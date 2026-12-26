'use strict'

const assert = require('node:assert/strict')
const { recentInbound, recoveryWindow, readCachedInbound, withStableIds } = require('./recovery')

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

// Ids como los entrega hoy WhatsApp Web: sin `_serialized`.
const lid = '123456789@lid'
const chat = (id, msgs) => ({ id: { _serialized: id }, msgs: { getModelsArray: () => msgs } })
const msg = (id, t, type = 'chat') => ({ id, t, type, body: 'x' })
global.window = { require: () => ({ Chat: { getModelsArray: () => [
  chat(lid, [msg({ fromMe: true, id: 'AAA1' }, 900), msg({ fromMe: false, $1: `false_${lid}_BBB2` }, 950),
    msg({ fromMe: false, remote: { user: '123456789', server: 'lid' }, id: 'CCC3' }, 960),
    msg(`false_${lid}_DDD4`, 970), msg({ fromMe: false, id: 'EEE5' }, 100),
    msg({ fromMe: false }, 980), msg({ fromMe: false, id: 'FFF6' }, 981, 'e2e_notification')]),
  chat('987654321@lid', [msg({ fromMe: false, id: 'GGG7' }, 950), msg('true_987654321@lid_HHH8', 990)]),
  chat('123-456@g.us', [msg({ fromMe: false, id: 'III9' }, 950)]),
] } }) }
const { messages: rescued, withoutId } = withStableIds(readCachedInbound(500))
delete global.window
assert.equal(withoutId, 1)
assert.deepEqual(recentInbound(rescued, 1000, 500).map(m => [m.id, m.from]),
  ['BBB2', 'CCC3', 'DDD4'].map(id => [`false_${lid}_${id}`, lid]))
console.log('recovery selection OK')
