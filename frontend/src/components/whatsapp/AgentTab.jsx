import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { MessageCircle, CheckCircle2, Check, Building2, Rocket, ChevronDown, SlidersHorizontal } from 'lucide-react'
import { api, BASE } from '../../lib/api'
import { Card, Button, Skeleton, Input } from '../ui'
import { useClientLabel } from '../../lib/clientLabels'
import KnowledgeHistory from '../KnowledgeHistory'
import PricingCard from '../PricingCard'
import { WebStatusCard, StatusCard } from './ConnectionCards'
import { effectiveResponseMode } from './tabs'

/* Pestaña «Agente». A la vista queda lo esencial —quién responde, cómo se cotiza
   y la ficha—; el resto (reglas, número, precios, personalidad y asignación) va
   bajo «Opciones avanzadas», montado aunque esté plegado para no perder lo que
   se esté editando. */
export default function AgentTab({
  client, cfg, knowledgeQ, profileQ, vendorsQ, assignedId, currentId, currentVendor, onPickVendor,
  deploy, knowledgeSaved, connected, provider, integrationsQ, advancedOpen, onToggleAdvanced, onOpenAdvanced,
}) {
  const form = useAgentProfileForm(client, profileQ)
  return (
    <div className="wa-tab-body">
      <div className="wa-config-grid grid grid-cols-1 xl:grid-cols-[minmax(0,1.15fr)_minmax(340px,.85fr)] gap-5 items-start">
        <div className="space-y-4">
          <ResponseModesCard form={form} profileQ={profileQ} />
          <div id="wa-ficha"><KnowledgeCard client={client} knowledgeQ={knowledgeQ} /></div>
        </div>
        <div className="xl:sticky xl:top-24 space-y-4">
          {connected && provider === 'web' && (
            <WebStatusCard key={client} cfg={cfg} client={client} profile={profileQ.data?.profile} />
          )}
          {connected && provider === 'meta' && (
            <StatusCard
              key={client}
              cfg={cfg}
              client={client}
              webhookReady={integrationsQ.data?.whatsapp_webhook_ready}
              webhookUrl={`${BASE || window.location.origin}/api/webhooks/whatsapp`}
            />
          )}
          <AdvancedSummary vendor={currentVendor} onOpen={onOpenAdvanced} />
        </div>
      </div>

      <section className="wa-advanced" aria-label="Opciones avanzadas del agente">
        <button type="button" className="wa-advanced-toggle" aria-expanded={advancedOpen}
          aria-controls="wa-advanced-body" onClick={onToggleAdvanced}>
          <SlidersHorizontal size={15} />
          <span><strong>Opciones avanzadas</strong><small>Reglas, número, precios, personalidad y asignación</small></span>
          <ChevronDown size={16} className={'wa-advanced-chevron' + (advancedOpen ? ' is-open' : '')} />
        </button>
        <div id="wa-advanced-body" hidden={!advancedOpen}
          className="wa-advanced-body grid grid-cols-1 xl:grid-cols-2 gap-5 items-start">
          <div className="space-y-4">
            <div id="wa-reglas"><RulesCard client={client} form={form} profileQ={profileQ} vendor={currentVendor} /></div>
            <div id="wa-precios" className="wa-card-shell"><PricingCard client={client} /></div>
          </div>
          <div className="space-y-4">
            <VendorPicker vendorsQ={vendorsQ} assignedId={assignedId} currentId={currentId} onPick={onPickVendor} />
            <DeployCard client={client} vendor={currentVendor} assignedId={assignedId}
              knowledgeSaved={knowledgeSaved} deploy={deploy} cfg={cfg} />
          </div>
        </div>
      </section>
    </div>
  )
}

/* Un solo formulario de perfil, repartido en dos tarjetas: los modos a la vista y
   las reglas en avanzadas. Ambas guardan el perfil completo con la misma llamada
   de siempre (setAgentProfile), así que nada se pisa entre ellas. */
