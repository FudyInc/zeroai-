import { test } from 'node:test'
import assert from 'node:assert/strict'
import { SECCIONES, esSeccion, whatsappConectado, conteoLlaves, pendientes, seccionInicial, palabraEstado } from './config-secciones.js'

test('tres secciones en orden: Conexiones, Anuncios, Sistema', () => {
  assert.deepEqual(SECCIONES.map((s) => s.clave), ['conexiones', 'anuncios', 'sistema'])
  assert.equal(esSeccion('anuncios'), true)
  assert.equal(esSeccion('otra'), false)
  assert.equal(esSeccion(null), false)
})

test('WhatsApp conectado según el proveedor (forma real de /api/integrations)', () => {
  assert.equal(whatsappConectado(undefined), null)
  assert.equal(whatsappConectado({ whatsapp_provider: 'web', whatsapp_number: true, whatsapp_cloud: false }), true)
  assert.equal(whatsappConectado({ whatsapp_provider: 'web', whatsapp_number: false, whatsapp_cloud: true }), false)
  assert.equal(whatsappConectado({ whatsapp_provider: 'meta', whatsapp_cloud: true }), true)
  assert.equal(whatsappConectado({ whatsapp_provider: 'meta', whatsapp_cloud: false }), false)
})

test('conteo de llaves', () => {
  assert.equal(conteoLlaves(undefined), null)
  assert.deepEqual(conteoLlaves([{ configurada: true }, { configurada: false }]), { listas: 1, total: 2 })
})

test('pendientes: sin datos es null, no «falta»', () => {
  assert.deepEqual(pendientes(), { conexiones: null, anuncios: null, sistema: null })
  // sin cliente, lo del negocio no se juzga aunque haya datos viejos
  assert.deepEqual(pendientes({ client: '', integraciones: { whatsapp_cloud: false }, marketing: {}, cfg: { supabase: true } }),
    { conexiones: null, anuncios: null, sistema: false })
})

test('pendientes con datos', () => {
  const p = pendientes({
    client: 'acme',
    integraciones: { whatsapp_provider: 'meta', whatsapp_cloud: false },
    marketing: { metaads_connected: true },
    cfg: { supabase: false },
  })
  assert.deepEqual(p, { conexiones: true, anuncios: false, sistema: true })
})

test('pestaña inicial: ?tab= válido manda', () => {
  assert.equal(seccionInicial('sistema', { conexiones: true }), 'sistema')
  assert.equal(seccionInicial('sistema', {}, true), 'sistema')
})

test('pestaña inicial: cargando sin ?tab= no elige', () => {
  assert.equal(seccionInicial(null, {}, true), '')
  assert.equal(seccionInicial('inventada', {}, true), '')
})

test('pestaña inicial: la primera pendiente por prioridad, anuncios al final', () => {
  assert.equal(seccionInicial(null, { conexiones: true, sistema: true, anuncios: true }), 'conexiones')
  assert.equal(seccionInicial(null, { conexiones: false, sistema: true, anuncios: true }), 'sistema')
  assert.equal(seccionInicial(null, { conexiones: false, sistema: false, anuncios: true }), 'anuncios')
  assert.equal(seccionInicial(null, { conexiones: null, sistema: null, anuncios: null }), 'conexiones')
  assert.equal(seccionInicial('inventada', { anuncios: true }), 'anuncios')
})

test('palabra de estado', () => {
  assert.deepEqual(palabraEstado(true), { palabra: 'Listo', tono: 'listo' })
  assert.deepEqual(palabraEstado(false), { palabra: 'Falta', tono: 'falta' })
  assert.deepEqual(palabraEstado(undefined), { palabra: 'Sin datos', tono: 'desconocido' })
})
