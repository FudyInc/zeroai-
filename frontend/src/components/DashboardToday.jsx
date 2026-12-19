import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowUpRight, CheckCircle2 } from 'lucide-react'
import { api } from '../lib/api'
import { canSeePage } from '../lib/roles'
import { humanChats, openAttentionCases, showsAttentionQueue } from '../lib/whatsapp-attention'
import { Button, Card, Eyebrow, Skeleton } from './ui'

const usd = new Intl.NumberFormat('es-CL', { style: 'currency', currency: 'USD', currencyDisplay: 'code' })

function useTodayQuery(queryKey, queryFn, enabled, refetchInterval = 30_000) {
  return useQuery({ queryKey, queryFn, enabled, refetchInterval, retry: false })
}

function metric(queries, read) {
  const failed = queries.find(query => query.isError)
  if (failed) return { text: 'No se pudo consultar', retry: failed.refetch }
  if (queries.some(query => query.isPending)) return { loading: true }
  return read() || { text: 'Dato no disponible' }
}

function balance(data) {
  if (data?.state === 'empty') return { text: 'Sin registrar' }
  if (data?.state === 'billing_stale') return { text: 'Saldo sin actualizar' }
  if (data?.state === 'unavailable') return { text: 'Consumo no disponible' }
  if (!Number.isFinite(data?.available) || !(data.capacity > 0)) return null
  const estimated = ['estimated', 'estimated_local', 'billing_local'].includes(data.state)
  const low = data.available / data.capacity <= 0.3
  return {
    text: usd.format(data.available),
    detail: [estimated ? 'Estimado' : data.state === 'recorded' ? 'Registrado' : 'Verificado', low && 'saldo bajo'].filter(Boolean).join(' · '),
    ok: !low,
  }
}

function Action({ to, children }) {
  // BrowserRouter cambia la ruta en el cliente. La sección ya montada puede
  // desplazarse en el próximo cuadro, como los accesos rápidos de WhatsApp.
  const scroll = event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    const id = to.split('#')[1]
    if (id) requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView({ block: 'start' }))
  }
  return <Button asChild variant="soft" size="sm"><Link to={to} onClick={scroll}>
    {children}<ArrowUpRight size={13} aria-hidden="true" />
  </Link></Button>
}