function useAgentProfileForm(client, profileQ) {
  const qc = useQueryClient()
  const [profile, setProfile] = useState({ tone: '', instructions: '', whatsapp_number: '',
    quote_mode: 'precios', response_mode: 'automatic' })
  useEffect(() => {
    setProfile({ tone: profileQ.data?.profile?.tone || '', instructions: profileQ.data?.profile?.instructions || '',
      whatsapp_number: profileQ.data?.profile?.whatsapp_number || '',
      quote_mode: profileQ.data?.profile?.quote_mode || profileQ.data?.quote_mode_efectivo || 'precios',
      response_mode: effectiveResponseMode(profileQ.data?.profile) })
  }, [client, profileQ.data])

  const saved = profileQ.data?.profile || {}
  const dirtyMode = profile.response_mode !== effectiveResponseMode(saved)
  // Mismo criterio que antes, separado por tarjeta para avisar de lo que no se ve.
  const dirtyModes = profile.quote_mode !== (saved.quote_mode || profileQ.data?.quote_mode_efectivo || 'precios') ||
    dirtyMode
  const dirtyRules = profile.tone !== (saved.tone || '') || profile.instructions !== (saved.instructions || '') ||
    profile.whatsapp_number !== (saved.whatsapp_number || '')
  const dirty = dirtyModes || dirtyRules
  const save = useMutation({
    // Si aquí no se tocó el modo, se envía el que está guardado ahora: pudo cambiar con el
    // interruptor o en otra ventana, y guardar una regla no debe encender ni apagar al agente.
    mutationFn: async () => api.setAgentProfile(client, dirtyMode ? profile
      : { ...profile, response_mode: effectiveResponseMode((await api.agentProfile(client)).profile) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['agent-profile', client] })
      qc.invalidateQueries({ queryKey: ['whatsapp-readiness', client] })
      toast.success('Forma de atención guardada para ' + client)
    },
    onError: (e) => toast.error('No se pudo guardar: ' + e.message),
  })
  const set = (key) => (e) => setProfile((p) => ({ ...p, [key]: e.target.value }))
  return { profile, setProfile, set, save, dirty, dirtyModes, dirtyRules }
}

function SaveProfileButton({ form, profileQ }) {
  const { save, dirty } = form
  return (
    <Button variant={dirty ? 'accent' : 'soft'} onClick={() => save.mutate()} disabled={profileQ.isError || profileQ.isLoading || save.isPending || !dirty} className="shrink-0">
      {save.isPending ? 'Guardando…' : dirty ? 'Guardar cambios' : <><Check size={14} /> Guardado</>}
    </Button>
  )
}

const selectClass = 'w-full border border-zinc-200 rounded-xl px-3 py-2.5 text-sm bg-white dark:bg-zinc-100 text-zinc-900'
const areaClass = 'w-full border border-zinc-200 rounded-xl px-3 py-2 text-sm outline-none transition focus:ring-4 focus:ring-champagne/40 focus:border-gold/60 placeholder:text-zinc-400 resize-y'

function ResponseModesCard({ form, profileQ }) {
  const { profile, set } = form
  return (
    <Card className="wa-panel p-5 sm:p-6">
      <StepHeader icon={MessageCircle} title="Cómo responde" sub="Quién contesta los mensajes y cómo se cotiza." />
      {profileQ.isError && <p className="text-xs text-rose-600 mb-2">No se pudo cargar. <button className="underline" onClick={() => profileQ.refetch()}>Reintentar</button></p>}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div>
          <label className="block text-xs font-medium text-zinc-600 mb-1">Modo de respuesta</label>
          <select value={profileQ.data ? profile.response_mode : ''} disabled={!profileQ.data} onChange={set('response_mode')} className={selectClass}>
            {!profileQ.data && <option value="">{profileQ.isError ? 'Sin dato' : 'Cargando…'}</option>}
            <option value="manual">Yo respondo desde la bandeja de WhatsApp</option>
            <option value="automatic">El agente responde automáticamente</option>
          </select>
          <p className="text-[11px] text-zinc-500 mt-1">Usa revisión manual hasta probar la ficha.</p>
        </div>
        <div>
          <label className="block text-xs font-medium text-zinc-600 mb-1">Modo de cotización</label>
          <select value={profile.quote_mode} onChange={set('quote_mode')} className={selectClass}>
            <option value="precios">Dice precios del catálogo; los presupuestos los revisa una persona</option>
            <option value="manual">Revisión humana: el agente pide los datos y no envía montos</option>
            <option value="automatic">Automático: cantidad × precio unitario + impuesto</option>
          </select>
          <p className="text-[11px] text-zinc-500 mt-1">Automático solo si esa fórmula es como vende la empresa.</p>
        </div>
      </div>
      <div className="flex items-center justify-between mt-4 gap-3">
        <span className="text-[11px] text-zinc-400">
          {form.dirtyRules ? 'Al guardar también se guardan los cambios pendientes de «Opciones avanzadas».' : 'Prueba en «Probar» antes de atender mensajes reales.'}
        </span>
        <SaveProfileButton form={form} profileQ={profileQ} />
      </div>
    </Card>
  )
}

