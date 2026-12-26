import { test } from 'node:test'
import assert from 'node:assert/strict'
import { canSeePage, canStartPipeline, homePath, PAGE_ROLES, isScoped, ROLE_LABELS } from './roles.js'

test('operador ve Leads y Pipeline, nada más de la agencia', () => {
  assert.equal(canSeePage('/pipeline', 'operador', true), true)
  assert.equal(canSeePage('/leads', 'operador', true), true)
  for (const p of ['/', '/forecast', '/equipo', '/clientes', '/aprobar']) {
    assert.equal(canSeePage(p, 'operador', true), false, p)
  }
})

test('operador ve Agentes (Instagram) y sigue sin ver el resto de páginas admin', () => {
  assert.equal(canSeePage('/agentes', 'operador', true), true)
  assert.equal(canSeePage('/agentes', 'admin', true), true)
  for (const r of ['cro', 'cto', 'cco']) assert.equal(canSeePage('/agentes', r, true), false, r)
  for (const p of ['/llamadas', '/config', '/arquitectura', '/funciones', '/ciclo', '/vender', '/campanas', '/finanzas', '/whatsapp', '/preferencias']) {
    assert.equal(canSeePage(p, 'operador', true), false, p)
  }
})

test('homePath: operador aterriza en Pipeline, el resto en el Dashboard', () => {
  assert.equal(homePath('operador'), '/pipeline')
  for (const r of ['admin', 'cro', 'cto', 'cco', null]) assert.equal(homePath(r), '/')
})

test('cliente ve solo su conexión y sus conversaciones', () => {
  const suyas = Object.keys(PAGE_ROLES).filter((p) => canSeePage(p, 'cliente', true))
  assert.deepEqual(suyas, ['/conectar', '/conversaciones'])
  assert.equal(homePath('cliente'), '/conectar')
  assert.equal(canStartPipeline('cliente', true), false)
  for (const r of ['cro', 'cto', 'cco', 'operador']) assert.equal(canSeePage('/conectar', r, true), false, r)
})

test('isScoped solo para operador y cliente', () => {
  assert.equal(isScoped('cliente'), true)
  assert.equal(isScoped('operador'), true)
  for (const r of ['admin', 'cro', 'cto', 'cco', null, undefined]) assert.equal(isScoped(r), false)
})

test('etiqueta del operador y roles previos intactos', () => {
  assert.equal(ROLE_LABELS.operador, 'Operador')
  assert.equal(canSeePage('/', 'cro', true), true)
  assert.equal(canSeePage('/equipo', 'admin', true), true)
})
