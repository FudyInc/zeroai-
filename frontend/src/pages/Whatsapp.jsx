import { useEffect, useState } from 'react'
import { useLocation, useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { toast } from 'sonner'
import { MessageCircle, ArrowUpRight, SlidersHorizontal, Power, Cpu, Inbox, LifeBuoy, Bot, FlaskConical } from 'lucide-react'
import { api } from '../lib/api'
import { Card } from '../components/ui'
import { Progress } from '../components/ui/neu/progress'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '../components/ui/tabs'
import { useApp } from '../App'
import ClaudeCredit from '../components/ClaudeCredit'
import WhatsAppInbox from '../components/whatsapp/WhatsAppInbox'
import AgentTab from '../components/whatsapp/AgentTab'
import ProbarTab from '../components/whatsapp/ProbarTab'
import ReadinessStrip from '../components/whatsapp/ReadinessStrip'
import { resolveTab, openAttentionCount } from '../components/whatsapp/tabs'
import { whatsappEngine } from '../lib/motor-whatsapp'
import { showsAttentionQueue } from '../lib/whatsapp-attention'
import AttentionCard from '../components/AttentionCard'
import { rise, fade, surface } from '../lib/motion'
import './whatsapp.css'
import { useClientLabel } from '../lib/clientLabels'

/* El agente de WhatsApp, en un solo lugar y en cuatro pestañas: Bandeja (las
   conversaciones), Atención (lo que el agente no resolvió), Agente (qué sabe y
   cómo responde) y Probar (ensayo, comparación de casos y actividad). La pestaña
   va en la URL (?tab=) para poder enlazarla directo.

   Todas las pestañas quedan montadas aunque no se vean (forceMount): así no se
   pierde una ficha a medio escribir ni el chat de prueba al cambiar de pestaña, y
   las consultas son las mismas que cuando la página era un solo scroll. */

const TAB_ANCHOR = { knowledge: 'wa-ficha', rules: 'wa-reglas', number: 'wa-reglas', pricing: 'wa-precios' }
// Anclas que viven dentro de «Opciones avanzadas»: llegar a ellas abre el pliegue.
const ADVANCED_ANCHORS = new Set(['wa-reglas', 'wa-precios', 'wa-advanced-body'])

export default function Whatsapp() {
  const clientLabel = useClientLabel()
  const { client: ctxClient, role } = useApp()
  // Sin cliente por defecto: ese cliente de prueba ya se borró del CRM, y volver a
  // usarlo como fallback lo resucitaría en la base real con solo abrir la página.
  const client = ctxClient || ''
  const showQueue = showsAttentionQueue(client)
  const cfgQ = useQuery({ queryKey: ['config'], queryFn: api.config })

  const vendorsQ = useQuery({ queryKey: ['vendors'], queryFn: api.vendors })
  const assignedQ = useQuery({ queryKey: ['vendor', client], queryFn: () => api.vendorFor(client), enabled: !!client })
  const profileQ = useQuery({ queryKey: ['agent-profile', client], queryFn: () => api.agentProfile(client), enabled: !!client })
  const knowledgeQ = useQuery({ queryKey: ['knowledge', client], queryFn: () => api.knowledge(client), enabled: !!client })
  const readinessQ = useQuery({ queryKey: ['whatsapp-readiness', client], queryFn: () => api.whatsappReadiness(client), enabled: !!client })
  const integrationsQ = useQuery({ queryKey: ['integrations', client], queryFn: () => api.clientIntegrations(client), enabled: !!client })
  const leadsQ = useQuery({
    queryKey: ['leads', client, 'whatsapp-activity'],
    queryFn: () => api.leads(client, { group: 'todos', limit: 50 }),
    enabled: !!client,
  })
  // Solo lee la caché que ya llena AttentionCard (misma clave): no agrega peticiones.
  const attentionQ = useQuery({
    queryKey: ['whatsapp-attention', client, 'all'], queryFn: () => api.whatsappAttention(client, true),
    enabled: false,
  })

  const [selected, setSelected] = useState(null) // vendor_id elegido (aún sin desplegar)
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const assignedId = assignedQ.data?.vendor?.id
  useEffect(() => { setSelected(null) }, [client]) // al cambiar de empresa, volver a lo asignado
  const currentId = selected || assignedId
  const vendors = vendorsQ.data?.vendors || []
  const currentVendor = vendors.find((v) => v.id === currentId)

  const qc = useQueryClient()
  const deploy = useMutation({
    mutationFn: () => api.setVendor(client, currentId),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: ['vendor', client] })
      qc.invalidateQueries({ queryKey: ['whatsapp-readiness', client] })
      setSelected(null)
      toast.success(`Listo: ${d.vendor?.name || 'el agente'} atiende a los leads de ${clientLabel(client)}`)
    },
    onError: (e) => toast.error('No se pudo desplegar: ' + e.message),
  })

  const knowledgeSaved = (knowledgeQ.data?.knowledge || '').trim().length > 0
  const cfg = cfgQ.data
  const engine = whatsappEngine(cfg?.whatsapp_engine, client)
  const provider = integrationsQ.data?.whatsapp_provider
  const connected = provider === 'web'
    ? !!cfg?.whatsapp && !!readinessQ.data?.number_bound
    : !!integrationsQ.data?.whatsapp_cloud
  const inboxReady = connected && provider === 'web'
  const readyItems = readinessQ.data && [readinessQ.data.knowledge, readinessQ.data.response_rules,
    readinessQ.data.number_bound, (readinessQ.data.pricing_items || 0) > 0].filter(Boolean).length
  const attentionOpen = showQueue ? openAttentionCount(attentionQ.data) : null

  const [params, setParams] = useSearchParams()
  // Sin ?tab=, el defecto depende de si el canal está conectado: mientras eso
  // carga no se elige ninguna, para no mostrar Agente y saltar luego a Bandeja.
  const channelLoading = cfgQ.isLoading || integrationsQ.isLoading || readinessQ.isLoading
  const tab = !params.get('tab') && channelLoading ? '' : resolveTab(params.get('tab'), { showQueue, inboxReady })
  const goTab = (next) => setParams((prev) => {
    const p = new URLSearchParams(prev)
    p.set('tab', next)
    return p
  }, { replace: true })

  // Scroll a un ancla (#wa-ficha, #wa-atencion…) cuando por fin se ve: con
  // pestañas el elemento existe oculto hasta que su pestaña se activa. Llega por
  // la URL (enlaces desde otras páginas y avisos) o por un chip de preparación.
  const location = useLocation()
  const [pendingAnchor, setPendingAnchor] = useState(null)
  const goAnchor = (id) => {
    if (ADVANCED_ANCHORS.has(id)) setAdvancedOpen(true)
    setPendingAnchor(id)
  }
  useEffect(() => {
    if (location.hash) goAnchor(decodeURIComponent(location.hash.slice(1)))
  }, [location.key]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!pendingAnchor || channelLoading) return // con la página aún cargando, el alto cambia y el scroll queda corto
    const el = document.getElementById(pendingAnchor)
    if (el && el.getClientRects().length) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' })
      setPendingAnchor(null)
      return
    }
    // Si el ancla no aparece (p. ej. la bandeja sin canal), se olvida: no debe
    // saltar la página minutos después.
    const t = setTimeout(() => setPendingAnchor(null), 3000)
    return () => clearTimeout(t)
  })

  // Acción de un chip de preparación: abre la pestaña Agente (y avanzadas si hace
  // falta) y lleva a la tarjeta que resuelve lo pendiente.
  const resolveReadiness = (key) => {
    goTab('agente')
    goAnchor(TAB_ANCHOR[key])
  }

  // Toda la página depende de un cliente elegido; sin uno no hay a quién
  // configurarle el agente, y consultar con cliente vacío pegaría contra la API mal.
  if (!client) {
    return (
      <Card className="wa-empty-client p-8 text-center">
        <MessageCircle size={28} className="mx-auto mb-3 text-gold-deep" />
        <h2 className="font-display text-lg font-bold text-brand">Elige una empresa</h2>
        <p className="mt-1 text-sm text-zinc-500">Selecciona un cliente en el encabezado para ver su agente y sus conversaciones.</p>
      </Card>
    )
  }

  return (
    <motion.div className="wa-page space-y-6" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={fade}>
        <Card className="wa-hero">
          <div className="wa-hero-main">
            <div className="wa-eyebrow"><MessageCircle size={14} /> Centro de atención</div>
            <h1>WhatsApp <span>de {clientLabel(client)}</span></h1>
            <p>Conversaciones, agente y pruebas en un solo lugar.</p>
            <div className="wa-hero-meta">
              <span className="wa-meta-pill"><span className={'wa-status-dot ' + (connected ? 'is-ready' : '')} />{connected ? 'Canal configurado' : 'Conexión pendiente'}</span>
              <span className="wa-meta-pill"><SlidersHorizontal size={13} /> {!readinessQ.data ? (readinessQ.isError ? 'Modo sin comprobar' : 'Consultando modo…') : readinessQ.data.response_mode === 'manual' ? 'Atención manual' : 'Respuesta automática'}</span>
              {engine?.model && <span className="wa-meta-pill"><Cpu size={13} /> {engine.model}</span>}
            </div>
          </div>
          <div className="wa-hero-side">
          <MasterSwitch client={client} mode={readinessQ.data?.response_mode} loading={readinessQ.isLoading} />
          {client === 'losetaschile' && (!role || role === 'admin') && <ClaudeCredit />}
          <div className="wa-hero-progress">
            <span>Preparación del negocio</span>
            <strong>{readyItems == null ? '…' : `${readyItems}/4`}</strong>
            <Progress value={(readyItems || 0) * 25} aria-label="Preparación del negocio"
              className="wa-progress-slot h-2 [&>[data-slot=progress-indicator]]:bg-[#e99a87]" />
            <small>Ficha, reglas, número y precios</small>
          </div>
          </div>
        </Card>
      </motion.div>

      <motion.div variants={surface}>
        <ReadinessStrip readinessQ={readinessQ} onAction={resolveReadiness} />
      </motion.div>

      {!cfgQ.isLoading && !connected && (
        <motion.div variants={fade}>
          <ConnectMetaBanner />
        </motion.div>
      )}

      <motion.div variants={surface}>
        <Tabs value={tab} onValueChange={goTab} className="wa-tabs">
          <TabsList aria-label="Secciones de WhatsApp" className="wa-tabs-list">
            <TabsTrigger value="bandeja"><Inbox size={14} /> Bandeja</TabsTrigger>
            {showQueue && (
              <TabsTrigger value="atencion">
                <LifeBuoy size={14} /> Atención
                {attentionOpen > 0 && <span className="wa-tab-count">{attentionOpen}<span className="sr-only"> pendientes</span></span>}
              </TabsTrigger>
            )}
            <TabsTrigger value="agente"><Bot size={14} /> Agente</TabsTrigger>
            <TabsTrigger value="probar"><FlaskConical size={14} /> Probar</TabsTrigger>
          </TabsList>

          <TabsContent value="bandeja" forceMount className="wa-tab-panel mt-6">
            <section id="wa-bandeja" className="wa-section">
              <TabHeading title="Bandeja de entrada" sub="Lee los mensajes y toma los chats que necesitan a una persona." />
              {inboxReady ? (
                <WhatsAppInbox client={client} expectedNumber={readinessQ.data?.number}
                  responseMode={readinessQ.data?.response_mode} leads={leadsQ.data?.leads} />
              ) : (
                <Card className="wa-tab-empty">
                  {connected
                    ? 'La bandeja funciona con el puente web. Con Meta, la actividad del canal está en «Probar».'
                    : 'Conecta el canal de WhatsApp para ver aquí las conversaciones.'}
                </Card>
              )}
            </section>
          </TabsContent>

          {showQueue && (
            <TabsContent value="atencion" forceMount className="wa-tab-panel mt-6">
              <section id="wa-atencion" className="wa-section">
                <TabHeading title="Lo que el agente no pudo resolver" sub="Casos y mensajes que necesitan al equipo." />
                <AttentionCard client={client} />
              </section>
            </TabsContent>
          )}

          <TabsContent value="agente" forceMount className="wa-tab-panel mt-6">
            <section id="wa-configuracion" className="wa-section">
              <TabHeading title="Configuración del agente" sub="Qué sabe, cómo responde y quién atiende a esta empresa." />
              <AgentTab
                client={client} cfg={cfg} knowledgeQ={knowledgeQ} profileQ={profileQ} vendorsQ={vendorsQ}
                assignedId={assignedId} currentId={currentId} currentVendor={currentVendor} onPickVendor={setSelected}
                deploy={deploy} knowledgeSaved={knowledgeSaved} connected={connected} provider={provider}
                integrationsQ={integrationsQ} advancedOpen={advancedOpen} onToggleAdvanced={() => setAdvancedOpen((v) => !v)}
                onOpenAdvanced={() => goAnchor('wa-advanced-body')}
              />
            </section>
          </TabsContent>

          <TabsContent value="probar" forceMount className="wa-tab-panel mt-6">
            <section id="wa-pruebas" className="wa-section">
              <TabHeading title="Pruebas y actividad" sub="Ensaya y compara respuestas antes de usarlas con clientes reales." />
              <ProbarTab client={client} currentId={currentId} currentVendor={currentVendor}
                connected={connected} leadsQ={leadsQ} />
            </section>
          </TabsContent>
        </Tabs>
      </motion.div>
    </motion.div>
  )
}