/* Las instrucciones viven en la empresa; editar una personalidad del catálogo
   cambiaría el tono de todas las empresas que la comparten. */
function RulesCard({ client, form, profileQ, vendor }) {
  const clientLabel = useClientLabel()
  const { profile, setProfile, set } = form
  return (
    <Card className="wa-panel p-5 sm:p-6">
      <div className="wa-profile-heading"><div><div className="wa-field-kicker">Reglas del negocio</div><div className="font-display font-bold text-brand">Forma de atender</div></div><span>{vendor?.name || 'Sin agente'}</span></div>
      <p className="text-xs text-zinc-500 mt-1 mb-4">Solo se aplican a {clientLabel(client)}.</p>
      {profileQ.isError && <p className="text-xs text-rose-600 mb-2">No se pudo cargar. <button className="underline" onClick={() => profileQ.refetch()}>Reintentar</button></p>}
      <label className="block text-xs font-medium text-zinc-600 mb-1">Tono de respuesta</label>
      <textarea
        value={profile.tone} onChange={set('tone')} rows={2} maxLength={300}
        placeholder="Ej: cercana y cálida, chilena — usa 'ya', 'bacán' con moderación; tutea, sin muletillas ni sonar como robot"
        className={areaClass}
      />
      <label className="block text-xs font-medium text-zinc-600 mt-3 mb-1">Reglas de atención del negocio</label>
      <textarea
        value={profile.instructions} onChange={set('instructions')} rows={4} maxLength={1200}
        placeholder="Ej: pide comuna y medidas antes de cotizar; informa el plazo solo si figura en la ficha; deriva reclamos a una persona."
        className={areaClass}
      />
      <label className="block text-xs font-medium text-zinc-600 mt-3 mb-1">Número receptor de esta empresa</label>
      <Input value={profile.whatsapp_number} onChange={(e) => setProfile((p) => ({ ...p, whatsapp_number: e.target.value.replace(/[^\d]/g, '').slice(0, 15) }))}
        inputMode="tel" placeholder="56912345678" />
      <p className="text-[11px] text-zinc-500 mt-1">Debe coincidir con un número vinculado; los contactos nuevos se asocian por él.</p>
      <div className="flex items-center justify-between gap-3 mt-3">
        <span className="text-[11px] text-zinc-400">{form.dirtyModes ? 'También guarda el modo de respuesta y de cotización.' : ''}</span>
        <SaveProfileButton form={form} profileQ={profileQ} />
      </div>
    </Card>
  )
}

