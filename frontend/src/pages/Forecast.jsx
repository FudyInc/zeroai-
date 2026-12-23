import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { TrendingUp } from 'lucide-react'
import { api } from '../lib/api'
import { errorText } from '../lib/util'
import { Button, Card, CountUp, Skeleton, pageState, Eyebrow, Badge } from '../components/ui'
import { Segmented } from '../components/Segmented'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'
import { useApp } from '../App'
import { NoClient } from './Dashboard'
import { rise, fade, surface, stagger } from '../lib/motion'
import { useClientLabel } from '../lib/clientLabels'

const SCENARIOS = [
  { value: 'conservador', label: 'Conservador' },
  { value: 'base', label: 'Base' },
  { value: 'optimista', label: 'Optimista' },
]
const FACTOR = { conservador: 0.8, base: 1, optimista: 1.25 }

export default function Forecast() {
  const clientLabel = useClientLabel()
  const { client } = useApp()
  const [scen, setScen] = useState('base')
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['forecast', client], queryFn: () => api.forecast(client), enabled: !!client,
  })
  if (!client) return <NoClient />

  // El cálculo pasa por el motor y puede tardar: el hero se pinta desde el primer
  // momento y la espera va dentro de la sección, con un texto que dice qué se espera.
  // Antes la página era solo bloques grises, sin título, hasta que el motor contestaba.
  const gate = pageState({
    isLoading, error: error && { message: errorText(error) }, onRetry: refetch,
    skeleton: (
      <div className="space-y-4">
        <p className="text-sm text-zinc-500">Calculando la proyección… puede tardar unos segundos.</p>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24 w-full" />)}</div>
      </div>
    ),
  })
  const f = data?.forecast
  const ready = !!(f?.projection && f.assumptions && f.inputs)
  // La cuenta parte de los contactados: sin ninguno, todo da cero y no proyecta nada.
  const empty = ready && !f.inputs.contacted
  const p = f?.projection, a = f?.assumptions, i = f?.inputs
  const k = FACTOR[scen]
  const stats = ready && !empty ? [
    { l: 'Respuestas esperadas', v: Math.round(p.expected_replies * k), prefix: '~' },
    { l: 'Reuniones', v: Math.round(p.expected_meetings * k), prefix: '~' },
    { l: 'Ventas', v: Math.round(p.expected_wins * k), prefix: '~' },
    { l: 'Monto en ventas', v: Math.round(p.expected_pipeline_clp * k), prefix: '$' },
  ] : []
  const pct = (v) => (typeof v === 'number'
    ? (v * 100).toLocaleString('es-CL', { maximumFractionDigits: 1 }) + '%' : '—')
  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={fade}>
        <WorkspaceHero eyebrow="Forecast" title={`Ventas esperadas de ${clientLabel(client)}`}
          description="Cuántas respuestas, reuniones y ventas podrían salir de los leads ya contactados."
          icon={TrendingUp}
          aside={ready && !empty && data.mode === 'live' ? { label: 'Monto en ventas', value: `$${Math.round(p.expected_pipeline_clp * k).toLocaleString('es-CL')}`, detail: `Escenario ${scen} · estimado con IA` } : undefined} />
      </motion.div>

      <section className="workspace-section">
        <WorkspaceSectionHeading title="Resultado estimado"
          description="Cambia el escenario para comparar un resultado más prudente o más optimista." />
      {gate}
      {!gate && !ready && (
        <Card className="p-5 text-sm text-zinc-600 flex items-center justify-between gap-4" role="alert">
          <span>El servidor respondió sin la proyección. Vuelve a intentarlo en unos minutos.</span>
          <Button variant="soft" onClick={() => refetch()}>Reintentar</Button>
        </Card>
      )}
      {empty && (
        <Card className="flex items-center justify-between gap-4 p-5 text-sm text-zinc-600">
          <span>Todavía no hay leads contactados, así que no hay nada que proyectar. Contacta a los primeros y vuelve aquí.</span>
          <Button asChild variant="soft"><Link to="/pipeline">Ir a Pipeline</Link></Button>
        </Card>
      )}
      {ready && !empty && <>
      <motion.div className="flex items-center justify-between gap-3 flex-wrap" variants={fade}>
        <Segmented options={SCENARIOS} value={scen} onChange={setScen} />
        <div className="flex items-center gap-2 flex-wrap">
          {/* De dónde salieron estas tasas. `_agent_op` cae al mock cuando el motor real
              falla o devuelve vacío, y manda el modo justo para que se pueda decir; esta
              página lo recibía y lo ignoraba, así que un forecast simulado se veía igual
              que uno real. Mismo patrón que Campanas.jsx y Vender.jsx. */}
          {data?.mode && (
            <Badge color={data.mode === 'live' ? '#16a34a' : '#64748b'}>
              {data.mode === 'live' ? 'Estimado con IA' : data.mode === 'base_rates' ? 'Tasas de referencia, sin IA' : 'Cifras simuladas'}
            </Badge>
          )}
          <span className="text-xs text-zinc-400">
            {scen === 'base'
              ? 'Resultado sin ajustes'
              : `Resultado base multiplicado por ${k.toLocaleString('es-CL')}`}
          </span>
        </div>
      </motion.div>
      <motion.div className="grid grid-cols-2 lg:grid-cols-4 gap-4" variants={stagger()} initial="hidden" animate="show">
        {stats.map((s) => (
          <motion.div key={s.l} variants={surface}>
            <Card interactive className="p-5">
              <Eyebrow>{s.l}</Eyebrow>
              <div className="text-[28px] leading-none font-display font-extrabold tracking-tight text-brand mt-2.5 tabular-nums">{s.prefix}<CountUp value={s.v} /></div>
            </Card>
          </motion.div>
        ))}
      </motion.div>
      </>}
      </section>
      {ready && !empty && <section className="workspace-section">
        <WorkspaceSectionHeading title="Cómo se calculó"
          description="Los datos y porcentajes detrás de la proyección." />
      <motion.div variants={surface}>
        <Card className="p-5 text-sm text-zinc-600">
        Leads: {i.discovered} encontrados, {i.qualified} calificados y {i.contacted} contactados.<br />
        De los contactados responde el {pct(a.reply_rate)}; de ellos, el {pct(a.meeting_rate)} llega a reunión y el {pct(a.win_rate)} de esas reuniones termina en venta. Venta promedio: ${(a.avg_deal_value_clp || 0).toLocaleString('es-CL')}.
        {f.commentary && <div className="mt-3 text-zinc-500 italic">{f.commentary}</div>}
        </Card>
      </motion.div>
      </section>}
    </motion.div>
  )
}
