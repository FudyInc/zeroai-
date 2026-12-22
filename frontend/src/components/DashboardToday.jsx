import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowUpRight, CheckCircle2, CircleHelp, FileCheck2, MessageCircle, MessageCircleQuestion, Unplug, UserRound, Wallet } from 'lucide-react'
import { api } from '../lib/api'
import { canSeePage } from '../lib/roles'
import { showsAttentionQueue } from '../lib/whatsapp-attention'
import { todayHeading, todayItems } from '../lib/hoy'
import { Button, Card, Eyebrow, SectionTitle, Skeleton } from './ui'

function useTodayQuery(queryKey, queryFn, enabled, refetchInterval = 30_000) {
  return useQuery({ queryKey, queryFn, enabled, refetchInterval, retry: false })
}

const ICONS = { connection: Unplug, balance: Wallet, waiting: UserRound, questions: MessageCircleQuestion, chats: MessageCircle, drafts: FileCheck2 }

function Action({ to, variant = 'soft', children }) {
  // BrowserRouter cambia la ruta en el cliente. La sección ya montada puede
  // desplazarse en el próximo cuadro, como los accesos rápidos de WhatsApp.
  const scroll = event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    const id = to.split('#')[1]
    if (id) requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView({ block: 'start' }))
  }
  return <Button asChild variant={variant} size="sm"><Link to={to} onClick={scroll}>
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

  const today = todayItems({
    admin, canWhatsApp, canApprove, hasCases, hasCredit, isWeb, isMeta, metaConfigured, webReady,
    queries: { pending, cases, credit, integration, web, readiness, meta, chats },
  })
  const { featured, rest } = today

  return <div className="grid gap-4">
    <SectionTitle><span role="status">{todayHeading(today)}</span></SectionTitle>
    {featured.length > 0 && <Card className="overflow-hidden p-0">
      <ul className="divide-y divide-zinc-900/[0.07] dark:divide-white/[0.08]">
        {featured.map(item => <Featured key={item.key} item={item} />)}
      </ul>
    </Card>}
    {rest.length > 0 && <Card className="px-6 py-4">
      <ul aria-label="Sin acción necesaria" className="flex flex-wrap gap-x-8 gap-y-2.5 text-sm text-zinc-600">
        {rest.map(item => <li key={item.key} className="flex items-center gap-2">
          {item.level === 'loading'
            ? <><Skeleton className="size-4 rounded-full" /> Consultando {item.title.toLowerCase()}…</>
            : <>{item.level === 'ok'
                ? <CheckCircle2 size={15} className="shrink-0 text-gold-deep" aria-hidden="true" />
                : <CircleHelp size={15} className="shrink-0 text-pewter" aria-hidden="true" />}
              <span className="tabular-nums">{item.text}</span></>}
        </li>)}
      </ul>
    </Card>}
  </div>
}

// Fila destacada: rojo si el agente puede dejar de atender, dorado si espera a una
// persona, y gris con borde punteado si no se pudo comprobar.
function Featured({ item }) {
  const unknown = item.level === 'unknown'
  const Icon = unknown ? CircleHelp : ICONS[item.key]
  const tone = unknown ? 'border-dashed border-zinc-400 text-zinc-600'
    : item.urgent ? 'border-rose-200 bg-rose-50 text-rose-700' : 'border-champagne/60 bg-champagne/25 text-gold-deep dark:border-champagne/25 dark:bg-champagne/10'
  return <li className={'flex items-center gap-5 px-6 ' + (unknown ? 'py-4' : 'py-5')}>
    <span className={'grid size-11 shrink-0 place-items-center rounded-control border ' + tone}><Icon size={20} aria-hidden="true" /></span>
    <div className="min-w-0 flex-1">
      <Eyebrow>{item.title}</Eyebrow>
      <p className={'mt-1 font-display font-bold leading-tight tracking-tight tabular-nums ' +
        (unknown ? 'text-base text-zinc-700' : 'text-xl ' + (item.urgent ? 'text-rose-700' : 'text-brand'))}>{item.text}</p>
      {item.detail && <p className="mt-1 text-sm text-zinc-600">{item.detail}</p>}
    </div>
    <div className="flex shrink-0 gap-2">
      {item.retry && <Button variant="outline" size="sm" onClick={() => item.retry()}>Reintentar</Button>}
      {item.actions?.map(([label, to]) => <Action key={label} to={to} variant={unknown ? 'soft' : 'primary'}>{label}</Action>)}
    </div>
  </li>
}