/* La ficha de la empresa: texto libre que el agente usa como conocimiento. */
function KnowledgeCard({ client, knowledgeQ }) {
  const [text, setText] = useState('')
  const [loadedFor, setLoadedFor] = useState(null)
  useEffect(() => {
    if (knowledgeQ.data && knowledgeQ.data.client !== loadedFor) {
      setText(knowledgeQ.data.knowledge || '')
      setLoadedFor(knowledgeQ.data.client)
    }
  }, [knowledgeQ.data, loadedFor])

  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: () => api.setKnowledge(client, text),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['knowledge', client] })
      qc.invalidateQueries({ queryKey: ['whatsapp-readiness', client] })
      toast.success('Ficha guardada — el agente ya la conoce')
    },
    onError: (e) => toast.error('No se pudo guardar: ' + e.message),
  })
  const dirty = text !== (knowledgeQ.data?.knowledge || '')

  return (
    <Card className="wa-panel p-5 sm:p-6">
      <StepHeader icon={Building2} title="La ficha de la empresa"
        sub="Todo lo que el agente debe saber: qué vende, precios, horarios y políticas." />
      {knowledgeQ.isLoading ? (
        <Skeleton className="h-36 w-full" />
      ) : knowledgeQ.isError ? (
        <div className="text-sm text-rose-600">
          No se pudo cargar la ficha. <button className="underline" onClick={() => knowledgeQ.refetch()}>Reintentar</button>
        </div>
      ) : (
        <textarea
          value={text} onChange={(e) => setText(e.target.value)} rows={7}
          placeholder={'Ej: Vendemos pallets de madera certificados para exportación.\nPrecios desde $8.900 + IVA por unidad, descuento sobre 500 unidades.\nDespacho en RM en 48h. Horario: lunes a viernes 9 a 18h.\nNo vendemos a particulares, solo empresas.'}
          className="w-full border border-zinc-200 rounded-xl px-3 py-2.5 text-sm outline-none transition focus:ring-4 focus:ring-champagne/40 focus:border-gold/60 placeholder:text-zinc-400 resize-y"
        />
      )}
      {!knowledgeQ.isError && (
        <div className="flex items-center justify-between mt-2">
          <span className="text-[11px] text-zinc-400">
            {text.trim()
              ? `${text.length.toLocaleString('es-CL')} caracteres`
              : 'Sin ficha todavía — el agente responderá solo con lo básico.'}
          </span>
          <Button variant={dirty ? 'accent' : 'soft'} onClick={() => save.mutate()} disabled={save.isPending || !dirty}>
            {save.isPending ? 'Guardando…' : dirty ? 'Guardar ficha' : <><Check size={14} /> Guardada</>}
          </Button>
        </div>
      )}
      {!knowledgeQ.isError && <KnowledgeHistory client={client} />}
    </Card>
  )
}

/* Resumen lateral de quién atiende, con un atajo que abre avanzadas y lleva hasta ahí. */
function AdvancedSummary({ vendor, onOpen }) {
  return (
    <Card className="wa-panel p-5">
      <div className="wa-field-kicker">Quién atiende</div>
      <div className="flex items-center justify-between gap-3 mt-1">
        <div className="flex items-center gap-3 min-w-0">
          {vendor && <VendorAvatar vendor={vendor} />}
          <div className="min-w-0">
            <div className="font-display font-bold text-brand truncate">{vendor?.name || 'Sin personalidad elegida'}</div>
            <div className="text-xs text-zinc-500 truncate capitalize">{vendor?.tone || 'Se elige en opciones avanzadas'}</div>
          </div>
        </div>
        <Button variant="soft" onClick={onOpen} className="shrink-0">Cambiar quién atiende</Button>
      </div>
    </Card>
  )
}

