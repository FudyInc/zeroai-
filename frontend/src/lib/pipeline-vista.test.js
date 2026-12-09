import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  DIAS_ESTANCADO, ETAPAS_CIERRE, TABLERO, SIN_ORIGEN,
  ultimoMovimiento, diasSinMovimiento, estaEstancado, haceTexto, etiquetaOrigen,
  coincideBusqueda, origenesDisponibles, pasaFiltros, columnas, hayFiltros,
  siguienteEtapa, etapaDescarte, chatDeLead,
} from './pipeline-vista.js'

const AHORA = Date.parse('2026-12-09T12:00:00Z')
const haceDias = (n) => new Date(AHORA - n * 24 * 60 * 60 * 1000).toISOString()

// Forma real de un registro del CRM (zero/crm.py::upsert).
const lead = (extra = {}) => ({
  key: 'k', client_id: 'c', stage: 'new', name: 'Ana Pérez', company: 'Piscinas Sur',
  phone: '+56 9 1234 5678', source: 'whatsapp_inbound', score: 80,
  created: haceDias(20), updated: haceDias(20), history: [], ...extra,
})

test('el tablero tiene el camino y las salidas al final', () => {
  assert.deepEqual(TABLERO.slice(-2), ETAPAS_CIERRE)
  assert.equal(TABLERO.length, 9)
  assert.equal(TABLERO[0], 'new')
})

test('último movimiento: el evento más reciente del historial', () => {
  const l = lead({ history: [{ ts: haceDias(3), event: 'stage' }, { ts: haceDias(10), event: 'created' }] })
  assert.equal(ultimoMovimiento(l), Date.parse(haceDias(3)))
  assert.equal(diasSinMovimiento(l, AHORA), 3)
})

test('un refresco de discovery (solo updated) no cuenta como movimiento', () => {
  const l = lead({ updated: haceDias(0), created: haceDias(30), history: [{ ts: haceDias(30), event: 'created' }] })
  assert.equal(diasSinMovimiento(l, AHORA), 30)
  assert.equal(estaEstancado(l, AHORA), true)
})

test('sin historial: created, y updated solo como último recurso', () => {
  assert.equal(diasSinMovimiento(lead({ created: haceDias(4), updated: haceDias(1) }), AHORA), 4)
  assert.equal(diasSinMovimiento(lead({ created: null, updated: haceDias(2) }), AHORA), 2)
})

test('sin ninguna fecha legible no se inventa nada', () => {
  const l = lead({ created: null, updated: 'basura', history: [{ ts: null }] })
  assert.equal(ultimoMovimiento(l), null)
  assert.equal(diasSinMovimiento(l, AHORA), null)
  assert.equal(estaEstancado(l, AHORA), false)
})

test('estancado: abierto y más de N días quieto', () => {
  const conEvento = (n) => lead({ history: [{ ts: haceDias(n), event: 'stage' }] })
  assert.equal(estaEstancado(conEvento(DIAS_ESTANCADO + 1), AHORA), true)
  assert.equal(estaEstancado(conEvento(DIAS_ESTANCADO), AHORA), false)
  assert.equal(estaEstancado(conEvento(1), AHORA), false)
})

test('ganados y salidas nunca se marcan estancados', () => {
  for (const stage of ['won', 'lost', 'disqualified']) {
    assert.equal(estaEstancado(lead({ stage }), AHORA), false, stage)
  }
})

test('texto relativo', () => {
  assert.equal(haceTexto(0), 'hoy')
  assert.equal(haceTexto(1), 'ayer')
  assert.equal(haceTexto(9), 'hace 9 días')
  assert.equal(haceTexto(null), '')
})

test('búsqueda por nombre, empresa (sin tildes ni mayúsculas) y teléfono por dígitos', () => {
  const l = lead()
  assert.equal(coincideBusqueda(l, 'perez'), true)
  assert.equal(coincideBusqueda(l, 'PISCINAS'), true)
  assert.equal(coincideBusqueda(l, '9 1234'), true)
  assert.equal(coincideBusqueda(l, '56912345678'), true)
  assert.equal(coincideBusqueda(l, 'losetas'), false)
  assert.equal(coincideBusqueda(l, '  '), true)
  // dos dígitos sueltos no bastan para buscar por teléfono
  assert.equal(coincideBusqueda(l, '12'), false)
  // con letras no se busca por teléfono: "Local 123" no casa con un número cualquiera
  assert.equal(coincideBusqueda(l, 'Local 1234'), false)
})

test('etiquetas de origen: conocidas, crudas y vacías', () => {
  assert.equal(etiquetaOrigen('whatsapp_inbound'), 'WhatsApp')
  assert.equal(etiquetaOrigen('instagram_ads'), 'Instagram')
  assert.equal(etiquetaOrigen('formulario-x'), 'formulario-x')
  assert.equal(etiquetaOrigen(null), 'Sin origen')
})

