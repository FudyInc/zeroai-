import test from 'node:test'
import assert from 'node:assert/strict'
import { entrarConGoogle, entrarConSupabase, GOOGLE_CAIDO, GOOGLE_SIN_VINCULO } from './acceso-google.js'

test('Supabase caído: avisa y no redirige', async () => {
  let redirigio = false
  await assert.rejects(entrarConSupabase(async () => false, async () => { redirigio = true }), { message: GOOGLE_CAIDO })
  assert.equal(redirigio, false)
})

test('Supabase arriba: redirige como siempre y propaga su error', async () => {
  let n = 0
  await entrarConSupabase(async () => true, async () => { n++; return { error: null } })
  assert.equal(n, 1)
  await assert.rejects(entrarConSupabase(async () => true, async () => ({ error: new Error('x') })), { message: 'x' })
})

test('cuenta vinculada entra directo, sin tocar Supabase', async () => {
  const r = await entrarConGoogle('c', { directo: async () => {}, supabase: async () => assert.fail('no debe llamarse') })
  assert.equal(r, 'directo')
})

test('cuenta sin vínculo (403) sigue por Supabase; otros errores no', async () => {
  const falla = (status) => async () => { throw Object.assign(new Error('e' + status), { status }) }
  assert.equal(await entrarConGoogle('c', { directo: falla(403), supabase: async () => {} }), 'supabase')
  await assert.rejects(entrarConGoogle('c', { directo: falla(503), supabase: async () => assert.fail() }), { message: 'e503' })
})

test('sin vínculo y con Supabase caído: dice que falta vincular, no que Google falló', async () => {
  const directo = async () => { throw Object.assign(new Error('x'), { status: 403 }) }
  await assert.rejects(entrarConGoogle('c', { directo, supabase: async () => { throw new Error(GOOGLE_CAIDO) } }), { message: GOOGLE_SIN_VINCULO })
})
