import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  PASOS, construirPasos, conteo, siguientePaso, listoParaActivar, pasoInicial,
  resumenPaso, instruccion, separarReglas,
} from './onboarding-pasos.js'

// Forma real de /api/onboarding (zero/onboarding.py): clave, ok, detalle, accion, obligatorio.
const item = (clave, ok, extra = {}) => ({
  clave, ok, detalle: extra.detalle ?? `${clave} detalle`, accion: ok ? '' : (extra.accion ?? `haz ${clave}`),
  obligatorio: ['ficha', 'catalogo', 'faq', 'whatsapp_conectado'].includes(clave),
})
const todos = (okPor = {}) => ['ficha', 'catalogo', 'faq', 'whatsapp_conectado', 'grupo_revision', 'huecos_abiertos']
  .map((c) => item(c, okPor[c] ?? false))

test('siete pasos en el orden del alta, con reglas en el sexto lugar', () => {
  const pasos = construirPasos(todos())
  assert.equal(pasos.length, 7)
  assert.deepEqual(pasos.map((p) => p.clave), PASOS.map((p) => p.clave))
  assert.deepEqual(pasos.map((p) => p.n), [1, 2, 3, 4, 5, 6, 7])
  assert.equal(pasos[5].clave, 'reglas')
})

test('estado: ok / falta (obligatorio) / opcional', () => {
  const pasos = construirPasos(todos({ catalogo: true }))
  const por = Object.fromEntries(pasos.map((p) => [p.clave, p.estado]))
  assert.equal(por.ficha, 'falta')
  assert.equal(por.catalogo, 'ok')
  assert.equal(por.grupo_revision, 'opcional')
  assert.equal(por.huecos_abiertos, 'opcional')
  assert.equal(por.reglas, 'ok')   // siempre hay un valor vigente: el default
})

test('reglas cuenta como lista y es opcional', () => {
  const reglas = construirPasos([]).find((p) => p.clave === 'reglas')
  assert.equal(reglas.ok, true)
  assert.equal(reglas.opcional, true)
})

test('un item que el backend no mandó no se da por listo: queda obligatorio pendiente', () => {
  const pasos = construirPasos([item('ficha', true)])
  const catalogo = pasos.find((p) => p.clave === 'catalogo')
  assert.equal(catalogo.ok, false)
  assert.equal(catalogo.estado, 'falta')
  assert.equal(listoParaActivar(pasos), false)
  assert.equal(listoParaActivar(construirPasos([])), false)
})

test('conteo: X de 7 listos', () => {
  assert.deepEqual(conteo(construirPasos(todos())), { listos: 1, total: 7 })
  assert.deepEqual(conteo(construirPasos(todos({ ficha: true, catalogo: true }))), { listos: 3, total: 7 })
  const full = Object.fromEntries(todos().map((i) => [i.clave, true]))
  assert.deepEqual(conteo(construirPasos(todos(full))), { listos: 7, total: 7 })
})

test('siguiente paso: el primer obligatorio pendiente, saltando opcionales', () => {
  assert.equal(siguientePaso(construirPasos(todos())).clave, 'ficha')
  assert.equal(siguientePaso(construirPasos(todos({ ficha: true, catalogo: true }))).clave, 'faq')
  const obligatoriosListos = { ficha: true, catalogo: true, faq: true, whatsapp_conectado: true }
  assert.equal(siguientePaso(construirPasos(todos(obligatoriosListos))), null)
})

test('listo para activar solo con todo lo obligatorio listo, aunque falten opcionales', () => {
  assert.equal(listoParaActivar(construirPasos(todos({ ficha: true }))), false)
  const obligatoriosListos = { ficha: true, catalogo: true, faq: true, whatsapp_conectado: true }
  assert.equal(listoParaActivar(construirPasos(todos(obligatoriosListos))), true)
  assert.equal(listoParaActivar([]), false)
})

test('paso inicial: siguiente obligatorio, si no el primer opcional pendiente, si no ninguno', () => {
  assert.equal(pasoInicial(construirPasos(todos({ ficha: true }))), 'catalogo')
  const obligatoriosListos = { ficha: true, catalogo: true, faq: true, whatsapp_conectado: true }
  assert.equal(pasoInicial(construirPasos(todos(obligatoriosListos))), 'grupo_revision')
  const full = Object.fromEntries(todos().map((i) => [i.clave, true]))
  assert.equal(pasoInicial(construirPasos(todos(full))), null)
})

test('resumen de una línea con el detalle del backend', () => {
  const pasos = construirPasos([{ ...item('catalogo', true), detalle: '42 productos con precio' }])
  assert.equal(resumenPaso(pasos.find((p) => p.clave === 'catalogo')), 'Catálogo: 42 productos con precio')
  assert.equal(resumenPaso({ titulo: 'Ficha', detalle: '' }), 'Ficha')
})

test('instrucción: una frase con mayúscula y punto, solo si el paso está pendiente', () => {
  assert.equal(instruccion('sube el catálogo (plantilla de catálogo)'), 'Sube el catálogo (plantilla de catálogo).')
  assert.equal(instruccion('Ya terminó.'), 'Ya terminó.')
  assert.equal(instruccion(''), '')
  assert.equal(instruccion(undefined), '')
  const pasos = construirPasos(todos({ catalogo: true }))
  assert.equal(pasos.find((p) => p.clave === 'catalogo').accion, '')
  assert.equal(pasos.find((p) => p.clave === 'ficha').accion, 'Haz ficha.')
})

test('reglas: esenciales en orden fijo, el resto en el orden del backend', () => {
  const r = (nombre) => ({ nombre })
  const { esenciales, mas } = separarReglas([
    r('precios_con_iva'), r('despacho_por_comuna'), r('compra_minima_clp'),
    r('abono_clp'), r('presupuestos_activos'), r('flete_clp_por_km'),
  ])
  assert.deepEqual(esenciales.map((x) => x.nombre), ['presupuestos_activos', 'abono_clp', 'despacho_por_comuna'])
  assert.deepEqual(mas.map((x) => x.nombre), ['precios_con_iva', 'compra_minima_clp', 'flete_clp_por_km'])
  assert.deepEqual(separarReglas(undefined), { esenciales: [], mas: [] })
})