function TabHeading({ title, sub }) {
  return <div className="wa-section-heading"><div><h2>{title}</h2><p>{sub}</p></div></div>
}

/* Banner informativo cuando Meta todavía no está conectado — a diferencia de
   antes, YA NO bloquea el resto de la página: ficha/precios/vendedor/chat de
   prueba funcionan igual sin Meta conectado (solo el envío real por WhatsApp
   queda pendiente de esa conexión). */
function ConnectMetaBanner() {
  return (
    <Card className="wa-alert p-4 sm:p-5 flex items-start gap-3">
      <div className="w-10 h-10 rounded-xl bg-amber-100 text-amber-700 grid place-items-center shrink-0">
        <MessageCircle size={17} />
      </div>
      <div className="text-sm text-amber-900">
        <b>Conexión de WhatsApp pendiente.</b> Puedes preparar y probar al agente; para mensajes reales, conéctalo en{' '}
        <a href="/config" className="underline font-semibold underline-offset-2">Configuración <ArrowUpRight size={13} className="inline" /></a>.
      </div>
    </Card>
  )
}

/* Interruptor maestro: apagar es inmediato (freno de emergencia, no depende del
   puente). Encender pide confirmación, porque pausa los chats atendidos a mano. */
function MasterSwitch({ client, mode, loading }) {
  const qc = useQueryClient()
  const on = mode === 'automatic'
  const flip = useMutation({
    mutationFn: (next) => api.setResponseMode(client, next),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: ['whatsapp-readiness', client] })
      qc.invalidateQueries({ queryKey: ['agent-profile', client] })
      if (d.response_mode === 'manual') toast.success('Agente apagado. Ahora respondes tú desde la bandeja.')
      else toast.success(`Agente encendido. ${d.paused_chats} chat${d.paused_chats === 1 ? '' : 's'} quedaron pausados para revisarlos en Atención.`)
    },
    onError: (e) => toast.error('No se pudo cambiar: ' + e.message),
  })
  const toggle = () => {
    if (on) return flip.mutate('manual')
    if (window.confirm('¿Encender el agente? Los chats con actividad durante el modo manual quedan pausados hasta que los liberes en Atención.')) flip.mutate('automatic')
  }
  const busy = loading || flip.isPending
  return (
    <button type="button" role="switch" aria-checked={on} disabled={busy || !mode} onClick={toggle}
      className={'wa-master neu neu-tile neu-active-sink ' + (on ? 'is-on' : 'is-off')}
      title={on ? 'Apagar el agente (respondes tú)' : 'Encender el agente'}>
      <Power size={18} />
      <span className="wa-master-text">
        <small>Agente de WhatsApp</small>
        <strong>{busy ? 'Cambiando…' : !mode ? 'Sin comprobar' : on ? 'Encendido' : 'Apagado'}</strong>
      </span>
      <span className="wa-master-track neu-groove"><span className="wa-master-thumb neu-cap-lift-sm" /></span>
    </button>
  )
}
