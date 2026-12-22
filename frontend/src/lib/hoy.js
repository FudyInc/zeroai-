import { errorText } from './util.js'
import { attentionGroups, humanChats } from './whatsapp-attention.js'

/* Qué necesita atención hoy, en orden de prioridad. Recibe las consultas tal como
   las entrega react-query y devuelve una fila por tema, con su nivel:
     action   hay algo que hacer
     unknown  no se pudo comprobar: nunca se muestra como cero ni como «al día»
     loading  todavía consultando
     ok       comprobado y sin pendientes
     note     no aplica a este negocio, y se dice */

const LOW_BALANCE = 0.3   // mismo umbral que la tarjeta de saldo (ClaudeCredit.jsx)
const usd = new Intl.NumberFormat('es-CL', { style: 'currency', currency: 'USD', currencyDisplay: 'code' })
const shortDate = new Intl.DateTimeFormat('es-CL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false })

const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many)

// Una fila sale de una o más consultas: si una falla, la fila no afirma nada.
function row(base, queries, read) {
  const failed = queries.find(query => query.isError)
  if (failed) return { ...base, level: 'unknown', text: 'No se pudo consultar', detail: errorText(failed.error), retry: failed.refetch }
  if (queries.some(query => query.isPending)) return { ...base, level: 'loading' }
  return { ...base, ...(read() || { level: 'unknown', text: 'Dato no disponible' }) }
}

const count = (rows, one, many, none) => ({
  level: rows.length ? 'action' : 'ok', text: rows.length ? plural(rows.length, one, many) : none,
})

const WEB_STATES = {
  scan_qr: ['Falta escanear el código QR', 'Escanéalo desde el teléfono del negocio para que el agente vuelva a responder.'],
  starting: ['WhatsApp se está iniciando', 'Si sigue así en unos minutos, revisa la conexión.'],
  connecting: ['WhatsApp se está conectando', 'Si sigue así en unos minutos, revisa la conexión.'],
}

const isLow = data => data.available / data.capacity <= LOW_BALANCE

export function readBalance(data) {
  if (data?.state === 'empty') return { level: 'unknown', text: 'Saldo sin registrar', detail: 'Anótalo para recibir aviso cuando quede poco.' }
  if (!Number.isFinite(data?.available) || !(data.capacity > 0)) return null
  const amount = usd.format(data.available)
  // Con `unavailable` y `billing_stale` el backend repite el último saldo conocido:
  // sirve de referencia, no como saldo de hoy.
  if (data.state === 'billing_stale' || data.state === 'unavailable') {
    const at = Date.parse(data.at)
    const detail = 'Último dato: ' + amount + (at ? ' el ' + shortDate.format(at) : '') + '. No se pudo actualizar.'
    // Un saldo que ya estaba bajo solo pudo seguir bajando, salvo que se haya recargado.
    return isLow(data) ? { level: 'action', text: 'Saldo bajo según el último dato', detail } : { level: 'unknown', text: 'Saldo sin actualizar', detail }
  }
  const kind = ['estimated', 'estimated_local', 'billing_local'].includes(data.state) ? 'estimado' : data.state === 'recorded' ? 'anotado a mano' : 'verificado'
  if (data.available <= 0) return { level: 'action', urgent: true, text: 'Sin saldo', detail: 'Saldo ' + kind + '. Recarga para que el agente siga respondiendo.' }
  if (isLow(data)) return {
    level: 'action', urgent: true, text: 'Quedan ' + amount,
    detail: 'Saldo bajo (' + kind + '). Recarga antes de que el agente deje de responder.',
  }
  return { level: 'ok', text: 'Saldo ' + kind + ': ' + amount }
}

