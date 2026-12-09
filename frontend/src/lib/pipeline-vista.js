/* Vista del Pipeline: filtros, "estancado" y agrupación del tablero.
 *
 * Lógica pura, sin React: deriva lo que se dibuja a partir de lo que ya manda
 * /api/board (el registro completo del CRM por etapa, zero/crm.py). No decide nada
 * del negocio: no mueve leads ni cambia etapas, solo lee.
 */
import { LANE } from './util.js'

/* Días sin movimiento a partir de los cuales un lead abierto se marca "estancado".
   Una semana: en un negocio que atiende por WhatsApp, siete días sin novedad ya es
   una conversación enfriándose. Es SOLO de presentación (una marca y un filtro en el
   tablero): ninguna regla del núcleo lo usa. Si el día de mañana el backend actúa
   sobre leads quietos, este número se muda a zero/config.py y llega por la API. */
export const DIAS_ESTANCADO = 7

/* Etapas de cierre: salidas del camino, no pasos (ver LANE en lib/util.js). Van al
   final del tablero, plegadas en una columna angosta. */
export const ETAPAS_CIERRE = ['disqualified', 'lost']

/* Columnas del tablero: el camino del lead y, al final, las salidas. */
export const TABLERO = [...LANE, ...ETAPAS_CIERRE]

/* Etapas donde un lead ya no "espera" nada: ni ganado ni las salidas se estancan. */
const CERRADAS = new Set(['won', ...ETAPAS_CIERRE])

const DIA_MS = 24 * 60 * 60 * 1000

/* Nombres legibles de los orígenes que escribe el núcleo (campo `source`). Uno que no
   esté aquí se muestra tal cual: mejor el valor crudo que una etiqueta inventada. */
const ORIGENES = {
  whatsapp_inbound: 'WhatsApp',
  instagram_ads: 'Instagram',
  meta_ads: 'Meta Ads',
  duckduckgo: 'Búsqueda web',
  mock_discovery: 'Demo',
}
export const SIN_ORIGEN = '__sin_origen__'

export function etiquetaOrigen(source) {
  if (!source) return 'Sin origen'
  return ORIGENES[source] || String(source)
}

const ms = (ts) => {
  if (!ts) return null
  const t = new Date(ts).getTime()
  return Number.isNaN(t) ? null : t
}

/* Último movimiento real del lead: el evento más reciente del historial (etapa,
   contacto, respuesta…); sin historial, `created`. `updated` va solo como último
   recurso: el CRM lo renueva también cuando un discovery vuelve a ver el lead y
   refresca sus campos (zero/crm.py::upsert), y eso no es movimiento.
   null si el registro no trae ninguna fecha legible. */
export function ultimoMovimiento(lead) {
  const eventos = (lead?.history || []).map((h) => ms(h?.ts)).filter((t) => t != null)
  if (eventos.length) return Math.max(...eventos)
  return ms(lead?.created) ?? ms(lead?.updated)
}

/* Días enteros desde el último movimiento; null sin fecha. */
export function diasSinMovimiento(lead, ahora = Date.now()) {
  const t = ultimoMovimiento(lead)
  if (t == null) return null
  return Math.max(0, Math.floor((ahora - t) / DIA_MS))
}

/* Estancado = abierto y sin movimiento hace más de DIAS_ESTANCADO días. Sin fecha no
   se afirma nada: no estancado. */
export function estaEstancado(lead, ahora = Date.now(), dias = DIAS_ESTANCADO) {
  if (CERRADAS.has(lead?.stage)) return false
  const d = diasSinMovimiento(lead, ahora)
  return d != null && d > dias
}

/* "hoy", "ayer", "hace 5 días"; '' sin fecha. */
export function haceTexto(dias) {
  if (dias == null) return ''
  if (dias === 0) return 'hoy'
  if (dias === 1) return 'ayer'
  return `hace ${dias} días`
}

const norm = (v) => String(v ?? '')
  .normalize('NFD').replace(/\p{M}/gu, '')
  .toLocaleLowerCase('es-CL')
const digitos = (v) => String(v ?? '').replace(/\D/g, '')

/* Coincidencia de búsqueda por nombre, empresa o teléfono. El teléfono se compara
   por dígitos, así "+56 9 1234" encuentra "56912345678"; solo si lo escrito no trae
   letras ("Local 123" no busca teléfonos). */
