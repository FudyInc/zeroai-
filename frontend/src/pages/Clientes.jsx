import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { ArrowRight, Plus, Wallet } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../lib/api'
import { useDismiss } from '../hooks/useDismiss'
import { Card, Skeleton, Select, Input, Button, CountUp, pageState, SectionTitle } from '../components/ui'
import { useApp } from '../App'
import { canSeePage } from '../lib/roles'
import { rise, fade, surface, stagger, overlay, dialog } from '../lib/motion'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'
import { useClientLabel } from '../lib/clientLabels'

const clp = (n) => '$' + Math.round(n || 0).toLocaleString('es-CL')

export default function Clientes() {
  const clientLabel = useClientLabel()
  const { setClient, role } = useApp()
  const nav = useNavigate()
  const qc = useQueryClient()
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['accounts'], queryFn: api.accounts })
  const [creating, setCreating] = useState(false)

  const changePlan = async (client, tier) => {
    try {
      await api.setPlan(client, tier)
      qc.invalidateQueries({ queryKey: ['accounts'] })
      toast.success('Plan actualizado')
    } catch (e) { toast.error('No se pudo cambiar el plan: ' + e.message) }
  }

  // Alta real de cliente: registra el plan (mismo POST que changePlan) y de
  // inmediato lleva a /whatsapp — ahí ya viven ficha/catálogo/vendedor
  // (KnowledgeCard/PricingCard/VendorPicker/DeployCard), scopeados al cliente
  // recién creado vía setClient. Sin esto, un cliente no aparecía en ningún
  // lado hasta tener un lead (fix de CORE: _all_client_ids en api.py).
  const afterCreate = (id) => {
    qc.invalidateQueries({ queryKey: ['accounts'] })
    qc.invalidateQueries({ queryKey: ['clients'] })
    setClient(id)
    setCreating(false)
    nav('/whatsapp?tab=agente')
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

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={surface}>
        <WorkspaceHero eyebrow="Cartera de negocios" title="Clientes"
          description="Administra los negocios, sus planes y el ingreso mensual desde un solo lugar."
          icon={Wallet}
          aside={{ label: 'Ingreso mensual', value: <span className="tabular-nums">$<CountUp value={mrr_clp} /></span>, detail: `${accounts.length} cliente${accounts.length !== 1 ? 's' : ''}` }}>
          <Button variant="accent" onClick={() => setCreating(true)}><Plus size={15} /> Nuevo cliente</Button>
        </WorkspaceHero>
      </motion.div>

      <section className="workspace-section">
        <WorkspaceSectionHeading eyebrow="01 / Cartera" title="Negocios activos"
          description="Consulta cada plan o entra al dashboard de un negocio." />
      {accounts.length === 0 ? (
        <motion.div className="py-16 text-center text-zinc-400" variants={fade}>
          Sin clientes aún. Da de alta el primero con <b className="text-zinc-500">"Nuevo cliente"</b>.
        </motion.div>
      ) : (
        <motion.div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5" variants={stagger()} initial="hidden" animate="show">
          {accounts.map((a) => (
            <motion.div key={a.client} variants={surface}>
              <Card interactive className="p-6 h-full">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <SectionTitle className="capitalize text-base">{clientLabel(a.client)}</SectionTitle>
                    <div className="text-xs text-zinc-500 mt-1">{a.leads_per_mo ? `${a.leads_per_mo} leads/mes` : 'leads a medida'}</div>
                  </div>
                  <div className="text-sm font-extrabold text-gold-deep tabular-nums shrink-0">{a.price_clp ? clp(a.price_clp) : 'Custom'}</div>
                </div>

                <div className="mt-4 space-y-3">
                  <div>
                    <label className="block text-[11px] font-semibold uppercase tracking-wide text-pewter mb-2">Plan</label>
                    <Select value={a.tier} onChange={(e) => changePlan(a.client, e.target.value)} className="w-full text-sm">
                      {Object.entries(plans).map(([k, v]) => (
                        <option key={k} value={k}>{v.segment} · {v.price_clp ? clp(v.price_clp) : 'Custom'}</option>
                      ))}
                    </Select>
                  </div>

                  <button onClick={() => { setClient(a.client); nav('/') }}
                    className="w-full text-sm text-gold-deep font-medium flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg hover:bg-champagne/10 transition">
                    Ver dashboard <ArrowRight size={14} />
                  </button>
                  {canSeePage('/clientes/:id/onboarding', role, !!role) && (
                    <button onClick={() => { setClient(a.client); nav(`/clientes/${encodeURIComponent(a.client)}/onboarding`) }}
                      className="w-full text-sm text-gold-deep font-medium flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg hover:bg-champagne/10 transition">
                      Onboarding del agente <ArrowRight size={14} />
                    </button>
                  )}
                </div>
              </Card>
            </motion.div>
          ))}
        </motion.div>
      )}
      </section>

      {creating && <NewClientModal plans={plans} existingClients={accounts.map((a) => a.client)} onClose={() => setCreating(false)} onCreated={afterCreate} />}
    </motion.div>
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
          className="bg-white dark:bg-zinc-50 rounded-2xl max-w-sm w-full p-6"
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
