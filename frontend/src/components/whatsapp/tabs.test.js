import { test } from 'node:test'
import assert from 'node:assert/strict'
import { availableTabs, resolveTab, readinessMissing, readinessChips, openAttentionCount, effectiveResponseMode } from './tabs.js'

test('Atención solo aparece con cola de atención', () => {
  assert.deepEqual(availableTabs({ showQueue: false }), ['bandeja', 'agente', 'probar'])
  assert.deepEqual(availableTabs({ showQueue: true }), ['bandeja', 'atencion', 'agente', 'probar'])
})

test('pestaña por defecto: Bandeja si el canal está conectado, si no Agente', () => {
  assert.equal(resolveTab(null, { showQueue: false, inboxReady: true }), 'bandeja')
  assert.equal(resolveTab(null, { showQueue: false, inboxReady: false }), 'agente')
})

test('?tab= válida manda; inválida o no disponible cae al defecto', () => {
  assert.equal(resolveTab('probar', { showQueue: false, inboxReady: true }), 'probar')
  assert.equal(resolveTab('atencion', { showQueue: true, inboxReady: false }), 'atencion')
  assert.equal(resolveTab('atencion', { showQueue: false, inboxReady: false }), 'agente')
  assert.equal(resolveTab('cualquiera', { showQueue: true, inboxReady: true }), 'bandeja')
})

test('precios es opcional: no abre la franja de preparación', () => {
  assert.equal(readinessMissing({ knowledge: true, response_rules: true, number_bound: true, pricing_items: 0 }), false)
  assert.equal(readinessMissing({ knowledge: true, response_rules: false, number_bound: true }), true)
  assert.equal(readinessChips(undefined).every((c) => !c.done), true)
})

test('contador de atención: cuenta los abiertos, o usa open, o null sin dato', () => {
  assert.equal(openAttentionCount(undefined), null)
  assert.equal(openAttentionCount({ open: 3 }), 3)
  assert.equal(openAttentionCount({ open: 3, items: [] }), 0)
  assert.equal(openAttentionCount({}), null)
  assert.equal(openAttentionCount({ items: [{ estado: 'abierta' }, { estado: 'resuelta' }, { estado: 'abierta' }] }), 2)
})

test('sin modo guardado se muestra como lo trata el servidor: automático', () => {
  assert.equal(effectiveResponseMode({}), 'automatic')
  assert.equal(effectiveResponseMode(undefined), 'automatic')
  assert.equal(effectiveResponseMode({ response_mode: 'manual' }), 'manual')
})