export default function DashboardToday({ client, role }) {
  const canWhatsApp = canSeePage('/whatsapp', role, Boolean(role))
  const canApprove = canSeePage('/aprobar', role, Boolean(role))
  const admin = !role || role === 'admin'
  const hasCredit = admin && client === 'losetaschile'
  const hasCases = canWhatsApp && showsAttentionQueue(client)

  const pending = useTodayQuery(['pending-outreach', client], () => api.pendingOutreach(client), canApprove, 60_000)
  const cases = useTodayQuery(['whatsapp-attention', client], () => api.whatsappAttention(client), hasCases)
  const credit = useTodayQuery(['pooledge-claude-credit'], api.claudeCredit, hasCredit, 300_000)
  const integration = useTodayQuery(['integrations', client], () => api.clientIntegrations(client), admin)
  const provider = integration.data?.whatsapp_provider
  // El CCO puede leer el estado de WhatsApp, pero las integraciones son de administración.
  const web = useTodayQuery(['whatsapp-web-status', client], () => api.whatsappWebStatus(client),
    canWhatsApp && (!admin || provider === 'web'))
  const metaForRole = !admin && web.error?.status === 409
  const isWeb = admin ? provider === 'web' : web.isSuccess
  const isMeta = admin ? provider === 'meta' : metaForRole
  const readiness = useTodayQuery(['whatsapp-readiness', client], () => api.whatsappReadiness(client), isWeb)
  const metaConfigured = !admin || integration.data?.whatsapp_cloud === true
  const meta = useTodayQuery(['whatsapp-status', client], () => api.whatsappStatus(client),
    canWhatsApp && isMeta && metaConfigured, 300_000)
  const webReady = isWeb && web.isSuccess && readiness.isSuccess && web.data?.state === 'ready'
    && Boolean(readiness.data?.number) && web.data.account === readiness.data.number
  const chats = useTodayQuery(['whatsapp-web-chats', client], () => api.whatsappWebChats(client), webReady, 10_000)

  const cards = []
  let connectionCard
  if (canWhatsApp) {
    const connectionSources = admin ? [integration] : []
    if (isWeb || (!admin && !metaForRole)) connectionSources.push(web)
    if (isWeb) connectionSources.push(readiness)
    if (isMeta && metaConfigured) connectionSources.push(meta)
    const connection = metric(connectionSources, () => {
      if (isWeb) {
        if (!readiness.data?.number) return { text: 'Falta vincular el número' }
        if (web.data?.state === 'ready' && !webReady) return { text: 'Número distinto al del negocio' }
        return { text: webReady ? 'Conectado' : 'Sin conexión', ok: webReady }
      }
      if (!isMeta) return null
      if (!metaConfigured) return { text: 'Falta configurar Meta' }
      if (admin && !integration.data?.whatsapp_webhook_ready) return { text: 'Webhook pendiente' }
      return { text: meta.data?.cloud_api_ready ? 'Conectado a Meta' : 'Conexión pendiente', ok: meta.data?.cloud_api_ready === true }
    })

    const review = hasCases ? metric([cases], () => {
      if (!Array.isArray(cases.data?.items)) return null
      const count = openAttentionCases(cases.data.items).length
      return { text: count + (count === 1 ? ' caso abierto' : ' casos abiertos'), ok: count === 0 }
    }) : null
    const inbox = webReady ? metric([chats], () => {
      if (!Array.isArray(chats.data?.chats)) return null
      const count = humanChats(chats.data.chats, readiness.data.response_mode).length
      return { text: count + (count === 1 ? ' chat pendiente' : ' chats pendientes'), ok: count === 0 }
    }) : null
    const attention = [review, inbox].filter(Boolean)
    if (!attention.length && !isMeta) attention.push(connection.loading
      ? { loading: true }
      : { text: 'Bandeja no disponible' })
    if (attention.length > 0) cards.push({
      title: 'Atención humana', results: attention,
      actions: [
        ...(review ? [['Ver casos', '/whatsapp?tab=atencion#wa-atencion']] : []),
        ...(inbox ? [['Ver chats', '/whatsapp?tab=bandeja#wa-bandeja']] : []),
        ...(!review && !inbox ? [['Abrir WhatsApp', '/whatsapp']] : []),
      ],
    })
    connectionCard = { title: 'Conexión WhatsApp', results: [connection], actions: [['Revisar conexión',
      admin && isMeta && !metaConfigured ? '/config' : '/whatsapp']] }
  }
  if (canApprove) cards.push({
    title: 'Por aprobar', actions: [['Revisar borradores', '/aprobar']],
    results: [metric([pending], () => Array.isArray(pending.data) && {
      text: pending.data.length + (pending.data.length === 1 ? ' borrador' : ' borradores'), ok: pending.data.length === 0,
    })],
  })
  if (connectionCard) cards.push(connectionCard)
  if (hasCredit) cards.push({
    title: 'Saldo del motor', actions: [['Ver saldo', '/whatsapp']], results: [metric([credit], () => balance(credit.data))],
  })

  if (cards.every(card => card.results.every(result => result.ok))) return (
    <Card className="flex items-center gap-2.5 px-5 py-4 text-sm font-medium" role="status">
      <CheckCircle2 size={17} className="text-gold-deep" aria-hidden="true" /> Todo al día
    </Card>
  )
  return <div className="grid gap-4" style={{ gridTemplateColumns: 'repeat(' + cards.length + ', minmax(0, 1fr))' }}>
    {cards.map(({ title, results, actions }) => <Card key={title} className="flex flex-col items-start p-5">
      <Eyebrow>{title}</Eyebrow>
      <div className="my-3 grow space-y-1.5">
        {results.map((result, index) => result.loading
          ? <div key={index} role="status"><span className="sr-only">Cargando {title}</span><Skeleton className="h-6 w-28" /></div>
          : <div key={index}>
              <div className="font-display font-semibold text-lg leading-tight tracking-tight text-brand tabular-nums">{result.text}</div>
              {result.detail && <p className="text-xs text-pewter mt-1">{result.detail}</p>}
              {result.retry && <Button variant="link" size="sm" onClick={() => result.retry()}>Reintentar</Button>}
            </div>)}
      </div>
      <div className="flex flex-wrap gap-2">{actions.map(([label, to]) => <Action key={label} to={to}>{label}</Action>)}</div>
    </Card>)}
  </div>
}