test('orígenes disponibles con conteo, ordenados por cantidad', () => {
  const etapas = [
    { stage: 'new', leads: [lead(), lead({ source: 'instagram_ads' }), lead({ source: null })] },
    { stage: 'qualified', leads: [lead()] },
  ]
  const o = origenesDisponibles(etapas)
  assert.deepEqual(o[0], { value: 'whatsapp_inbound', n: 2, label: 'WhatsApp' })
  assert.ok(o.some((x) => x.value === SIN_ORIGEN && x.label === 'Sin origen'))
  assert.deepEqual(origenesDisponibles(), [])
})

test('filtros combinados', () => {
  const quieto = lead({ created: haceDias(30) })
  const fresco = lead({ created: haceDias(1) })
  assert.equal(pasaFiltros(quieto, { soloEstancados: true }, AHORA), true)
  assert.equal(pasaFiltros(fresco, { soloEstancados: true }, AHORA), false)
  assert.equal(pasaFiltros(fresco, { origen: 'instagram_ads' }, AHORA), false)
  assert.equal(pasaFiltros(lead({ source: null }), { origen: SIN_ORIGEN }, AHORA), true)
  assert.equal(pasaFiltros(fresco, {}, AHORA), true)
})

test('columnas: todas las etapas, vacías incluidas, con total y estancados', () => {
  const etapas = [
    { stage: 'new', leads: [lead({ key: 'a' }), lead({ key: 'b', created: haceDias(1), name: 'Bruno' })] },
    { stage: 'lost', leads: [lead({ key: 'c', stage: 'lost' })] },
  ]
  const cols = columnas(etapas, { q: 'ana' }, AHORA)
  assert.deepEqual(cols.map((c) => c.stage), TABLERO)
  const nuevo = cols.find((c) => c.stage === 'new')
  assert.equal(nuevo.total, 2)
  assert.deepEqual(nuevo.leads.map((l) => l.key), ['a'])
  assert.equal(nuevo.estancados, 1)
  const perdido = cols.find((c) => c.stage === 'lost')
  assert.equal(perdido.cierre, true)
  assert.equal(perdido.estancados, 0)
  assert.equal(cols.find((c) => c.stage === 'meeting').leads.length, 0)
})

test('hay filtros activos', () => {
  assert.equal(hayFiltros({}), false)
  assert.equal(hayFiltros({ q: '  ' }), false)
  assert.equal(hayFiltros({ origen: 'meta_ads' }), true)
  assert.equal(hayFiltros({ soloEstancados: true }), true)
})

test('siguienteEtapa recorre el camino y se detiene en ganado y en las salidas', () => {
  assert.equal(siguienteEtapa('new'), 'qualified')
  assert.equal(siguienteEtapa('qualified'), 'contacted')
  assert.equal(siguienteEtapa('meeting'), 'won')
  assert.equal(siguienteEtapa('won'), null)
  assert.equal(siguienteEtapa('disqualified'), null)
  assert.equal(siguienteEtapa('lost'), null)
  assert.equal(siguienteEtapa('inventada'), null)
  assert.equal(siguienteEtapa(undefined), null)
})

test('etapaDescarte: descalificado antes del contacto, perdido después', () => {
  assert.equal(etapaDescarte('new'), 'disqualified')
  assert.equal(etapaDescarte('qualified'), 'disqualified')
  assert.equal(etapaDescarte('contacted'), 'lost')
  assert.equal(etapaDescarte('meeting'), 'lost')
  for (const s of ['won', 'disqualified', 'lost', 'inventada', undefined]) {
    assert.equal(etapaDescarte(s), null, s)
  }
  // Toda salida ofrecida es una columna de cierre real del tablero.
  for (const s of ['new', 'qualified', 'contacted', 'nurturing', 'replied', 'meeting']) {
    assert.ok(ETAPAS_CIERRE.includes(etapaDescarte(s)), s)
  }
})

test('chatDeLead arma el chat del puente desde el teléfono, o nada', () => {
  assert.equal(chatDeLead(lead()), '56912345678@c.us')
  assert.equal(chatDeLead(lead({ phone: '56912345678' })), '56912345678@c.us')
  assert.equal(chatDeLead(lead({ phone: '' })), null)
  assert.equal(chatDeLead(lead({ phone: null })), null)
  assert.equal(chatDeLead(lead({ phone: '1234' })), null)
  assert.equal(chatDeLead(lead({ phone: '1'.repeat(16) })), null)
  assert.equal(chatDeLead(null), null)
})
