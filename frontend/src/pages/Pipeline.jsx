import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { toast } from 'sonner'
import { AlertTriangle, ChevronsLeftRight, Clock, Columns3, RefreshCw, Search, X } from 'lucide-react'
import { api } from '../lib/api'
import { STAGES, scoreColor } from '../lib/util'
import { Button, Input, Select, Skeleton, pageState, StageSelect } from '../components/ui'
import { leadIdentity } from '../lib/leadIdentity'
import { Segmented } from '../components/Segmented'
import { Toggle } from '../components/ui/neu/toggle'
import { useApp } from '../App'
import { NoClient } from './Dashboard'
import { rise, fade, surface, stagger, staggerDense } from '../lib/motion'
import LeadRoute from '../components/LeadRoute'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'
import PipelineRun from '../components/PipelineRun'
import PoolEdgeExcelReview from '../components/PoolEdgeExcelReview'
import PipelineCardActions from '../components/PipelineCardActions'
import { useClientLabel } from '../lib/clientLabels'
import {
  DIAS_ESTANCADO, TABLERO, columnas, diasSinMovimiento, estaEstancado, haceTexto,
  hayFiltros, origenesDisponibles,
} from '../lib/pipeline-vista'

const DENSITY = [{ value: 'comodo', label: 'Cómodo' }, { value: 'compacto', label: 'Compacto' }]
const FILTROS_VACIOS = { q: '', origen: '', soloEstancados: false }

