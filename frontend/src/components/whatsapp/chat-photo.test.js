import { test } from 'node:test'
import assert from 'node:assert/strict'
import { isPhotoType, photoLabel, photoReason } from './chat-photo.js'

test('solo acepta los formatos del contrato', () => {
  for (const type of ['image/jpeg', 'image/png', 'image/webp', 'IMAGE/JPEG; charset=binary']) assert.equal(isPhotoType(type), true, type)
  for (const type of ['text/html', 'image/svg+xml', 'application/json', '', undefined]) assert.equal(isPhotoType(type), false, String(type))
})

test('el motivo del backend se muestra tal cual', () => {
  assert.equal(photoReason({ status: 503, message: 'WhatsApp está sin conexión' }), 'WhatsApp está sin conexión')
})

test('una ruta que no existe no se presenta como foto perdida', () => {
  assert.equal(photoReason({ status: 404, message: 'Not Found' }), 'El servidor todavía no entrega fotos.')
  assert.equal(photoReason({ status: 404, message: 'La foto ya no está en WhatsApp' }), 'La foto ya no está en WhatsApp')
})

test('sin respuesta del servidor no se filtra el error en inglés del navegador', () => {
  assert.equal(photoReason(new TypeError('Failed to fetch')), 'No hubo respuesta del servidor.')
  assert.equal(photoReason({ reason: 'El archivo recibido no es una foto.' }), 'El archivo recibido no es una foto.')
})

test('la etiqueta distingue quién la envió', () => {
  assert.equal(photoLabel(true, '14:05'), 'Foto enviada a las 14:05')
  assert.equal(photoLabel(false, ''), 'Foto recibida')
})
