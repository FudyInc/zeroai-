import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readBalance, todayHeading, todayItems } from './hoy.js'

const ok = data => ({ data, isError: false, isPending: false })
const failed = (status, message) => ({ isError: true, isPending: false, error: { status, message }, refetch: () => 'otra vez' })
const loading = { isError: false, isPending: true }

const input = (patch = {}, queries = {}) => ({
  admin: true, canWhatsApp: true, canApprove: true, hasCases: true, hasCredit: true,
  isWeb: true, isMeta: false, metaConfigured: false, webReady: true, ...patch,
  queries: {
    pending: ok([]), cases: ok({ items: [] }), credit: ok({ state: 'billing', available: 40, capacity: 50 }),
    integration: ok({ whatsapp_provider: 'web' }), web: ok({ state: 'ready' }),
    readiness: ok({ number: '1', response_mode: 'automatic' }), meta: loading, chats: ok({ chats: [] }), ...queries,
  },
})
const keys = rows => rows.map(item => item.key + ':' + item.level)

test('sin pendientes, todo queda compacto', () => {
  const today = todayItems(input())
  assert.deepEqual(today.featured, [])
  assert.deepEqual(keys(today.rest), ['connection:ok', 'balance:ok', 'waiting:ok', 'questions:ok', 'chats:ok', 'drafts:ok'])
  assert.equal(todayHeading(today), 'Nada pendiente')
})

test('lo que exige acción va primero, y lo no comprobado después', () => {
  const today = todayItems(input({ webReady: false }, {
    web: ok({ state: 'disconnected' }), credit: failed(502, 'Sin respuesta'),
    cases: ok({ items: [{ tipo: 'pregunta', estado: 'abierta' }, { tipo: 'pedido', estado: 'abierta' }, { estado: 'abierta' }, { tipo: 'pedido', estado: 'resuelta' }] }), pending: ok([{}, {}]),
  }))
  assert.deepEqual(keys(today.featured), ['connection:action', 'waiting:action', 'questions:action', 'drafts:action', 'balance:unknown'])
  assert.equal(today.featured[1].text, '2 casos esperan respuesta')
  assert.equal(today.featured[2].text, '1 pregunta por enseñar')
  assert.equal(today.featured[3].text, '2 borradores por aprobar')
  assert.equal(todayHeading(today), '4 temas por atender · 1 dato sin comprobar')
})

test('un error nunca se lee como cero y se puede reintentar', () => {
  const { featured, rest } = todayItems(input({}, { pending: failed(502, 'El servicio no respondió'), chats: failed(undefined, 'Failed to fetch') }))
  assert.deepEqual(keys(featured), ['chats:unknown', 'drafts:unknown'])
  assert.equal(featured[0].detail, 'No hubo respuesta del servidor.')
  assert.equal(featured[1].detail, 'El servicio no respondió')
  assert.equal(featured[1].retry(), 'otra vez')
  assert.ok(!rest.some(item => ['chats', 'drafts'].includes(item.key)))
})

test('una respuesta con otra forma es dato no disponible, no cero', () => {
  const { featured } = todayItems(input({}, { pending: ok(undefined), cases: ok({}), chats: ok({}) }))
  assert.deepEqual(featured.map(item => item.text), Array(3).fill('Dato no disponible'))
})

test('mientras carga no anuncia que no hay pendientes', () => {
  const today = todayItems(input({}, { pending: loading }))
  assert.equal(today.featured.length, 0)
  assert.equal(todayHeading(today), 'Revisando…')
})

test('la conexión distingue sus causas', () => {
  const text = (patch, queries) => todayItems(input({ webReady: false, ...patch }, queries)).featured[0].text
  assert.equal(text({}, { web: ok({ state: 'scan_qr' }) }), 'Falta escanear el código QR')
  assert.equal(text({}, { readiness: ok({ number: '' }) }), 'Falta asignar el número')
  assert.equal(text({}, { web: ok({ state: 'ready' }) }), 'El número conectado no es el del negocio')
  assert.equal(text({ isWeb: false, isMeta: true }), 'Falta conectar WhatsApp con Meta')
  assert.equal(text({}, { web: failed(503, 'Puente apagado') }), 'WhatsApp sin conexión')
  assert.equal(text({}, { web: failed(500, 'Error interno') }), 'No se pudo consultar')
})

test('el modo manual y los chats de Meta se dicen, no se esconden', () => {
  assert.equal(todayItems(input({}, { readiness: ok({ number: '1', response_mode: 'manual' }) })).rest[0].text, 'WhatsApp conectado, en atención manual')
  const meta = todayItems(input({ isWeb: false, isMeta: true, metaConfigured: true, webReady: false, hasCases: false },
    { integration: ok({ whatsapp_webhook_ready: true }), meta: ok({ cloud_api_ready: true }) }))
  assert.deepEqual(keys(meta.rest), ['connection:ok', 'balance:ok', 'chats:note', 'drafts:ok'])
})

test('el saldo viejo se muestra como referencia, no como saldo de hoy', () => {
  for (const state of ['billing_stale', 'unavailable']) {
    const row = readBalance({ state, available: 45, capacity: 50, at: '2026-12-20T15:00:00Z' })
    assert.equal(row.level, 'unknown')
    assert.match(row.detail, /^Último dato: USD/)
    assert.equal(readBalance({ state, available: 5, capacity: 50 }).level, 'action')
  }
  assert.equal(readBalance({ state: 'billing', available: 15, capacity: 50 }).level, 'action')
  assert.equal(readBalance({ state: 'billing', available: 16, capacity: 50 }).level, 'ok')
  assert.equal(readBalance({ state: 'billing', available: 0, capacity: 50 }).text, 'Sin saldo')
  assert.equal(readBalance({ state: 'empty' }).level, 'unknown')
  assert.equal(readBalance({}), null)
})