export function coincideBusqueda(lead, q) {
  const texto = norm(q).trim()
  if (!texto) return true
  if (norm(lead?.name).includes(texto) || norm(lead?.company).includes(texto)) return true
  if (/\p{L}/u.test(texto)) return false
  const d = digitos(q)
  return d.length >= 3 && digitos(lead?.phone).includes(d)
}

/* Orígenes presentes en el tablero, con su conteo, para el filtro. Ordenados por
   cantidad y luego por nombre. */
export function origenesDisponibles(etapas = []) {
  const cuenta = new Map()
  for (const s of etapas) {
    for (const l of s?.leads || []) {
      const k = l?.source || SIN_ORIGEN
      cuenta.set(k, (cuenta.get(k) || 0) + 1)
    }
  }
  return [...cuenta.entries()]
    .map(([value, n]) => ({ value, n, label: etiquetaOrigen(value === SIN_ORIGEN ? null : value) }))
    .sort((a, b) => b.n - a.n || a.label.localeCompare(b.label, 'es'))
}

/* Aplica los filtros a un lead. `origen` vacío = todos. */
export function pasaFiltros(lead, { q = '', origen = '', soloEstancados = false } = {}, ahora = Date.now()) {
  if (origen && (lead?.source || SIN_ORIGEN) !== origen) return false
  if (soloEstancados && !estaEstancado(lead, ahora)) return false
  return coincideBusqueda(lead, q)
}

/* Agrupa /api/board en las columnas del tablero, filtradas. Devuelve TODAS las
   columnas de TABLERO (también vacías: hay que poder soltar en ellas), cada una con
   sus leads filtrados, el total sin filtrar y cuántos de los visibles están
   estancados. */
export function columnas(etapas = [], filtros = {}, ahora = Date.now()) {
  const por = Object.fromEntries(etapas.map((s) => [s.stage, s.leads || []]))
  return TABLERO.map((stage) => {
    const todos = por[stage] || []
    const leads = todos.filter((l) => pasaFiltros(l, filtros, ahora))
    return {
      stage,
      leads,
      total: todos.length,
      estancados: leads.filter((l) => estaEstancado(l, ahora)).length,
      cierre: ETAPAS_CIERRE.includes(stage),
    }
  })
}

export const hayFiltros = ({ q = '', origen = '', soloEstancados = false } = {}) =>
  Boolean(q.trim() || origen || soloEstancados)

/* ── Acciones rápidas de la tarjeta ──────────────────────────────────────────
   Solo deciden QUÉ ofrecer; mover sigue siendo api.moveStage (crm.set_stage, que es
   incondicional: por eso "Deshacer" puede volver atrás). */

/* Siguiente paso del camino (LANE). null si el lead ya ganó, salió del camino
   (descartado/perdido) o trae una etapa desconocida: ahí no hay "siguiente". */
export function siguienteEtapa(stage) {
  const i = LANE.indexOf(stage)
  return i >= 0 && i < LANE.length - 1 ? LANE[i + 1] : null
}

/* Salida que corresponde al descartar. Antes de contactarlo, el lead no calza:
   "disqualified" (mismo rango que qualified en zero/crm.py::_ORDER). Desde el primer
   contacto ya hubo conversación, así que lo que se cierra es una oportunidad:
   "lost". null si ya está en una salida o ganado (ganado no se descarta de un clic;
   el selector de etapa sigue permitiéndolo a propósito). */
export function etapaDescarte(stage) {
  const i = LANE.indexOf(stage)
  if (i < 0 || stage === 'won') return null
  return i < LANE.indexOf('contacted') ? 'disqualified' : 'lost'
}

/* Chat de WhatsApp del lead, con la forma que usa el puente: "<dígitos>@c.us", los
   dígitos del teléfono tal cual (la misma coherencia que exige
   zero/presupuestos.py::_chat_valido). null si el teléfono no da para un número real
   (8 a 15 dígitos): sin chat posible, la acción no se ofrece. */
export function chatDeLead(lead) {
  const d = digitos(lead?.phone)
  return d.length >= 8 && d.length <= 15 ? `${d}@c.us` : null
}
