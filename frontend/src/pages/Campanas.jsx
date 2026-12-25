import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Users, Target, Settings2, MapPin, Sparkles, TrendingUp, AlertTriangle, X, Wallet, MessageCircle, ChevronDown } from 'lucide-react'
import { AreaChart, Area, BarChart, Bar, XAxis, YAxis, CartesianGrid, ResponsiveContainer, Tooltip } from 'recharts'
import { toast } from 'sonner'
import { api } from '../lib/api'
import { errorText } from '../lib/util'
import { Card, CountUp, Skeleton, Button, Badge, Input, Spinner, pageState, Eyebrow, SectionTitle } from '../components/ui'
import { Segmented } from '../components/Segmented'
import { Progress } from '../components/ui/neu/progress'
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '../components/ui/neu/table'
import { useApp } from '../App'
import { NoClient } from './Dashboard'
import { rise, fade, surface, stagger, staggerDense } from '../lib/motion'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'
import { CampaignReview } from '../components/CampaignReview'
import { PaidAdsPanel } from '../components/PaidAdsPanel'
import { useClientLabel } from '../lib/clientLabels'
import { budgetPace, campaignReview, validCampaignPlan } from '../lib/ads'

// El hero es verde oscuro también en tema claro: `soft` a secas queda oscuro sobre oscuro.
const HERO_SOFT = 'bg-white/[0.12] text-white hover:bg-white/20 dark:text-white'

const FILTERS = [
  { value: 'todas', label: 'Todas' },
  { value: 'active', label: 'Activas' },
  { value: 'paused', label: 'Pausadas' },
]
const OBJ = { OUTCOME_LEADS: 'Consultas', OUTCOME_TRAFFIC: 'Visitas', OUTCOME_AWARENESS: 'Alcance', OUTCOME_ENGAGEMENT: 'Interacción' }
const CAMPAIGN_STATUS = {
  active: { label: 'Activa', color: '#16a34a' },
  paused: { label: 'Pausada', color: '#d97706' },
  completed: { label: 'Finalizada', color: '#64748b' },
  scheduled: { label: 'Programada', color: '#2563eb' },
  inactive: { label: 'Sin anuncios activos', color: '#64748b' },
}
// [encabezado, ¿numérica?] — las numéricas se alinean a la derecha para leer en columna.
const COLS = [['Campaña'], ['Objetivo'], ['Zona'], ['Estado'], ['Presupuesto', 1], ['Gastado', 1], ['Personas alcanzadas', 1], ['Veces por persona', 1], ['Consultas', 1], ['Costo/consulta', 1], ['Creada']]
const MotionTableBody = motion(TableBody)
const MotionTableRow = motion(TableRow)
const clp = (n) => '$' + Math.round(n || 0).toLocaleString('es-CL')
const PACE = {
  ok: { c: '#16a34a', bar: 'var(--color-gold-deep)' },
  fast: { c: '#d97706', bar: '#d97706' },
  over: { c: '#e11d48', bar: '#e11d48' },
}

// "hace X" relativo — tolera campañas sin created_at.
function timeAgo(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return '—'
  const days = Math.floor((Date.now() - d.getTime()) / 86400000)
  if (days <= 0) return 'hoy'
  if (days === 1) return 'hace 1 día'
  if (days < 30) return `hace ${days} días`
  const months = Math.floor(days / 30)
  if (months < 12) return `hace ${months} ${months === 1 ? 'mes' : 'meses'}`
  const years = Math.floor(months / 12)
  return `hace ${years} ${years === 1 ? 'año' : 'años'}`
}

