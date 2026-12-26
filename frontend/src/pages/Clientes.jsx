import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, Link } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { ArrowRight, KeyRound, MessageCircle, Plus, Search, Wallet } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../lib/api'
import { useDismiss } from '../hooks/useDismiss'
import { Card, Skeleton, Select, Input, Button, Badge, CountUp, pageState, SectionTitle } from '../components/ui'
import { Progress } from '../components/ui/neu/progress'
import { useApp } from '../App'
import AccesoCliente from '../components/AccesoCliente'
import ConfirmDialog from '../components/ConfirmDialog'
import { canSeePage } from '../lib/roles'
import { rise, fade, surface, stagger, overlay, dialog } from '../lib/motion'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'
import { useClientLabel } from '../lib/clientLabels'
import { resumenAgente, textoPasos, mostrarBusqueda, filtrarClientes, rutaOnboarding } from '../lib/clientes-tarjeta'

const clp = (n) => '$' + Math.round(n || 0).toLocaleString('es-CL')

const COLOR_ESTADO = { listo: '#16a34a', falta: '#d97706', desconocido: '#8C929B' }

export default function Clientes() {
  const clientLabel = useClientLabel()
  const { setClient, role } = useApp()
  const nav = useNavigate()
  const qc = useQueryClient()
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['accounts'], queryFn: api.accounts })
  const [creating, setCreating] = useState(false)
  const [consulta, setConsulta] = useState('')
  const [cambio, setCambio] = useState(null)   // { client, desde, hasta }: plan por confirmar
  const [acceso, setAcceso] = useState(null)   // negocio cuyo acceso y saldo se administra
  const veOnboarding = canSeePage('/clientes/:id/onboarding', role, !!role)

  const changePlan = async (client, tier) => {
    try {
      await api.setPlan(client, tier)
      qc.invalidateQueries({ queryKey: ['accounts'] })
      toast.success('Plan actualizado')
    } catch (e) { toast.error('No se pudo cambiar el plan: ' + e.message) }
  }

  // Alta real de cliente: registra el plan (mismo POST que changePlan) y lleva directo
  // al paso a paso del onboarding (ficha, catálogo, WhatsApp…), scopeado al cliente
  // recién creado vía setClient. Sin permiso de onboarding, cae en /whatsapp como antes.
  const afterCreate = (id) => {
    qc.invalidateQueries({ queryKey: ['accounts'] })
    qc.invalidateQueries({ queryKey: ['clients'] })
    setClient(id)
    setCreating(false)
    nav(veOnboarding ? rutaOnboarding(id) : '/whatsapp?tab=agente')
  }

  const gate = pageState({
    isLoading, error, onRetry: refetch,
    skeleton: (
      <div className="space-y-4">
        <Skeleton className="h-24 w-full max-w-xs" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-36 w-full" />)}</div>
      </div>
    ),
  })
  if (gate) return gate
  const { accounts, mrr_clp, plans } = data
  const visibles = filtrarClientes(accounts, consulta, clientLabel)
  const plan = (tier) => `${plans[tier]?.segment || tier} (${plans[tier]?.price_clp ? clp(plans[tier].price_clp) + ' al mes' : 'precio a medida'})`
  const abrir = (client, ruta) => { setClient(client); nav(ruta) }

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={surface}>
        <WorkspaceHero eyebrow="Cartera de negocios" title="Clientes"
          description="El estado del agente de WhatsApp de cada negocio, y qué le falta para responder solo."
          icon={Wallet}
          aside={{ label: 'Ingreso mensual', value: <span className="tabular-nums">$<CountUp value={mrr_clp} /></span>, detail: `${accounts.length} cliente${accounts.length !== 1 ? 's' : ''}` }}>
          <Button variant="accent" onClick={() => setCreating(true)}><Plus size={15} /> Nuevo cliente</Button>
        </WorkspaceHero>
      </motion.div>

      <section className="workspace-section">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <WorkspaceSectionHeading eyebrow="Cartera" title="Negocios activos"
            description="Cada tarjeta dice si el agente está listo y abre su WhatsApp o su alta." />
          {mostrarBusqueda(accounts.length) && (
            <label className="relative w-full max-w-xs">
              <span className="sr-only">Buscar cliente</span>
              <Search size={14} aria-hidden className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
              <Input type="search" value={consulta} onChange={(e) => setConsulta(e.target.value)} placeholder="Buscar cliente" className="pl-8" />
            </label>
          )}
        </div>
      {accounts.length === 0 ? (
        <motion.div className="py-16 text-center text-zinc-400" variants={fade}>
          Sin clientes aún. Da de alta el primero con <b className="text-zinc-500">"Nuevo cliente"</b>.
        </motion.div>
      ) : visibles.length === 0 ? (
        <motion.div className="py-12 text-center text-sm text-zinc-400" variants={fade}>
          Ningún cliente coincide con «{consulta.trim()}».
        </motion.div>
      ) : (
        <motion.div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5" variants={stagger()} initial="hidden" animate="show">
          {visibles.map((a) => (
            <motion.div key={a.client} variants={surface}>
              <ClienteCard cuenta={a} plans={plans} nombre={clientLabel(a.client)} veOnboarding={veOnboarding}
                onPlan={(tier) => setCambio({ client: a.client, desde: a.tier, hasta: tier })} onAbrir={(ruta) => abrir(a.client, ruta)}
                onAcceso={!role || role === 'admin' ? () => setAcceso(a.client) : null} />
            </motion.div>
          ))}
        </motion.div>
      )}
      </section>

      {cambio && (
        <ConfirmDialog title={`¿Cambiar el plan de ${clientLabel(cambio.client)}?`} confirmLabel="Cambiar plan"
          onConfirm={() => changePlan(cambio.client, cambio.hasta)} onClose={() => setCambio(null)}>
          <p>Pasa de <b>{plan(cambio.desde)}</b> a <b>{plan(cambio.hasta)}</b>.</p>
          <p>Cambia el ingreso mensual que muestra el panel y los leads incluidos. No le avisa al cliente ni le cobra,
            y no toca el plan de su agente de WhatsApp.</p>
        </ConfirmDialog>
      )}

      {acceso && <AccesoCliente client={acceso} onClose={() => setAcceso(null)} onAbrirConexiones={() => abrir(acceso, '/conectar')} />}

      {creating && <NewClientModal plans={plans} existingClients={accounts.map((a) => a.client)} onClose={() => setCreating(false)} onCreated={afterCreate} />}
    </motion.div>
  )
}

