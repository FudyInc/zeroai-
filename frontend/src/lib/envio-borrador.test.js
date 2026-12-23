import { test } from 'node:test'
import assert from 'node:assert/strict'
import { draftKey, sendErrorOutcome, sendOutcome, splitDrafts } from './envio-borrador.js'

const result = (patch) => ({ lead: {}, result: { channel: 'email', to: 'a@example.com', error: null, via: 'email', ...patch } })

test('solo un envío real confirmado cuenta como enviado', () => {
  assert.equal(sendOutcome(result({ status: 'sent' })).kind, 'sent')
  assert.equal(sendOutcome(result({ status: 'sent', via: 'mock' })).kind, 'simulated')
  assert.match(sendOutcome(result({ status: 'sent', via: 'mock', channel: 'linkedin' })).detail, /a mano/)
})

test('lo que se detuvo antes del canal es un fallo seguro, con su motivo', () => {
  assert.deepEqual(sendOutcome(result({ status: 'skipped', error: 'sin destinatario' })), { kind: 'failed', detail: 'sin destinatario' })
  assert.equal(sendOutcome(result({ status: 'error', via: 'sin_integracion', error: 'x' })).kind, 'failed')
  assert.equal(sendOutcome(result({ status: 'error', via: 'unconfigured', error: 'x' })).kind, 'failed')
})

test('un error del canal o una respuesta rara es desconocido y no permite reintentar', () => {
  for (const response of [result({ status: 'error', error: 'timed out' }), result({ status: 'otro' }), {}, null]) {
    const outcome = sendOutcome(response)
    assert.equal(outcome.kind, 'unknown')
    assert.ok(!outcome.retry)
  }
})

test('solo un rechazo del servidor deja reintentar', () => {
  const http = (status) => Object.assign(new Error('motivo'), { status })
  assert.deepEqual(sendErrorOutcome(http(400)), { kind: 'failed', retry: true, detail: 'motivo' })
  assert.equal(sendErrorOutcome(new Error('Sesión no autorizada')).retry, true)
  assert.equal(sendErrorOutcome(http(502)).kind, 'unknown')
  const yaProcesado = sendErrorOutcome(Object.assign(new Error('este lead no tiene un borrador pendiente de envío'), { status: 400 }))
  assert.equal(yaProcesado.kind, 'unknown')
  assert.ok(!yaProcesado.retry)
  assert.equal(sendErrorOutcome(new TypeError('Failed to fetch')).kind, 'unknown')
  assert.ok(!sendErrorOutcome(http(502)).retry)
})

test('un borrador con problemas no vuelve a la lista de listos para enviar', () => {
  const a = { client_id: 'demo', key: 'a' }, b = { client_id: 'demo', key: 'b' }
  const { ready, held } = splitDrafts([a, b], [{ id: draftKey(a), item: { ...a, outreach: { body: 'editado' } } }])
  assert.deepEqual(ready, [b])
  assert.equal(held.length, 1)
  const nuevo = { ...a, outreach: { body: 'Texto nuevo' } }
  assert.deepEqual(splitDrafts([nuevo], held).ready, [nuevo])
})