// Consultas por objetivo — agregación real de las campañas actuales (sin inventar datos).
function byObjective(campaigns) {
  const m = new Map()
  for (const c of campaigns) {
    const k = OBJ[c.objective] || c.objective || '—'
    m.set(k, (m.get(k) || 0) + (c.leads || 0))
  }
  return [...m.entries()].map(([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value)
}

export default function Campanas() {
  const { client, role } = useApp()
  const qc = useQueryClient()
  const [filter, setFilter] = useState('active')
  const [showCfg, setShowCfg] = useState(false)
  const [showDetail, setShowDetail] = useState(false)
  const [showPlan, setShowPlan] = useState(false)
  const [syncBusy, setSyncBusy] = useState(false)
  const plan = useQuery({
    queryKey: ['campaign-plan', client], queryFn: async () => {
      const result = await api.optimizeCampaigns(client)
      if (!validCampaignPlan(result)) throw new Error('El motor no entregó un plan válido. Reintenta en unos minutos.')
      return result
    },
    enabled: false, retry: false,
  })
  const optBusy = showPlan && plan.isFetching
  const opt = showPlan && !plan.isFetching && !plan.error ? plan.data : null
  useEffect(() => { setShowCfg(false); setShowDetail(false); setShowPlan(false); setFilter('active') }, [client])
  const optimize = () => {
    setShowPlan(true)
    plan.refetch()
  }
  const syncLeads = async () => {
    const selectedClient = client
    setSyncBusy(true)
    try {
      const result = await api.syncAdLeads(selectedClient)
      qc.invalidateQueries({ queryKey: ['leads', selectedClient] })
      qc.invalidateQueries({ queryKey: ['board', selectedClient] })
      qc.invalidateQueries({ queryKey: ['kpis', selectedClient] })
      toast.success(`${result.imported} ${result.imported === 1 ? 'contacto importado' : 'contactos importados'} desde los formularios de Meta`)
    } catch (e) { toast.error('No se pudo importar: ' + errorText(e)) }
    finally { setSyncBusy(false) }
  }
  const { data, dataUpdatedAt, isFetching, isLoading, error, refetch } = useQuery({
    queryKey: ['campaigns', client], queryFn: () => api.campaigns(client), enabled: !!client,
  })
  // Misma consulta que <CampaignReview>: dice si el análisis con Claude está apagado.
  const { data: reviewState } = useQuery({ queryKey: ['campaign-review', client], queryFn: () => api.campaignReview(client), enabled: !!client, retry: false })
  if (!client) return <NoClient />

  const gate = pageState({
    isLoading, error: error && { message: errorText(error) }, onRetry: refetch,
    skeleton: (
      <div className="space-y-5">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-24 w-full" />)}</div>
        <Skeleton className="h-64 w-full" />
      </div>
    ),
  })
  if (gate) return (
    <div className="workspace-page">
      <WorkspaceHero eyebrow="Anuncios en Meta" title="Campañas" icon={Target}
        description="Cuánto gastan tus anuncios y cuántas consultas traen." />
      {gate}
    </div>
  )
  const { campaigns, summary, daily_spend = [], daily_spend_error } = data
  const trend = daily_spend.map((d) => ({ date: d.date, spent: d.spent_clp }))
  const rows = filter === 'todas' ? campaigns : campaigns.filter((c) => c.status === filter)
  const live = summary.source === 'live'
  const analysisUnavailable = !live ? 'Para analizar, se necesitan datos de Meta.'
    : reviewState?.paused || null
  const relaunch = live && summary.active === 0
  const review = campaignReview(summary)
  const needsConfig = !summary.error && (!live || (summary.active > 0 && !summary.budget_clp))
  const refresh = () => {
    setShowPlan(false)
    refetch()
    qc.invalidateQueries({ queryKey: ['campaign-ads', client] })
  }
  const openCfg = () => { setShowCfg(true); window.scrollTo({ top: 0, behavior: 'smooth' }) }

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={surface}>
        <WorkspaceHero eyebrow="Anuncios en Meta" title={review.title}
          description={review.detail} icon={Target}
          aside={{ label: 'Campañas activas', value: live ? summary.active : '—', detail: live ? `De ${campaigns.length} registradas · Última lectura ${new Date(dataUpdatedAt).toLocaleString('es-CL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'America/Santiago' })} (Chile)` : 'Lectura pendiente' }}>
          <Button variant={needsConfig ? "soft" : "accent"} className={needsConfig ? HERO_SOFT : undefined} onClick={relaunch ? () => document.getElementById('antes-de-publicar')?.scrollIntoView({ behavior: 'smooth' }) : optimize} disabled={!relaunch && (optBusy || !!analysisUnavailable)}
            aria-describedby={analysisUnavailable ? "campaign-analysis-hint" : undefined}>
            {optBusy ? <Spinner /> : <Sparkles size={15} />} {optBusy ? 'Analizando…' : relaunch ? 'Preparar los próximos anuncios' : 'Analizar campañas activas'}
          </Button>
          <Button variant={summary.error ? "accent" : "soft"} className={summary.error ? undefined : HERO_SOFT} onClick={refresh} disabled={isFetching}>{isFetching ? 'Actualizando…' : 'Actualizar datos'}</Button>
          <Button variant={needsConfig ? "accent" : "soft"} className={needsConfig ? undefined : HERO_SOFT} onClick={() => setShowCfg((v) => !v)} aria-expanded={showCfg}>
            <Settings2 size={15} /> {showCfg ? 'Cerrar configuración' : 'Presupuesto y cuenta'}
          </Button>
          {analysisUnavailable && <p id="campaign-analysis-hint" className="basis-full text-sm">{analysisUnavailable}</p>}
        </WorkspaceHero>
      </motion.div>

      {(optBusy || summary.error || showCfg || showPlan) && (
        <section className="workspace-section">
          {optBusy && (
            <motion.div variants={fade} initial="hidden" animate="show">
              <Card className="p-4 border-champagne bg-champagne/20 text-sm text-gold-deep flex items-center gap-2">
                <Spinner /> Analizando las campañas y preparando el plan…
              </Card>
            </motion.div>
          )}
          {summary.error && (
            <motion.div variants={fade}>
              <Card className="p-4 border-amber-200 bg-amber-50/70 text-sm text-amber-800 flex items-start gap-3">
                <AlertTriangle size={17} className="shrink-0 mt-0.5" />
                <div className="min-w-0">
                  Meta no respondió, así que estas cifras pueden faltar. Prueba «Actualizar datos»; si sigue igual, {!role || role === 'admin'
                    ? <>revisa la cuenta en <Link to="/config?tab=anuncios" className="font-semibold underline">Configuración</Link>.</>
                    : 'pide a un administrador que revise la cuenta.'}
                  <div className="text-xs text-amber-700/80 mt-1 break-words">{summary.error}</div>
                </div>
              </Card>
            </motion.div>
          )}
          {showCfg && <ClientConfig key={client} client={client} onClose={() => setShowCfg(false)} />}
          {showPlan && !optBusy && plan.error && <Card role="alert" className="p-4 text-sm">No se pudo preparar el plan. {plan.error.message} <Button variant="soft" disabled={!!analysisUnavailable} onClick={optimize}>Reintentar análisis</Button></Card>}
          {opt && <OptimizePanel opt={opt} onClose={() => setShowPlan(false)} />}
        </section>
      )}

      <section className="workspace-section">
        <WorkspaceSectionHeading title="¿Cómo van mis anuncios?"
          description="Lo invertido en Meta este mes frente a lo que decidiste gastar.">
          <Badge color={live ? '#16a34a' : '#64748b'}>{live ? 'Meta conectado' : summary.error ? 'Meta no respondió' : 'Meta sin conectar'}</Badge>
        </WorkspaceSectionHeading>
        {live ? <MonthSummary summary={summary} onSetBudget={openCfg} /> : <p className="text-sm text-zinc-500">{summary.error ? 'El gasto y las consultas aparecerán cuando Meta vuelva a responder.' : 'Asigna la cuenta publicitaria en «Presupuesto y cuenta», arriba, para ver el gasto y las consultas.'}</p>}
      </section>

      <CampaignReview client={client} live={live} />

      <PaidAdsPanel client={client} campaigns={campaigns} />

      <section className="workspace-section">
        <WorkspaceSectionHeading title="Gasto y consultas"
          description="Cuánto se gastó cada día y qué tipo de campaña trajo más consultas." />
        <motion.div className="grid grid-cols-1 lg:grid-cols-3 gap-4" variants={stagger()} initial="hidden" animate="show">
          <motion.div className="lg:col-span-2 min-w-0" variants={surface}>
            <Card className="p-5 h-full">
              <SectionTitle className="flex items-center gap-2 mb-1"><TrendingUp size={16} className="text-gold-deep" /> Gasto diario</SectionTitle>
              <div className="text-xs text-zinc-400 mb-3">Últimos 7 días de la cuenta, en CLP.</div>
              {daily_spend_error ? (
                <div role="status" className="min-h-52 flex flex-col items-start justify-center gap-3 text-sm text-amber-800">
                  <span className="flex items-center gap-2"><AlertTriangle size={16} /> No se pudo cargar el gasto diario.</span>
                  <p>Los totales del mes siguen disponibles. Vuelve a intentarlo para recuperar el gráfico.</p>
                  <Button variant="soft" onClick={() => refetch()}>Reintentar</Button>
                </div>
              ) : trend.length === 0 ? (
                <div className="min-h-52 flex items-center text-sm text-zinc-500">{live ? 'Meta no entregó gasto diario para los últimos 7 días.' : summary.error ? 'El gráfico aparecerá cuando Meta vuelva a responder.' : 'Conecta Meta para ver el gasto diario.'}</div>
              ) : (
              <div className="h-52">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="spentFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.35} />
                        <stop offset="100%" stopColor="var(--accent)" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} stroke="var(--color-zinc-100)" />
                    <XAxis dataKey="date" tickFormatter={(date) => new Date(`${date}T12:00:00`).toLocaleDateString('es-CL', { day: '2-digit', month: '2-digit' })} tick={{ fontSize: 12, fill: 'var(--color-zinc-500)' }} axisLine={false} tickLine={false} />
                    <YAxis width={74} tickFormatter={clp} tick={{ fontSize: 11, fill: 'var(--color-zinc-500)' }} axisLine={false} tickLine={false} />
                    <Tooltip cursor={{ stroke: 'var(--accent)', strokeWidth: 1 }}
                      contentStyle={{ borderRadius: 12, border: '1px solid var(--color-zinc-200)', fontSize: 13, background: 'var(--color-zinc-50)' }}
                      labelStyle={{ color: 'var(--color-zinc-700)' }}
                      labelFormatter={(date) => new Date(`${date}T12:00:00`).toLocaleDateString('es-CL', { day: 'numeric', month: 'long', year: 'numeric' })}
                      formatter={(v) => [clp(v), 'Gasto']} />
                    <Area type="monotone" dataKey="spent" stroke="var(--color-gold-deep)" strokeWidth={2} fill="url(#spentFill)" />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
              )}
            </Card>
          </motion.div>

          <motion.div className="min-w-0" variants={surface}>
            <Card className="p-5 h-full">
              <SectionTitle className="mb-1">Consultas por objetivo</SectionTitle>
              <div className="text-xs text-zinc-400 mb-3">Consultas del mes según el objetivo de la campaña.</div>
              {campaigns.length === 0 ? (
                <div className="min-h-52 flex items-center text-sm text-zinc-500">Sin datos de campañas para mostrar consultas por objetivo.</div>
              ) : (
              <div className="h-52">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={byObjective(campaigns)} layout="vertical" margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                    <CartesianGrid horizontal={false} stroke="var(--color-zinc-100)" />
                    <XAxis type="number" allowDecimals={false} tick={{ fontSize: 12, fill: 'var(--color-zinc-500)' }} axisLine={false} tickLine={false} />
                    <YAxis type="category" dataKey="name" tick={{ fontSize: 12, fill: 'var(--color-zinc-500)' }} axisLine={false} tickLine={false} width={78} />
                    <Tooltip cursor={{ fill: 'var(--color-zinc-100)' }}
                      contentStyle={{ borderRadius: 12, border: '1px solid var(--color-zinc-200)', fontSize: 13, background: 'var(--color-zinc-50)' }}
                      labelStyle={{ color: 'var(--color-zinc-700)' }}
                      formatter={(v) => [v, 'Consultas']} />
                    <Bar dataKey="value" radius={[0, 8, 8, 0]} maxBarSize={28} fill="var(--color-brand)" animationDuration={700} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              )}
            </Card>
          </motion.div>
        </motion.div>
      </section>

      <section className="workspace-section">
        <Button variant="ghost" shape="control" className="w-full justify-between gap-3 px-3 py-2 text-left font-normal whitespace-normal group" onClick={() => setShowDetail((v) => !v)} aria-expanded={showDetail}>
          <div>
            <h2 className="font-display font-bold text-brand text-lg">Campañas y herramientas</h2>
            <p className="text-sm text-zinc-500">Todas las campañas, y la importación de quienes llenaron un formulario.</p>
          </div>
          <ChevronDown size={20} className={'text-zinc-400 group-hover:text-gold-deep transition-transform shrink-0 ' + (showDetail ? 'rotate-180' : '')} />
        </Button>
        {showDetail && (
          <div className="space-y-5 mt-4 min-w-0 max-w-full">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <SectionTitle>Campañas registradas</SectionTitle>
              <div className="flex flex-wrap items-center gap-2">
                {campaigns.length > 0 && <Segmented options={FILTERS} value={filter} onChange={setFilter} />}
                <Button variant="soft" onClick={syncLeads} disabled={syncBusy}
                  title="Trae al CRM las personas que llenaron un formulario de Meta (no aplica a conversaciones de WhatsApp)">
                  {syncBusy ? <Spinner /> : <Users size={15} />}
                  {syncBusy ? 'Importando…' : 'Importar formularios'}
                </Button>
              </div>
            </div>
            {campaigns.length === 0 ? (
              <Card className="py-16 text-center">
                <img src="/asxum/mark.svg" alt="" className="w-12 h-12 mx-auto mb-4 dark:invert opacity-25" />
                {summary.source === 'sin_datos' ? (
                  <>
                    <div className="font-semibold text-zinc-500">Sin datos de Meta para este negocio</div>
                    <p className="text-sm text-zinc-400 mt-1">Asigna su cuenta publicitaria en <b>Presupuesto y cuenta</b> para ver campañas reales.</p>
                  </>
                ) : (
                  <>
                    <div className="font-semibold text-zinc-500">No hay campañas activas</div>
                    <p className="text-sm text-zinc-400 mt-1">Cuando la cuenta de Meta tenga campañas, su rendimiento aparecerá aquí.</p>
                  </>
                )}
              </Card>
            ) : (
              <Card className="overflow-x-auto">
                <Table className="min-w-[820px]">
                  <TableHeader className="text-left text-xs uppercase tracking-wide">
                    <TableRow className="hover:bg-transparent">{COLS.map(([h, num]) => <TableHead key={h} className={'px-5 py-3 font-medium whitespace-normal' + (num ? ' text-right' : '')}>{h}</TableHead>)}</TableRow>
                  </TableHeader>
                  <MotionTableBody variants={staggerDense()} initial="hidden" animate="show">
                    {rows.map((c) => (
                      <MotionTableRow key={c.id} variants={fade}>
                        <TableCell className="px-5 py-3 whitespace-normal font-medium">{c.name}</TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal text-zinc-500">{OBJ[c.objective] || c.objective}</TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal text-zinc-500"><span className="inline-flex items-center gap-1"><MapPin size={12} />{c.region || '—'}</span></TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal"><Badge color={CAMPAIGN_STATUS[c.status]?.color || '#64748b'}>{CAMPAIGN_STATUS[c.status]?.label || 'Estado no disponible'}</Badge></TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal tabular-nums text-right text-zinc-500">{c.budget_clp == null ? '—' : `${clp(c.budget_clp)}${c.budget_period === 'daily' ? '/día' : c.budget_period === 'lifetime' ? ' total' : ''}`}</TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal tabular-nums text-right">{clp(c.spent_clp)}</TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal tabular-nums text-right">{c.reach?.toLocaleString('es-CL') ?? '—'}</TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal tabular-nums text-right">{c.frequency?.toLocaleString('es-CL', { maximumFractionDigits: 2 }) ?? '—'}</TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal tabular-nums text-right font-semibold">{c.leads}</TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal tabular-nums text-right font-semibold" style={{ color: c.cpl_clp ? (c.cpl_clp <= summary.good_cpl_clp ? '#16a34a' : '#d97706') : undefined }}>
                          {c.cpl_clp ? clp(c.cpl_clp) : '—'}
                        </TableCell>
                        <TableCell className="px-5 py-3 whitespace-normal text-zinc-400">{timeAgo(c.created_at)}</TableCell>
                      </MotionTableRow>
                    ))}
                    {rows.length === 0 && <TableRow><TableCell colSpan={COLS.length} className="px-5 py-10 text-center whitespace-normal text-zinc-400">No hay campañas con este estado. Prueba «Todas».</TableCell></TableRow>}
                  </MotionTableBody>
                </Table>
              </Card>
            )}
          </div>
        )}
      </section>
    </motion.div>
  )
}

