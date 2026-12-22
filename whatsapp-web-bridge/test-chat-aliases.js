'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const { chatAliases } = require('./chat-aliases')

const PN = '56900000000@c.us'
const LID = '111111111111111@lid'

test('teléfono y lid del mismo contacto quedan juntos, en ambos sentidos', async () => {
  const lookup = async () => [{ lid: LID, pn: PN }]
  assert.deepEqual([...await chatAliases(PN, lookup)].sort(), [LID, PN].sort())
  assert.deepEqual([...await chatAliases(LID, lookup)].sort(), [LID, PN].sort())
})
test('si la consulta falla, cuelga o viene vacía queda el id pedido', async () => {
  assert.deepEqual([...await chatAliases(PN, async () => { throw Error('x') })], [PN])
  assert.deepEqual([...await chatAliases(PN, () => new Promise(() => {}), 5)], [PN])
  assert.deepEqual([...await chatAliases(PN, async () => [{}])], [PN])
  assert.deepEqual([...await chatAliases(PN, async () => undefined)], [PN])
})
test('un grupo no se consulta', async () => {
  let calls = 0
  const ids = await chatAliases('120363000000000000@g.us', async () => { calls++ })
  assert.deepEqual([...ids], ['120363000000000000@g.us']); assert.equal(calls, 0)
})
