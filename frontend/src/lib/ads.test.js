import assert from 'node:assert/strict'
import test from 'node:test'
import { validCampaignPlan, campaignReview, budgetPace, firstOfMonthChile, money, num, todayChile, VERDICT, visiblePaidAds } from './ads.js'

test('el mes se calcula en hora de Chile, no del navegador', () => {
  // 2026-12-01 02:00 UTC = 2026-11-30 23:00 en Santiago (UTC-3 en verano).
  const now = new Date('2026-12-01T02:00:00Z')
  assert.deepEqual(todayChile(now), { y: 2026, m: 11, d: 30 })
  assert.equal(firstOfMonthChile(now), '2026-11-01')
})

test('sin presupuesto no se inventa uno', () => {
  for (const b of [null, undefined, 0, -5, 'x']) assert.equal(budgetPace(1000, b), null)
})

test('ritmo del presupuesto', () => {
  const day10 = new Date('2026-11-10T15:00:00Z')   // 10 de noviembre (30 días)
  assert.deepEqual(budgetPace(30000, 100000, day10),
    { pct: 30, left: 70000, projected: 90000, state: 'ok', day: 10, daysInMonth: 30 })
  assert.equal(budgetPace(50000, 100000, day10).state, 'fast')   // proyecta 150.000
  const over = budgetPace(120000, 100000, day10)
  assert.equal(over.state, 'over')
  assert.equal(over.left, 0)
  assert.equal(over.pct, 120)
})

test('cada veredicto del backend tiene texto y color', () => {
  for (const code of ['good', 'ok', 'expensive', 'learning', 'no_results']) {
    const v = VERDICT[code]
    assert.ok(v && v.l && v.c && typeof v.hint(6000, 'CLP') === 'string', code)
  }
})

test('montos y números en formato chileno, guion si no hay dato', () => {
  assert.equal(money(6000), '$6.000')
  assert.equal(money(null), '—')
  assert.equal(num(1234.4), '1.234')
  assert.equal(num(undefined), '—')
})

const campaignStates = [
  { id: 'current', status: 'active' },
  { id: 'ended', status: 'completed' },
  { id: 'later', status: 'scheduled' },
]
const paidAds = [
  { ad_id: 'live', campaign_id: 'current', status: 'active' },
  { ad_id: 'paused', campaign_id: 'current', status: 'paused' },
  { ad_id: 'expired', campaign_id: 'ended', status: 'active' },
  { ad_id: 'scheduled', campaign_id: 'later', status: 'active' },
  { ad_id: 'unknown', campaign_id: 'missing', status: 'active' },
]

test('anuncios activos exige campaña vigente y anuncio activo', () => {
  assert.deepEqual(visiblePaidAds(paidAds, campaignStates).map((ad) => ad.ad_id), ['live'])
})

test('historial conserva anuncios de campañas finalizadas y sin estado conocido', () => {
  assert.deepEqual(visiblePaidAds(paidAds, campaignStates, 'history').map((ad) => ad.ad_id),
    ['live', 'paused', 'expired', 'scheduled', 'unknown'])
})

test('sin campañas disponibles no se atribuye vigencia a anuncios históricos', () => {
  assert.deepEqual(visiblePaidAds(paidAds, []), [])
  assert.deepEqual(visiblePaidAds(paidAds).map((ad) => ad.ad_id),
    ['live', 'paused', 'expired', 'scheduled', 'unknown'])
})

test('un conjunto vencido no reaparece por compartir campaña con un anuncio vigente', () => {
  const mixed = [
    { ad_id: 'live', campaign_id: 'mixed', status: 'active' },
    { ad_id: 'expired-in-current', campaign_id: 'mixed', status: 'active' },
  ]
  const campaigns = [{ id: 'mixed', status: 'active', active_ad_ids: ['live'] }]
  assert.deepEqual(visiblePaidAds(mixed, campaigns).map((ad) => ad.ad_id), ['live'])
  assert.deepEqual(visiblePaidAds(mixed, campaigns, 'history').map((ad) => ad.ad_id),
    ['live', 'expired-in-current'])
  assert.deepEqual(visiblePaidAds(mixed, [{ ...campaigns[0], active_ad_ids: [] }]), [])
})

test('la revisión prioriza fallos, exceso real y falta de campañas antes de proyectar gasto', () => {
  const date = new Date('2026-11-10T15:00:00Z')
  const base = { source: 'live', active: 1, budget_clp: 100000, spent_clp: 20000, leads: 5, cpl_clp: 4000, good_cpl_clp: 6000 }
  const review = (changes) => campaignReview({ ...base, ...changes }, date).title
  assert.match(review({ error: 'error', source: 'sin_datos' }), /consultar Meta/)
  assert.match(review({ source: 'sin_datos' }), /Conecta/)
  assert.match(review({ active: 0, spent_clp: 110000 }), /gasto del mes/)
  assert.match(review({ active: 0, spent_clp: 90000 }), /Sin campañas/)
  assert.match(review({ budget_clp: null }), /Define/)
  assert.match(review({ spent_clp: 50000 }), /ritmo/)
  assert.match(review({ cpl_clp: 6500 }), /costo/)
  assert.match(campaignReview({ ...base, leads: 0 }, date).detail, /Todavía/)
  assert.match(review({}), /Sigue/)
})

test('solo se muestra un plan real con recomendaciones utilizables', () => {
  const plan = { mode: 'live', plan: 'Comparar dos textos', recommendations: [
    { name: 'Campaña A', action: 'keep', reason: 'Faltan consultas' },
  ] }
  assert.equal(validCampaignPlan(plan), true)
  for (const change of [{ mode: 'mock' }, { plan: '  ' }, { plan: 'backend falló: local backend unreachable at https://api.openai.com/v1: HTTP Error 429: Too Many Requests', recommendations: [] },
    { recommendations: null }, { recommendations: [null] }, { recommendations: [{ action: 'otra' }] }]) {
    assert.equal(validCampaignPlan({ ...plan, ...change }), false)
  }
})

test('la comparación solo se pinta en rojo cuando la diferencia es clara', async () => {
  const { comparisonTone } = await import('./ads.js')
  assert.equal(comparisonTone('la más barata por conversación'), '#16a34a')
  assert.equal(comparisonTone('más cara que P1, diferencia clara'), '#e11d48')
  assert.equal(comparisonTone('más cara que P1, no concluyente'), '#64748b')
  assert.equal(comparisonTone('pocos datos'), '#64748b')
})
