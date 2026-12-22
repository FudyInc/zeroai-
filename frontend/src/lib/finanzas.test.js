import { test } from 'node:test'
import assert from 'node:assert/strict'
import { hasCosts, marginTrend } from './finanzas.js'

const month = (m, costs_clp, margin_clp = 100) => ({ month: m, costs_clp, margin_clp, mrr_clp: 200 })

test('costos en cero son costos sin cargar', () => {
  assert.equal(hasCosts(month('2026-01', 0)), false)
  assert.equal(hasCosts(undefined), false)
  assert.equal(hasCosts(month('2026-01', 10)), true)
})

test('la tendencia omite meses incompletos, ordena y no repite el mes consultado', () => {
  const feb = month('2026-02', 10)
  const { points, omitted } = marginTrend({ ...feb, history: [month('2026-01', 10), feb, month('2026-03', 0), month('2026-04', 5, null)] })
  assert.deepEqual(points.map((p) => p.month), ['2026-01', '2026-02'])
  assert.equal(omitted, 2)
  assert.deepEqual(marginTrend({ ...month('2026-05', 0), history: [] }), { points: [], omitted: 1 })
})
