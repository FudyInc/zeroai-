import { test } from 'node:test'
import assert from 'node:assert/strict'
import { previewText, dayLabel, listTime, startsGroup, initials, chatPhone, receipt } from './web-style.js'

const now = new Date(2026, 11, 19, 15, 30)

test('los adjuntos del puente se leen como en WhatsApp', () => {
  assert.equal(previewText('[ptt]'), 'Mensaje de voz')
  assert.equal(previewText('[revoked]'), 'Se eliminó este mensaje')
  assert.equal(previewText('[algo_nuevo]'), 'Archivo')
  assert.equal(previewText('Hola [image]'), 'Hola [image]')
  assert.equal(previewText(null), '')
})

test('separador de día: Hoy, Ayer, día de la semana y fecha', () => {
  assert.equal(dayLabel(new Date(2026, 11, 19, 0, 5), now), 'Hoy')
  assert.equal(dayLabel(new Date(2026, 11, 18, 23, 59), now), 'Ayer')
  assert.equal(dayLabel(new Date(2026, 11, 15, 10), now), 'Martes')
  assert.equal(dayLabel(new Date(2026, 10, 3, 10), now), '03-11-2026')
})

test('hora de la lista: hora de hoy o etiqueta del día', () => {
  assert.equal(listTime(new Date(2026, 11, 19, 9, 4), now), '09:04')
  assert.equal(listTime(new Date(2026, 11, 18, 9, 4), now), 'Ayer')
})

test('agrupa mensajes seguidos del mismo autor y día', () => {
  const t = Date.UTC(2026, 11, 19, 15) / 1000
  const a = { fromMe: false, author: null, timestamp: t }
  assert.equal(startsGroup(a, null), true)
  assert.equal(startsGroup({ ...a, timestamp: t + 60 }, a), false)
  assert.equal(startsGroup({ ...a, fromMe: true }, a), true)
  assert.equal(startsGroup({ ...a, author: 'x@c.us' }, a), true)
  assert.equal(startsGroup({ ...a, timestamp: t + 3 * 86400 }, a), true)
})

test('iniciales solo con nombre real', () => {
  assert.equal(initials('Losetas Diego'), 'LD')
  assert.equal(initials('VENDIDOS'), 'V')
  assert.equal(initials('••• 0269'), '')
  assert.equal(initials('Grupo sin nombre'), '')
})

test('número del encabezado solo para @c.us', () => {
  assert.equal(chatPhone('56900000001@c.us'), '+56 9 0000 0001')
  assert.equal(chatPhone('5491100000000@c.us'), '+5491100000000')
  assert.equal(chatPhone('123456@lid'), '')
  assert.equal(chatPhone('120363@g.us'), '')
})

test('checks solo con ack conocido', () => {
  assert.equal(receipt(3).kind, 'read')
  assert.equal(receipt(2).kind, 'delivered')
  assert.equal(receipt(null), null)
  assert.equal(receipt(undefined), null)
  assert.equal(receipt('3').kind, 'read')
})