// Gastado vs presupuesto del mes + consultas + costo por consulta, en lenguaje simple.
function MonthSummary({ summary, onSetBudget }) {
  const pace = budgetPace(summary.spent_clp, summary.budget_clp)
  const p = pace ? PACE[pace.state] : null
  const target = summary.good_cpl_clp
  const cpl = summary.cpl_clp
  const cplColor = cpl ? (cpl <= target ? '#16a34a' : '#d97706') : null
  const paceText = !pace ? null
    : pace.state === 'over' ? `Ya te pasaste por ${clp(summary.spent_clp - summary.budget_clp)}.`
    : pace.state === 'fast' ? `Al ritmo actual terminarías el mes en ~${clp(pace.projected)}: más de lo presupuestado.`
    : `Al ritmo actual terminarías el mes en ~${clp(pace.projected)}. Vas bien.`

  return (
    <motion.div className="grid grid-cols-1 lg:grid-cols-3 gap-4" variants={stagger()} initial="hidden" animate="show">
      <motion.div className="lg:col-span-2" variants={surface}>
        <Card className="p-5 h-full">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <Eyebrow>Invertido este mes</Eyebrow>
              <div className="mt-2.5 flex flex-wrap items-baseline gap-x-2">
                <span className="text-[32px] leading-none font-display font-extrabold tracking-tight text-brand tabular-nums">{clp(summary.spent_clp)}</span>
                {pace && <span className="text-zinc-500 text-sm">de {clp(summary.budget_clp)}</span>}
              </div>
            </div>
            <div className="w-10 h-10 rounded-xl grid place-items-center border shrink-0 bg-champagne/25 text-gold-deep border-champagne/60"><Wallet size={18} /></div>
          </div>
          {pace ? (
            <>
              <Progress value={Math.min(pace.pct, 100)} className="mt-4 h-2.5" style={{ '--neu-ring': p.bar }}
                aria-valuenow={Math.min(pace.pct, 100)} aria-valuemin={0} aria-valuemax={100} aria-label="Presupuesto del mes usado" />
              <div className="mt-2 flex flex-wrap justify-between gap-2 text-xs text-zinc-500">
                <span>{pace.pct}% usado · día {pace.day} de {pace.daysInMonth}</span>
                <span className="font-semibold text-brand">Te quedan {clp(pace.left)}</span>
              </div>
              <div className="text-sm mt-3 flex items-center gap-1.5" style={{ color: p.c }}>
                <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: p.c }} aria-hidden />{paceText}
              </div>
            </>
          ) : (
            <div className="mt-4 text-sm text-zinc-500">
              Aún no fijas cuánto quieres invertir al mes.{' '}
              <Button variant="link" className="px-0 py-0" onClick={onSetBudget}>Fijar presupuesto</Button>
              {' '}para ver cuánto te queda.
            </div>
          )}
        </Card>
      </motion.div>
      <div className="grid grid-cols-2 lg:grid-cols-1 gap-4">
        <motion.div variants={surface}>
          <Card className="p-5 h-full">
            <div className="flex items-start justify-between gap-2">
              <Eyebrow>Consultas</Eyebrow>
              <MessageCircle size={16} className="text-brand/70 shrink-0" />
            </div>
            <div className="text-[28px] leading-none font-display font-extrabold tracking-tight text-brand mt-2.5 tabular-nums"><CountUp value={summary.leads} /></div>
            <div className="text-xs text-zinc-500 mt-2">Personas que escribieron o dejaron datos.</div>
          </Card>
        </motion.div>
        <motion.div variants={surface}>
          <Card className="p-5 h-full">
            <div className="flex items-start justify-between gap-2">
              <Eyebrow>Costo por consulta</Eyebrow>
              <Target size={16} className="text-brand/70 shrink-0" />
            </div>
            <div className="text-[28px] leading-none font-display font-extrabold tracking-tight tabular-nums mt-2.5" style={{ color: cplColor || undefined }}>
              {cpl ? clp(cpl) : '—'}
            </div>
            <div className="text-xs text-zinc-500 mt-2">
              {cpl ? (cpl <= target ? `Bien: bajo el objetivo de ${clp(target)}.` : `Sobre el objetivo de ${clp(target)}.`) : `Objetivo: ${clp(target)} o menos.`}
            </div>
          </Card>
        </motion.div>
      </div>
    </motion.div>
  )
}