/* Lo que importa para operar arriba (estado del agente, pasos del alta, WhatsApp);
   plan y leads abajo, en segundo plano. El checklist comparte caché con Onboarding. */
function ClienteCard({ cuenta: a, plans, nombre, veOnboarding, onPlan, onAbrir, onAcceso }) {
  const statusQ = useQuery({
    queryKey: ['onboarding-status', a.client], queryFn: () => api.onboardingStatus(a.client),
    enabled: veOnboarding, retry: false,
  })
  const resumen = resumenAgente(statusQ.data)
  const cargando = veOnboarding && statusQ.isLoading
  const pct = resumen.listos == null ? 0 : Math.round((resumen.listos / resumen.total) * 100)

  return (
    <Card interactive className="p-6 h-full flex flex-col">
      <div className="flex items-start justify-between gap-3">
        <SectionTitle className="capitalize text-base min-w-0 truncate">{nombre}</SectionTitle>
        {cargando ? <Skeleton className="h-5 w-14" />
          : veOnboarding && <Badge color={COLOR_ESTADO[resumen.estado]} className="shrink-0">{resumen.palabra}</Badge>}
      </div>

      {veOnboarding && (
        <div className="mt-3 space-y-2">
          {cargando ? <Skeleton className="h-4 w-3/4" />
            : <p className="text-sm text-zinc-600">{resumen.frase}</p>}
          <Link to={rutaOnboarding(a.client)} onClick={(e) => {
              if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return // nueva pestaña: que el navegador haga lo suyo
              e.preventDefault(); onAbrir(rutaOnboarding(a.client))
            }}
            className="group block rounded-lg focus-ring">
            <div className="flex items-center justify-between text-xs text-zinc-500 group-hover:text-gold-deep">
              <span className="tabular-nums">{cargando ? 'Leyendo pasos…' : textoPasos(resumen)}</span>
              <span className="inline-flex items-center gap-1 font-medium">{resumen.estado === 'listo' ? 'Ver alta' : 'Continuar alta'} <ArrowRight size={12} /></span>
            </div>
            <Progress value={pct} aria-hidden className="mt-1.5 h-1.5" />
          </Link>
        </div>
      )}

      <Button variant="soft" className="mt-4 w-full" onClick={() => onAbrir('/whatsapp')}>
        <MessageCircle size={14} /> Abrir su WhatsApp
      </Button>
      {onAcceso && (
        <Button variant="ghost" className="mt-2 w-full" onClick={onAcceso}>
          <KeyRound size={14} /> Acceso y conversaciones
        </Button>
      )}

      <div className="mt-auto pt-5">
        <div className="border-t border-zinc-200 pt-4 space-y-2">
          <div className="flex items-center justify-between gap-3 text-xs text-zinc-500">
            <span>{a.leads_per_mo ? `${a.leads_per_mo} leads/mes` : 'Leads a medida'}</span>
            <span className="font-semibold text-gold-deep tabular-nums">{a.price_clp ? clp(a.price_clp) : 'Custom'}</span>
          </div>
          <Select aria-label={`Plan de ${nombre}`} value={a.tier} onChange={(e) => onPlan(e.target.value)} className="w-full text-sm">
            {Object.entries(plans).map(([k, v]) => (
              <option key={k} value={k}>{v.segment} · {v.price_clp ? clp(v.price_clp) : 'Custom'}</option>
            ))}
          </Select>
          <Button variant="ghost" size="sm" onClick={() => onAbrir('/')}
            className="w-full gap-1 text-zinc-500 hover:text-gold-deep">
            Ver dashboard del negocio <ArrowRight size={12} />
          </Button>
        </div>
      </div>
    </Card>
  )
}

