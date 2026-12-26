import { test } from 'node:test'
import assert from 'node:assert/strict'
import { avisoCobertura, conversaciones, estadoWhatsapp, proveedorDeCorreo, retornoMeta, telefono } from './conectar.js'

test('retornoMeta distingue permiso, cancelación y visita normal', () => {
  assert.deepEqual(retornoMeta('?code=a&state=b'), { code: 'a', state: 'b' })
  assert.deepEqual(retornoMeta('?error=access_denied&state=b'), { cancelado: true })
  assert.equal(retornoMeta('?code=a'), null)
  assert.equal(retornoMeta(''), null)
})

test('estadoWhatsapp: solo «listo» cuando el número guardado es el vinculado', () => {
  assert.equal(estadoWhatsapp({ state: 'ready', vinculado: true, numero: '1' }).clave, 'listo')
  assert.equal(estadoWhatsapp({ state: 'ready', vinculado: false, numero: null }).clave, 'confirmando')
  assert.equal(estadoWhatsapp({ state: 'ready', vinculado: false, numero: '1' }).clave, 'otro_numero')
  assert.equal(estadoWhatsapp({ state: 'scan_qr', qr: 'data:' }).clave, 'qr')
  assert.equal(estadoWhatsapp({ state: 'scan_qr', qr: null }).clave, 'espera')
  assert.equal(estadoWhatsapp({ state: 'sin_iniciar' }).clave, 'inicio')
  assert.equal(estadoWhatsapp(undefined).clave, 'cargando')
})

test('proveedorDeCorreo reconoce el dominio y deja elegir en uno propio', () => {
  const ps = [{ id: 'google', dominios: ['gmail.com'] }]
  assert.equal(proveedorDeCorreo(' Yo@GMAIL.com ', ps).id, 'google')
  assert.equal(proveedorDeCorreo('yo@negocio.cl', ps), null)
  assert.equal(proveedorDeCorreo('yo', ps), null)
})

test('telefono y conversaciones', () => {
  assert.equal(telefono('56911112222'), '+56 9 1111 2222')
  assert.equal(telefono('5491112345678'), '+5491112345678')
  assert.equal(conversaciones(1), '1 conversación')
  assert.equal(conversaciones(0), '0 conversaciones')
})

test('avisoCobertura calla solo si de verdad alcanza', () => {
  assert.equal(avisoCobertura({ alcanza: true }), null)
  assert.match(avisoCobertura({ alcanza: false, saldo_usd: 5, necesario_usd: 9, reserva_usd: 5, conversaciones_asignadas: 80 }), /no cubre las 80/)
  assert.match(avisoCobertura({ alcanza: null, saldo_usd: null }), /No sé cuánto/)
  assert.match(avisoCobertura({ alcanza: null, saldo_usd: 20 }), /medidas/)
})
