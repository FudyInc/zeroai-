import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  sumarArchivos, resumenHoja, resumenCambios, motivoBloqueo, preciosPorOmitir, ordenarPreguntas,
} from './onboarding-entrada.js'

test('un archivo con el mismo nombre reemplaza al anterior', () => {
  const r = sumarArchivos([{ name: 'a.csv', v: 1 }, { name: 'b.csv' }], [{ name: 'a.csv', v: 2 }])
  assert.deepEqual(r, [{ name: 'b.csv' }, { name: 'a.csv', v: 2 }])
})

test('resumen de una hoja: usada, dudosa y descartada', () => {
  assert.equal(resumenHoja({ kind: 'catalogo', filas: 1, motivo: '' }), 'Catálogo · 1 fila')
  assert.match(resumenHoja({ kind: null, filas: 3, motivo: '' }), /Falta que me digas/)
  assert.equal(resumenHoja({ kind: null, filas: 0, motivo: 'está vacía' }), 'No se usó: está vacía')
  assert.match(resumenHoja({ kind: 'texto', filas: 4, motivo: '' }), /4 líneas/)
})

test('cambios: solo lo que hay, en singular y plural', () => {
  assert.equal(resumenCambios({ recibidas: 4, nuevas: 1, cambian: 3, sin_cambio: 0, se_quitan: 2 }),
    '1 entra nuevo · 3 cambian · 2 se quitan')
  assert.equal(resumenCambios({ recibidas: 0, nuevas: 0 }), '')
})

test('el bloqueo dice qué hacer', () => {
  const entendido = { catalogo: { recibidas: 2 } }
  assert.equal(motivoBloqueo({ puede_aplicar: true, entendido }), '')
  assert.match(motivoBloqueo({ puede_aplicar: false, pendientes: 1, entendido }), /1 pregunta /)
  assert.match(motivoBloqueo({ puede_aplicar: false, pendientes: 0, entendido }), /ya tiene/)
  assert.match(motivoBloqueo({ puede_aplicar: false, pendientes: 0, entendido: {} }), /No encontré/)
})

test('omitir en grupo: solo precios pendientes, y desde dos', () => {
  const p = (id, admite_precio, respuesta = '') => ({ id, admite_precio, respuesta })
  assert.deepEqual(preciosPorOmitir([p('a', true), p('b', false), p('c', true), p('d', true, '900')]), ['a', 'c'])
  assert.deepEqual(preciosPorOmitir([p('a', true)]), [])
})

test('las preguntas pendientes van primero', () => {
  const r = ordenarPreguntas([{ id: 1, respuesta: 'x' }, { id: 2, respuesta: '' }])
  assert.deepEqual(r.map((x) => x.id), [2, 1])
})
