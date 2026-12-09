import { test } from 'node:test'
import assert from 'node:assert/strict'
import { resumenAgente, textoPasos, mostrarBusqueda, filtrarClientes, rutaOnboarding } from './clientes-tarjeta.js'

// Forma real de /api/onboarding/status (zero/onboarding.py): items con clave/ok/obligatorio + listo.
const OBLIG = ['ficha', 'catalogo', 'faq', 'whatsapp_conectado']
const status = (okPor = {}, listo) => {
  const items = ['ficha', 'catalogo', 'faq', 'whatsapp_conectado', 'grupo_revision', 'huecos_abiertos']
    .map((clave) => ({ clave, ok: okPor[clave] ?? false, detalle: '', accion: 'haz algo', obligatorio: OBLIG.includes(clave) }))
  return { items, listo: listo ?? OBLIG.every((c) => okPor[c]) }
}

test('sin datos no afirma nada', () => {
  for (const s of [undefined, null, {}, { items: null }]) {
    const r = resumenAgente(s)
    assert.equal(r.estado, 'desconocido')
    assert.equal(r.listos, null)
    assert.equal(textoPasos(r), 'Pasos sin leer')
  }
})

test('sin WhatsApp: falta conectar, aunque el resto esté listo', () => {
  const r = resumenAgente(status({ ficha: true, catalogo: true, faq: true }))
  assert.equal(r.estado, 'falta')
  assert.equal(r.conectado, false)
  assert.equal(r.frase, 'Falta conectar WhatsApp.')
  assert.equal(textoPasos(r), '4 de 7 pasos listos') // 3 + reglas, que siempre cuenta
})

test('conectado pero falta un paso obligatorio: lo nombra', () => {
  const r = resumenAgente(status({ ficha: true, whatsapp_conectado: true }))
  assert.equal(r.estado, 'falta')
  assert.equal(r.conectado, true)
  assert.equal(r.frase, 'Conectado; falta catálogo.')
})

test('todo lo obligatorio listo: Listo, aunque queden opcionales', () => {
  const r = resumenAgente(status({ ficha: true, catalogo: true, faq: true, whatsapp_conectado: true }))
  assert.equal(r.estado, 'listo')
  assert.equal(r.palabra, 'Listo')
  assert.equal(textoPasos(r), '5 de 7 pasos listos')
})

test('si el backend dice que no está listo, no se contradice', () => {
  const r = resumenAgente(status({ ficha: true, catalogo: true, faq: true, whatsapp_conectado: true }, false))
  assert.equal(r.estado, 'falta')
})

test('búsqueda solo con más de 6 clientes', () => {
  assert.equal(mostrarBusqueda(6), false)
  assert.equal(mostrarBusqueda(7), true)
})

test('filtra por id o nombre visible, sin tildes ni mayúsculas', () => {
  const cuentas = [{ client: 'marAustral' }, { client: 'losetaschile' }, { client: 'acme' }]
  const etiqueta = (c) => ({ losetaschile: 'PoolEdge', marAustral: 'Mar Austral' })[c] || c
  assert.deepEqual(filtrarClientes(cuentas, '  ', etiqueta), cuentas)
  assert.deepEqual(filtrarClientes(cuentas, 'pool', etiqueta).map((a) => a.client), ['losetaschile'])
  assert.deepEqual(filtrarClientes(cuentas, 'LOSETAS', etiqueta).map((a) => a.client), ['losetaschile'])
  assert.deepEqual(filtrarClientes(cuentas, 'már', etiqueta).map((a) => a.client), ['marAustral'])
  assert.deepEqual(filtrarClientes(cuentas, 'zzz', etiqueta), [])
  assert.deepEqual(filtrarClientes(null, 'x'), [])
})

test('ruta al onboarding con el id escapado', () => {
  assert.equal(rutaOnboarding('mar austral'), '/clientes/mar%20austral/onboarding')
})