// Punto de entrada real de "dar de alta" un cliente — antes solo aparecía
// si ya le habías corrido una búsqueda de leads. El id se deriva igual que
// vendors/functions en el backend (api.py: alfanumérico en minúsculas), acá
// en el cliente para mostrar el preview antes de crear.
export function NewClientModal({ plans, existingClients = [], onClose, onCreated }) {
  useDismiss(true, onClose)
  const [name, setName] = useState('')
  const [tier, setTier] = useState(Object.keys(plans)[0] || 'GROWTH')
  const [busy, setBusy] = useState(false)
  const id = name.trim().toLowerCase().replace(/[^a-z0-9]/g, '')
  const alreadyExists = existingClients.includes(id)

  const create = async () => {
    if (!id || alreadyExists || busy) return
    setBusy(true)
    try {
      await api.setPlan(id, tier)
      toast.success(`${id} creado`)
      onCreated(id)
    } catch (e) {
      toast.error('No se pudo crear: ' + e.message)
    } finally { setBusy(false) }
  }

  return (
    <AnimatePresence>
      <motion.div
        className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm flex items-center justify-center p-4"
        {...overlay}
        onClick={onClose}
      >
        <motion.div
          className="neu-ground neu-overlay rounded-panel max-w-sm w-full p-6"
          {...dialog}
          onClick={(e) => e.stopPropagation()}
        >
          <div className="text-lg font-bold">Agregar negocio</div>
          <div className="text-xs text-zinc-400 mt-0.5 mb-4">Elige un nombre y un plan. Después podrás completar la ficha del negocio.</div>

          <label className="block text-[11px] text-zinc-400 mb-1">Nombre del negocio</label>
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Ej: Mar Austral" autoFocus
            onKeyDown={(e) => e.key === 'Enter' && create()} />
          <div className="text-[11px] text-zinc-400 mt-1">
            {alreadyExists ? <span className="text-rose-600">Este negocio ya existe. Elige otro nombre.</span>
              : id ? <>Se guardará como <code className="text-gold-deep font-medium">{id}</code></> : 'Escribe un nombre — se convierte en el id del cliente'}
          </div>

          <label className="block text-[11px] text-zinc-400 mb-1 mt-4">Plan</label>
          <Select value={tier} onChange={(e) => setTier(e.target.value)} className="w-full">
            {Object.entries(plans).map(([k, v]) => (
              <option key={k} value={k}>{v.segment} · {v.price_clp ? clp(v.price_clp) : 'Custom'}</option>
            ))}
          </Select>

          <div className="flex justify-end gap-2 mt-5">
            <Button variant="ghost" onClick={onClose} disabled={busy}>Cancelar</Button>
            <Button variant="accent" onClick={create} disabled={!id || alreadyExists || busy}>
              {busy ? 'Creando…' : 'Crear y configurar'}
            </Button>
          </div>
        </motion.div>
      </motion.div>
    </AnimatePresence>
  )
}