// bg fijo (ej. #ecfdf5) se sacó del map: era un fondo opaco que en oscuro
// quedaba como una pastilla clara pegada de más — Badge ya resuelve
// color+alpha (y su versión oscura) solo, con el mismo `c`.
const ACTIONS = {
  scale: { l: 'Aumentar inversión', c: '#16a34a' },
  reallocate: { l: 'Redistribuir presupuesto', c: '#d97706' },
  pause: { l: 'Pausar', c: '#e11d48' },
  keep: { l: 'Mantener', c: '#64748b' },
}

// El plan de gestión que propone Claude: recomienda acciones, no gasta.
function OptimizePanel({ opt, onClose }) {
  return (
    <Card className="p-5 space-y-3 border-champagne bg-champagne/20">
      <div className="flex items-center justify-between">
        <SectionTitle className="flex items-center gap-2"><Sparkles size={16} className="text-gold-deep" /> Qué conviene cambiar</SectionTitle>
        <div className="flex items-center gap-2">
          {opt.mode === 'live' && <Badge color="#16a34a">Hecho con IA</Badge>}
          <Button variant="ghost" onClick={onClose} aria-label="Cerrar plan"><X size={15} /></Button>
        </div>
      </div>
      <p className="text-sm text-zinc-700">{opt.plan}</p>
      <div className="space-y-2">
        {opt.recommendations.map((r, i) => {
          const a = ACTIONS[r.action] || ACTIONS.keep
          return (
            <div key={i} className="neu neu-tile flex items-start gap-3 p-3">
              <Badge color={a.c} className="shrink-0">{a.l}</Badge>
              <div>
                <div className="text-sm font-medium">{r.name}</div>
                <div className="text-xs text-zinc-500">{r.reason}</div>
              </div>
            </div>
          )
        })}
      </div>
      <div className="text-[11px] text-zinc-400">Son recomendaciones: nada se gasta ni se aplica automáticamente. Los cambios se hacen en Meta.</div>
    </Card>
  )
}