export default function Pipeline() {
  const clientLabel = useClientLabel()
  const { client, openLead, runId, setRunId, scoped, role } = useApp()
  const qc = useQueryClient()
  const nav = useNavigate()
  const { data: board, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ['board', client], queryFn: () => api.board(client), enabled: !!client,
    refetchOnWindowFocus: 'always',
  })
  // Con la nube caída el CRM sirve su copia local: el tablero lo dice en vez de parecer completo.
  const { data: health } = useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 60_000, refetchOnWindowFocus: 'always', retry: false })
  const crmOrigen = health?.crm
  const crmPrevio = useRef(crmOrigen)
  // Si la nube cae o vuelve, el aviso y las tarjetas cambian juntos.
  useEffect(() => {
    if (crmPrevio.current && crmOrigen && crmPrevio.current !== crmOrigen) qc.invalidateQueries({ queryKey: ['board'] })
    if (crmOrigen) crmPrevio.current = crmOrigen
  }, [crmOrigen, qc])
  const drag = useRef(null)           // { key, from }
  const [arrastrando, setArrastrando] = useState(false)
  const [over, setOver] = useState(null)
  const [dense, setDense] = useState('comodo')
  const compact = dense === 'compacto'
  const [filtros, setFiltros] = useState(FILTROS_VACIOS)
  /* Columnas de cierre que el usuario desplegó. Arrancan plegadas para que el tablero
     respire; plegadas igual reciben lo que se suelta encima. */
  const [abiertas, setAbiertas] = useState(() => new Set())
  /* Leads con una acción rápida en vuelo: sus botones de mover se apagan para que un
     doble clic no avance dos etapas. */
  const [moviendo, setMoviendo] = useState(() => new Set())

  // Los filtros son por cliente: al cambiar de negocio no se arrastra una búsqueda ajena.
  useEffect(() => { setFiltros(FILTROS_VACIOS) }, [client])

  /* Si la tarjeta arrastrada se desmonta a medio camino (un refetch la cambió de
     columna), el navegador no emite su dragend: este respaldo a nivel de ventana
     evita que "Suelta aquí" y el resaltado queden pegados. */
  useEffect(() => {
    const limpiar = () => { drag.current = null; setOver(null); setArrastrando(false) }
    window.addEventListener('dragend', limpiar)
    window.addEventListener('drop', limpiar)
    return () => { window.removeEventListener('dragend', limpiar); window.removeEventListener('drop', limpiar) }
  }, [])

  /* Plegar y desplegar cambia el control que tenía el foco: se lo devolvemos al
     control equivalente de la misma columna, para no dejar el teclado en <body>. */
  const plegables = useRef({})
  const enfocar = useRef(null)
  useEffect(() => {
    if (!enfocar.current) return
    plegables.current[enfocar.current]?.focus()
    enfocar.current = null
  }, [abiertas])

  /* El operador no pasa por Leads: tras "Buscar leads" aterriza acá, así que el avance de
     la corrida se muestra acá (mismo panel que Leads) y, tras un F5, se reengancha con la
     corrida viva de su cliente. Los demás roles siguen viéndolo en Leads. */
  useEffect(() => {
    if (!scoped || runId || !client) return
    let vivo = true
    api.pipelineRuns(10)
      .then((rs) => {
        const activa = rs.find((r) => r.estado === 'corriendo' && r.cliente === client)
        if (vivo && activa) setRunId?.(activa.run)
      })
      .catch(() => { /* sin corridas que recordar: no hay nada que reenganchar */ })
    return () => { vivo = false }
  }, [client, scoped])   // eslint-disable-line react-hooks/exhaustive-deps

  const etapas = board?.stages
  /* Un solo "ahora" por carga de datos: columnas, contadores y tarjetas miden contra
     el mismo instante, así no se contradicen al cruzar la medianoche. */
  const ahora = useMemo(() => Date.now(), [etapas])   // eslint-disable-line react-hooks/exhaustive-deps
  const cols = useMemo(() => columnas(etapas || [], filtros, ahora), [etapas, filtros, ahora])
  const origenes = useMemo(() => origenesDisponibles(etapas || []), [etapas])

  if (!client) return <NoClient />

  const move = async (k, s) => {
    try { await api.moveStage(client, k, s); qc.invalidateQueries(); toast.success('Lead movido a ' + STAGES[s].l) }
    catch (e) { toast.error('No se pudo mover: ' + e.message) }
  }

  const marcar = (k, on) => setMoviendo((m) => {
    const n = new Set(m)
    if (on) n.add(k); else n.delete(k)
    return n
  })

  /* Acción rápida: mueve como `move`, pero el aviso trae "Deshacer", que devuelve el
     lead a la etapa que tenía (crm.set_stage es incondicional, así que volver atrás
     es válido; queda en el historial como un movimiento más). */
  const moverRapido = async (r, destino) => {
    const desde = r.stage
    marcar(r.key, true)
    try {
      await api.moveStage(client, r.key, destino)
      // Se espera el refresco: así los botones no se reactivan con la etapa vieja.
      await qc.invalidateQueries()
      toast.success(`${leadIdentity(r).title} pasó a ${STAGES[destino].l}`, {
        action: {
          label: 'Deshacer',
          onClick: async () => {
            /* Si el lead se movió otra vez después (otra acción, arrastre, detalle),
               deshacer pisaría ese cambio: mejor avisar y no tocarlo. */
            const actual = qc.getQueryData(['board', client])?.stages
              ?.find((s) => s.leads?.some((l) => l.key === r.key))?.stage
            if (actual && actual !== destino) {
              toast.info('El lead ya cambió de etapa; no se deshizo.')
              return
            }
            try {
              await api.moveStage(client, r.key, desde)
              qc.invalidateQueries()
              toast.success('Vuelto a ' + STAGES[desde].l)
            } catch (e) { toast.error('No se pudo deshacer: ' + e.message) }
          },
        },
      })
    } catch (e) { toast.error('No se pudo mover: ' + e.message) }
    finally { marcar(r.key, false) }
  }

  // Mismo camino que el aviso global de WhatsApp (App.jsx / AttentionCard.jsx).
  const abrirChat = (chatId) => nav('/whatsapp?tab=bandeja#wa-bandeja', { state: { waChat: chatId, client } })

  const onDrop = (stage) => {
    const d = drag.current
    setOver(null); setArrastrando(false); drag.current = null
    if (d && d.from !== stage) move(d.key, stage)
  }

  const totalLeads = (etapas || []).reduce((total, stage) => total + stage.leads.length, 0)
  const visibles = cols.reduce((n, c) => n + c.leads.length, 0)
  const estancadosTotal = (etapas || []).reduce(
    (n, s) => n + s.leads.filter((l) => estaEstancado(l, ahora)).length, 0)
  const filtrando = hayFiltros(filtros)
  const set = (patch) => setFiltros((f) => ({ ...f, ...patch }))
  const alternar = (stage) => { enfocar.current = stage; setAbiertas((a) => {
    const n = new Set(a)
    if (n.has(stage)) n.delete(stage); else n.add(stage)
    return n
  }) }

  const gate = pageState({
    isLoading, error, onRetry: refetch,
    skeleton: <div className="flex gap-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-64 w-64 shrink-0" />)}</div>,
  })
  if (gate) return gate

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={fade}>
        <WorkspaceHero
          eyebrow="Gestión comercial"
          title="Pipeline"
          description={`Los leads de ${clientLabel(client)}, ordenados por etapa.`}
          icon={Columns3}
          aside={{
            label: 'Leads en el tablero',
            value: totalLeads.toLocaleString('es-CL'),
            detail: estancadosTotal
              ? `${estancadosTotal.toLocaleString('es-CL')} sin movimiento hace más de ${DIAS_ESTANCADO} días`
              : `Distribuidos en ${TABLERO.length} etapas`,
          }}
        />
      </motion.div>
      {(crmOrigen === 'respaldo_local_retenido' || health?.faltan_datos_nube) && (
        <div role="status" className="neu neu-tile p-4 text-sm text-amber-800 dark:text-amber-300 flex items-start gap-2">
          <AlertTriangle size={16} aria-hidden="true" className="shrink-0 mt-0.5" />
          <span>{crmOrigen === 'pc'
            ? 'Faltan datos antiguos que siguen en la nube anterior. Lo que hagas aquí se guarda en el servidor.'
            : 'Este tablero está incompleto: la base de datos en la nube no responde y aquí solo aparecen los leads guardados en el servidor. Lo que muevas queda en esa copia y habrá que sincronizarlo cuando vuelva la nube.'}</span>
        </div>
      )}
      {scoped && runId && (
        <div className="mb-4">
          <PipelineRun runId={runId} onFin={() => qc.invalidateQueries({ queryKey: ['board'] })} />
        </div>
      )}

      <section className="workspace-section" aria-label="Tablero de etapas">
        <WorkspaceSectionHeading
          title="Etapas"
          description="Arrastra una tarjeta a otra columna o pasa el mouse sobre ella para abrir el chat, avanzarla o descartarla. Haz clic para ver el detalle."
        >
          <div className="flex items-center gap-2 flex-wrap">
            <Button variant="soft" onClick={() => refetch()} disabled={isFetching} aria-busy={isFetching}>
              <RefreshCw size={14} className={isFetching ? 'animate-spin' : ''} />
              {isFetching ? 'Actualizando…' : 'Actualizar'}
            </Button>
            <Segmented options={DENSITY} value={dense} onChange={setDense} label="Densidad de las tarjetas" />
          </div>
        </WorkspaceSectionHeading>

        {/* Barra de herramientas: todo filtra en el navegador sobre lo que ya trajo /api/board. */}
        <div role="search" className="mb-3 flex flex-wrap items-center gap-2">
          <label className="relative min-w-64 flex-1 max-w-md">
            <span className="sr-only">Buscar lead</span>
            <Search size={14} aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
            <Input
              type="search"
              value={filtros.q}
              onChange={(e) => set({ q: e.target.value })}
              placeholder="Buscar por nombre, empresa o teléfono"
              className="pl-9"
            />
          </label>
          <Select
            value={filtros.origen}
            onChange={(e) => set({ origen: e.target.value })}
            aria-label="Filtrar por origen"
          >
            <option value="">Todos los orígenes</option>
            {origenes.map((o) => (
              <option key={o.value} value={o.value}>{o.label} ({o.n})</option>
            ))}
          </Select>
          <Toggle
            type="button"
            pressed={filtros.soloEstancados}
            onPressedChange={(v) => set({ soloEstancados: v })}
            title={`Leads abiertos sin movimiento hace más de ${DIAS_ESTANCADO} días`}
            className="h-auto gap-1.5 px-3 py-2 [--neu-radius:999px] data-[state=on]:bg-amber-500/10 data-[state=on]:text-amber-800 dark:data-[state=on]:text-amber-300"
          >
            <Clock size={14} aria-hidden="true" />
            Solo estancados
            <span className="tabular-nums text-xs opacity-70">{estancadosTotal}</span>
          </Toggle>
          {filtrando && (
            <>
              <span className="text-xs text-zinc-500 tabular-nums" aria-live="polite">
                {visibles.toLocaleString('es-CL')} de {totalLeads.toLocaleString('es-CL')}
              </span>
              <Button
                variant="ghost"
                size="sm"
                type="button"
                onClick={() => setFiltros(FILTROS_VACIOS)}
                className="gap-1 px-2 text-zinc-500"
              >
                <X size={12} aria-hidden="true" /> Limpiar
              </Button>
            </>
          )}
        </div>

        <motion.div className="flex min-w-0 w-full gap-2 overflow-x-auto rounded-2xl p-2 pb-3" variants={stagger()} initial="hidden" animate="show">
        {cols.map(({ stage, leads, total, estancados, cierre }) => {
          const m = STAGES[stage] || { l: stage, c: '#94a3b8' }
          const isOver = over === stage
          const plegada = cierre && !abiertas.has(stage)
          const dropProps = {
            onDragOver: (e) => { e.preventDefault(); if (over !== stage) setOver(stage) },
            onDragLeave: (e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOver((s) => (s === stage ? null : s)) },
            onDrop: (e) => { e.preventDefault(); onDrop(stage) },
          }
          const fondo = isOver ? 'neu-pressed neu-tile bg-champagne/30 outline-2 outline-gold/50' : 'neu-pressed neu-tile'

          if (plegada) {
            return (
              <motion.button
                key={stage}
                type="button"
                variants={fade}
                {...dropProps}
                ref={(el) => { plegables.current[stage] = el }}
                onClick={() => alternar(stage)}
                aria-expanded={false}
                aria-label={`${m.l}: ${filtrando && leads.length !== total ? `${leads.length} de ${total}` : leads.length} leads. Desplegar columna`}
                title={`Desplegar ${m.l}`}
                className={'focus-ring shrink-0 w-12 rounded-xl py-3 flex flex-col items-center gap-3 ' + fondo}
              >
                <span className="w-2 h-2 rounded-full" style={{ background: m.c }} />
                <span className="bg-white dark:bg-zinc-100 text-zinc-500 rounded-full px-1.5 py-0.5 text-[11px] tabular-nums">{leads.length}</span>
                <span className="text-xs font-semibold uppercase tracking-wide [writing-mode:vertical-rl] rotate-180" style={{ color: m.c }}>{m.l}</span>
              </motion.button>
            )
          }

          return (
            <motion.div
              key={stage}
              variants={fade}
              {...dropProps}
              className={'flex-1 basis-0 min-w-[9.25rem] rounded-xl p-2 transition-colors ' + fondo}
            >
              <div className="flex items-center gap-1.5 px-1 pt-1 text-xs font-semibold" style={{ color: m.c }}>
                <span className="w-2 h-2 rounded-full shrink-0" style={{ background: m.c }} />
                <span className="truncate" title={m.l}>{m.l}</span>
                <span className="ml-auto flex items-center gap-1.5">
                  <span
                    className="bg-white dark:bg-zinc-100 text-zinc-500 rounded-full px-2 py-0.5 text-[11px] tabular-nums"
                    title={filtrando && leads.length !== total ? `${leads.length} de ${total} con los filtros actuales` : undefined}
                  >
                    {filtrando && leads.length !== total ? `${leads.length}/${total}` : leads.length}
                  </span>
                  {cierre && (
                    <Button
                      variant="ghost"
                      size="icon"
                      type="button"
                      ref={(el) => { plegables.current[stage] = el }}
                      onClick={() => alternar(stage)}
                      aria-expanded
                      aria-label={`Plegar ${m.l}`}
                      title={`Plegar ${m.l}`}
                      className="h-5 w-5 text-zinc-400"
                    >
                      <ChevronsLeftRight size={13} aria-hidden="true" />
                    </Button>
                  )}
                </span>
              </div>
              {/* Siempre ocupa su línea: así las tarjetas de todas las columnas parten a la misma altura. */}
              <div className="mb-2 h-4 px-1 text-[11px] text-amber-700 dark:text-amber-300 tabular-nums" title={estancados ? `Sin movimiento hace más de ${DIAS_ESTANCADO} días` : undefined}>
                {estancados > 0 && `${estancados} ${estancados === 1 ? 'estancado' : 'estancados'}`}
              </div>
              <motion.div className="space-y-2 min-h-[60px]" variants={staggerDense()}>
                {leads.map((r) => {
                  const identity = leadIdentity(r)
                  const dias = diasSinMovimiento(r, ahora)
                  const quieto = estaEstancado(r, ahora)
                  const linea = [identity.company, identity.phone].filter(Boolean).join(' · ')
                  return (
                  <motion.div
                    key={r.key}
                    layout
                    variants={surface}
                    draggable
                    onDragStart={() => { drag.current = { key: r.key, from: stage }; setArrastrando(true) }}
                    onDragEnd={() => { drag.current = null; setOver(null); setArrastrando(false) }}
                    onClick={() => openLead(r.key)}
                    className={'group relative cursor-grab active:cursor-grabbing neu neu-tile [transition:translate_.2s_ease,box-shadow_.2s_ease] hover:-translate-y-0.5 hover:[--neu-depth:0.8] ' + (compact ? 'p-2.5' : 'p-3')}
                  >
                    <PipelineCardActions
                      lead={r}
                      nombre={identity.title}
                      ocupado={moviendo.has(r.key)}
                      onChat={abrirChat}
                      onMover={(destino) => moverRapido(r, destino)}
                      onDetalle={() => openLead(r.key)}
                    />
                    <div className="flex justify-between items-start gap-2">
                      <div className={'min-w-0 break-words font-semibold leading-snug ' + (compact ? 'text-sm' : '')}>{identity.title}</div>
                      <span className="font-extrabold tabular-nums" style={{ color: scoreColor(r.score) }} title="Puntaje">{r.score ?? '—'}</span>
                    </div>
                    {linea && <div className="text-xs text-zinc-500 mt-1 break-words">{linea}</div>}
                    {/* Va en ambas densidades: son 4px y en compacto es lo único que
                        queda del recorrido, que es justo cuando más se agradece. */}
                    <LeadRoute lead={r} compact />
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5">
                      {dias != null ? (
                        <span
                          className={'inline-flex items-center gap-1 whitespace-nowrap text-[11px] tabular-nums ' + (quieto ? 'text-amber-700 dark:text-amber-300 font-medium' : 'text-zinc-400')}
                          title={quieto ? `Sin movimiento hace más de ${DIAS_ESTANCADO} días` : 'Último movimiento'}
                        >
                          {quieto && <Clock size={11} aria-hidden="true" />}
                          {haceTexto(dias)}
                          {quieto && <span className="sr-only"> (estancado)</span>}
                        </span>
                      ) : <span />}
                      {/* En ambas densidades: el detalle (LeadModal) no cambia la etapa,
                          y sin esto el teclado no tendría cómo mover un lead. */}
                      <StageSelect value={r.stage} onClick={(e) => e.stopPropagation()} onChange={(e) => move(r.key, e.target.value)}
                        draggable={false}
                        aria-label={`Etapa de ${identity.title}`} className="max-w-full py-0.5 pl-2 pr-6 text-[11px]" />
                    </div>
                  </motion.div>
                )})}
                {leads.length === 0 && arrastrando && (
                  <div className="text-[12px] text-zinc-500 text-center py-6 border border-dashed border-zinc-300 rounded-xl">
                    Suelta aquí
                  </div>
                )}
              </motion.div>
            </motion.div>
          )
        })}
        </motion.div>
      </section>

      {client === 'losetaschile' && (role === 'admin' || role === 'operador') && (
        <PoolEdgeExcelReview client={client} />
      )}
    </motion.div>
  )
}