/* El catálogo de personalidades. */
function VendorPicker({ vendorsQ, assignedId, currentId, onPick }) {
  return (
    <Card className="wa-panel p-5 sm:p-6">
      <StepHeader icon={MessageCircle} title="Elige quién atiende"
        sub="Cada personalidad tiene su tono; la elegida responde a esta empresa." />
      {vendorsQ.isLoading ? (
        <div className="grid grid-cols-2 gap-3"><Skeleton className="h-24" /><Skeleton className="h-24" /></div>
      ) : vendorsQ.isError ? (
        <div className="text-sm text-rose-600">No se pudo cargar el catálogo. <button className="underline" onClick={() => vendorsQ.refetch()}>Reintentar</button></div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {(vendorsQ.data?.vendors || []).map((v) => {
            const active = v.id === currentId
            return (
              <button key={v.id} onClick={() => onPick(v.id)} type="button" aria-pressed={active}
                className={'wa-vendor text-left rounded-xl border p-3.5 transition-all duration-150 ' +
                  (active
                    ? 'border-gold/60 ring-2 ring-champagne/40 bg-champagne/10 dark:bg-zinc-100'
                    : 'border-zinc-200 hover:border-zinc-300 hover:bg-zinc-50 dark:hover:bg-zinc-100')}>
                <div className="flex items-center gap-3">
                  <VendorAvatar vendor={v} />
                  <div className="min-w-0">
                    <div className="font-semibold text-sm flex items-center gap-1.5">
                      {v.name}
                      {active && <CheckCircle2 size={14} className="text-gold-deep shrink-0" />}
                    </div>
                    <div className="text-xs text-zinc-500 truncate capitalize">{v.tone || 'tono estándar'}</div>
                  </div>
                </div>
                <div className="flex items-center justify-between mt-2.5">
                  <span className="text-[11px] text-zinc-400">{v.phone || ''}</span>
                  {v.id === assignedId && (
                    <span className="text-[10px] font-semibold text-gold-deep bg-champagne/40 px-1.5 py-0.5 rounded-full">
                      Atiende ahora
                    </span>
                  )}
                </div>
              </button>
            )
          })}
        </div>
      )}
    </Card>
  )
}

/* Asignar: la personalidad elegida queda atendiendo a esa empresa. */
function DeployCard({ client, vendor, assignedId, knowledgeSaved, deploy, cfg }) {
  const clientLabel = useClientLabel()
  const isDeployed = vendor && vendor.id === assignedId
  return (
    <Card className="wa-panel wa-deploy p-5 sm:p-6">
      <StepHeader icon={Rocket} title="Asignar agente a esta empresa"
        sub={vendor
          ? `${vendor.name} atenderá a ${clientLabel(client)} con la ficha guardada.`
          : 'Primero elige una personalidad.'} />
      {!knowledgeSaved && (
        <div className="text-xs text-amber-800 bg-amber-50 rounded-xl px-3 py-2 mb-3">
          Aún no guardas la ficha: puedes asignar igual, pero el agente sabrá muy poco.
        </div>
      )}
      <div className="flex items-center gap-3">
        <Button variant="accent" onClick={() => deploy.mutate()} disabled={!vendor || deploy.isPending}>
          <Rocket size={15} /> {deploy.isPending ? 'Guardando…' : isDeployed ? 'Guardar asignación' : 'Asignar agente'}
        </Button>
        {isDeployed && (
          <span className="text-xs text-gold-deep font-medium inline-flex items-center gap-1">
            <CheckCircle2 size={13} /> {vendor.name} está asignado a {clientLabel(client)}
          </span>
        )}
      </div>
      <div className="text-[11px] text-zinc-400 mt-3">
        Para contactos nuevos, la empresa necesita su propio número vinculado.
        {cfg?.whatsapp_provider === 'web' && ' El puente web actual conecta un solo número.'}
      </div>
    </Card>
  )
}

function StepHeader({ icon: Icon, title, sub }) {
  return (
    <div className="wa-step-header flex items-start gap-3 mb-5">
      <div className="w-10 h-10 rounded-xl bg-champagne/35 text-gold-deep grid place-items-center shrink-0">
        <Icon size={17} />
      </div>
      <div>
        <div className="font-display font-bold tracking-tight leading-tight text-brand">{title}</div>
        <div className="text-xs text-zinc-500 mt-1 leading-relaxed">{sub}</div>
      </div>
    </div>
  )
}

function VendorAvatar({ vendor }) {
  if (vendor.photo) {
    return <img src={vendor.photo} alt={vendor.name} className="w-10 h-10 rounded-full object-cover shrink-0" />
  }
  const initials = (vendor.name || '?').split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase()
  return (
    <div className="w-10 h-10 rounded-full bg-brand-grad text-white grid place-items-center text-sm font-bold shrink-0">
      {initials}
    </div>
  )
}