// Mismo trazo que <Eyebrow>, pero como <label> para que cada input quede nombrado.
const LABEL = 'block mb-1.5 text-[11px] font-semibold uppercase tracking-[0.13em] text-pewter'

// Config de marketing POR CLIENTE: cuenta Meta, presupuesto y zonas (default Santiago).
function ClientConfig({ client, onClose }) {
  const clientLabel = useClientLabel()
  const qc = useQueryClient()
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['marketing', client], queryFn: () => api.marketing(client) })
  const cfg = data?.config || {}
  const [vals, setVals] = useState(null)
  const v = vals ?? {
    ad_account: cfg.ad_account || '',
    monthly_budget_clp: cfg.monthly_budget_clp || '',
    regions: (cfg.regions || ['Santiago (RM)']).join(', '),
  }
  const set = (k, val) => setVals({ ...v, [k]: val })
  const save = async () => {
    try {
      await api.setMarketing(client, {
        ad_account: v.ad_account.trim() || null,
        monthly_budget_clp: Number(v.monthly_budget_clp) || null,
        regions: v.regions.split(',').map((s) => s.trim()).filter(Boolean),
      })
      qc.invalidateQueries({ queryKey: ['marketing', client] })
      qc.invalidateQueries({ queryKey: ['campaigns', client] })
      toast.success('Configuración de marketing guardada')
      onClose?.()
    } catch (e) { toast.error('No se pudo guardar: ' + e.message) }
  }
  const gate = pageState({ isLoading, error, onRetry: refetch, skeleton: <Skeleton className="h-32 w-full" /> })
  if (gate) return gate
  return (
    <Card className="p-5 space-y-4">
      <div className="flex items-center justify-between">
        <SectionTitle>Cuenta de marketing · <span className="text-gold-deep">{clientLabel(client)}</span></SectionTitle>
        <Button variant="ghost" onClick={onClose} aria-label="Cerrar configuración"><X size={15} /></Button>
      </div>
      <p className="text-xs text-zinc-500 -mt-1">La cuenta publicitaria se asigna solo a este negocio. El token correspondiente se guarda en Configuración.</p>
      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2"><label htmlFor="mk-account" className={LABEL}>Cuenta publicitaria Meta (act_…)</label>
          <Input id="mk-account" value={v.ad_account} onChange={(e) => set('ad_account', e.target.value)} placeholder="act_123456789 (vacío = sin conectar)" /></div>
        <div><label htmlFor="mk-budget" className={LABEL}>Presupuesto mensual (CLP)</label>
          <Input id="mk-budget" type="number" min="0" step="1000" value={v.monthly_budget_clp} onChange={(e) => set('monthly_budget_clp', e.target.value)} placeholder="Ej. 150000" /></div>
        <div><label htmlFor="mk-regions" className={LABEL}>Zonas (foco Chile)</label>
          <Input id="mk-regions" value={v.regions} onChange={(e) => set('regions', e.target.value)} placeholder="Santiago (RM), Valparaíso" /></div>
      </div>
      <div><Button variant="primary" onClick={save}>Guardar cambios</Button></div>
    </Card>
  )
}
