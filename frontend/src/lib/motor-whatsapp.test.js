import { test } from 'node:test'
import assert from 'node:assert/strict'
import { backupText, whatsappEngine } from './motor-whatsapp.js'

const engine = (patch) => ({
  model: 'local-x', primary: 'anthropic', local_backup: false, fallback_ready: false,
  anthropic: { model: 'pago-x', active: true }, cloud: { model: 'nube-x', backup_model: 'nube-y', active: true }, ...patch,
})

test('muestra el motor activo, no el local', () => {
  assert.deepEqual(whatsappEngine(engine(), 'demo'), { model: 'pago-x', where: 'API de pago', backups: ['nube-x', 'nube-y'] })
  assert.deepEqual(whatsappEngine(engine({ primary: 'cloud', local_backup: true, fallback_ready: true }), 'demo'),
    { model: 'nube-x', where: 'en la nube', backups: ['nube-y', 'la API de pago', 'local-x'] })
  assert.deepEqual(whatsappEngine(engine({ primary: 'local' }), 'demo'), { model: 'local-x', where: 'en este servidor', backups: ['nube-x'] })
})

test('sin respaldo activo se dice', () => {
  const only = whatsappEngine(engine({ cloud: { model: 'nube-x', backup_model: 'nube-y', active: false }, local_backup: true }), 'demo')
  assert.deepEqual(only.backups, [])
  assert.match(backupText(only), /Sin respaldo/)
  assert.match(backupText({ backups: ['a', 'b'] }), /a, luego b\./)
})

test('sin dato no se inventa un motor, y el agente a medida se declara aparte', () => {
  assert.equal(whatsappEngine(undefined, 'demo'), null)
  assert.equal(whatsappEngine({ model: 'local-x' }, 'demo'), null)
  assert.deepEqual(whatsappEngine(engine(), 'losetaschile'), { own: true })
})