export function todayItems({ admin, canWhatsApp, canApprove, hasCases, hasCredit, isWeb, isMeta, metaConfigured, webReady, queries }) {
  const { pending, cases, credit, integration, web, readiness, meta, chats } = queries
  const items = []

  if (canWhatsApp) {
    const sources = admin ? [integration] : []
    if (isWeb || (!admin && !isMeta)) sources.push(web)
    if (isWeb) sources.push(readiness)
    if (isMeta && metaConfigured) sources.push(meta)
    const base = {
      key: 'connection', title: 'Conexión de WhatsApp',
      actions: [['Revisar conexión', admin && isMeta && !metaConfigured ? '/config' : '/whatsapp']],
    }
    // 503 = el servidor contestó que WhatsApp está caído: es un hecho, no una duda.
    if (!isMeta && web.isError && web.error?.status === 503) items.push({
      ...base, level: 'action', urgent: true, text: 'WhatsApp sin conexión', detail: errorText(web.error), retry: web.refetch,
    })
    else items.push(row(base, sources, () => {
      const down = (text, detail) => ({ level: 'action', urgent: true, text, detail })
      if (isWeb) {
        if (!readiness.data?.number) return down('Falta asignar el número', 'Sin un número asignado, el agente no puede atender.')
        if (webReady) return { level: 'ok', text: readiness.data.response_mode === 'manual' ? 'WhatsApp conectado, en atención manual' : 'WhatsApp conectado' }
        if (web.data?.state === 'ready') return down('El número conectado no es el del negocio', 'La bandeja queda bloqueada para no responder desde otra empresa.')
        return down(...(WEB_STATES[web.data?.state] || ['WhatsApp sin conexión', 'El agente no recibe ni responde mensajes, y los chats pendientes no se pueden revisar.']))
      }
      if (!isMeta) return null
      if (!metaConfigured) return down('Falta conectar WhatsApp con Meta', 'Agrega las credenciales del negocio en Configuración.')
      if (admin && !integration.data?.whatsapp_webhook_ready) return down('Meta todavía no entrega los mensajes', 'Falta activar la recepción de mensajes (webhook).')
      return meta.data?.cloud_api_ready === true ? { level: 'ok', text: 'WhatsApp conectado con Meta' }
        : down('Conexión con Meta pendiente', 'El agente no puede responder hasta completarla.')
    }))
  }

  if (hasCredit) items.push(row({ key: 'balance', title: 'Saldo del agente', actions: [['Ver saldo', '/whatsapp']] },
    [credit], () => readBalance(credit.data)))

  if (hasCases) {
    // Los dos grupos salen de una sola consulta: si no hay dato, se avisa una vez.
    const base = { key: 'waiting', title: 'Atención', actions: [['Ver casos', '/whatsapp?tab=atencion#wa-atencion']] }
    const groups = Array.isArray(cases.data?.items) && !cases.isError ? attentionGroups(cases.data.items) : null
    if (!groups) items.push(row(base, [cases], () => null))
    else items.push({
      ...base, title: 'Cliente esperando',
      ...count(groups.waiting, 'caso espera respuesta', 'casos esperan respuesta', 'Ningún cliente esperando'),
      detail: 'Pedidos y mensajes que el agente dejó para una persona.',
    }, {
      key: 'questions', title: 'Preguntas por enseñar', actions: [['Ver preguntas', '/whatsapp?tab=atencion#wa-preguntas']],
      ...count(groups.questions, 'pregunta por enseñar', 'preguntas por enseñar', 'Sin preguntas por enseñar'),
      detail: 'El agente no supo responderlas. Al contestar, las aprende.',
    })
  }

  // Sin conexión no hay lista de chats: esa fila ya lo dice, no se repite aquí.
  if (webReady) items.push(row({ key: 'chats', title: 'Chats pendientes', actions: [['Ver chats', '/whatsapp?tab=bandeja#wa-bandeja']] },
    [chats], () => Array.isArray(chats.data?.chats) && {
      ...count(humanChats(chats.data.chats, readiness.data?.response_mode), 'chat espera a una persona', 'chats esperan a una persona', 'Sin chats pendientes'),
      detail: 'El agente está en pausa o dejó la consulta para el equipo.',
    }))
  else if (canWhatsApp && isMeta) items.push({ key: 'chats', title: 'Chats pendientes', level: 'note', text: 'Los chats de Meta no se revisan desde aquí' })

  if (canApprove) items.push(row({ key: 'drafts', title: 'Borradores por aprobar', actions: [['Revisar borradores', '/aprobar']] },
    [pending], () => Array.isArray(pending.data) && {
      ...count(pending.data, 'borrador por aprobar', 'borradores por aprobar', 'Sin borradores por aprobar'),
      detail: 'No se envían hasta que los revises.',
    }))

  // El orden de arriba ya es la prioridad; lo que no se pudo comprobar va después de lo que exige acción.
  const rank = { action: 0, unknown: 1 }
  const featured = items.filter(item => item.level in rank).sort((a, b) => rank[a.level] - rank[b.level])
  return { featured, rest: items.filter(item => !(item.level in rank)) }
}

export function todayHeading({ featured, rest }) {
  const actions = featured.filter(item => item.level === 'action').length
  const unknown = featured.length - actions
  if (!actions && rest.some(item => item.level === 'loading')) return 'Revisando…'
  const parts = [actions && plural(actions, 'tema por atender', 'temas por atender'), unknown && plural(unknown, 'dato sin comprobar', 'datos sin comprobar')].filter(Boolean)
  return parts.join(' · ') || 'Nada pendiente'
}
