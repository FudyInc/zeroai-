import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { motion } from 'framer-motion'
import { CheckCircle2, AlertCircle, WifiOff, Settings2, Lock, Plug, Megaphone, Server } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../lib/api'
import { Card, Button, Input, Select, Skeleton, Badge, SectionTitle } from '../components/ui'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '../components/ui/tabs'
import AgentTester from '../components/AgentTester'
import ConfirmDialog from '../components/ConfirmDialog'
import { useApp } from '../App'
import { rise, fade, surface } from '../lib/motion'
import { WorkspaceHero, WorkspaceSectionHeading } from '../components/WorkspaceHero'
import { useClientLabel } from '../lib/clientLabels'
import { SECCIONES, pendientes, seccionInicial, palabraEstado, whatsappConectado, conteoLlaves } from '../lib/config-secciones'

const ICONO_SECCION = { conexiones: Plug, anuncios: Megaphone, sistema: Server }
const COLOR_TONO = { listo: '#16a34a', falta: '#d97706', desconocido: '#8C929B', error: '#e11d48' }

export default function Config() {
  const { client } = useApp()
  const qc = useQueryClient()
  const { data: cfg, isLoading, error, refetch } = useQuery({ queryKey: ['config'], queryFn: api.config })
  // Mismas claves que las tarjetas: react-query comparte la respuesta, no se pide dos veces.
  const integracionesQ = useQuery({ queryKey: ['integrations', client], queryFn: () => api.clientIntegrations(client), enabled: !!client })
  const marketingQ = useQuery({ queryKey: ['marketing', client], queryFn: () => api.marketing(client), enabled: !!client })
  const [vals, setVals] = useState({})
  const set = (k, v) => setVals((s) => ({ ...s, [k]: v }))

  const save = async (payload, clearKeys) => {
    try {
      const res = await api.setConfig(payload)
      setVals((s) => { const n = { ...s }; clearKeys.forEach((k) => delete n[k]); return n })
      qc.invalidateQueries({ queryKey: ['config'] })
      if (res?.backed_up) toast.success('Guardado y respaldado en la nube ✓ — sobrevive redeploys')
      else toast.warning('Guardado, pero SIN respaldo en la nube — conecta Supabase para que no se borre')
    } catch (e) { toast.error('No se pudo guardar: ' + e.message) }
  }

  // Pestaña en ?tab=; sin ella, la primera con algo pendiente. Mientras carga lo que
  // decide eso, no se abre ninguna (no mostrar Conexiones y saltar a Sistema).
  const [params, setParams] = useSearchParams()
  const pend = pendientes({ client, integraciones: integracionesQ.data, marketing: marketingQ.data, cfg })
  // Una query que falló no se espera: sin su dato, `pendientes` la trata como «sin datos».
  const esperando = (q) => q.isPending && q.fetchStatus === 'fetching' && q.failureCount === 0
  // Al entrar, App elige el negocio después de leer la lista: hasta que la lista llegue
  // (y, si trae negocios, App elija uno) no hay con qué juzgar lo del negocio. Se lee la
  // caché y no `clients` del contexto: la caché se llena un render antes que el contexto.
  const negocios = qc.getQueryState(['clients'])
  const eligiendoNegocio = !client && negocios?.status !== 'error' && (negocios?.status !== 'success' || (negocios.data || []).length > 0)
  const cargando = isLoading || eligiendoNegocio || (!!client && (esperando(integracionesQ) || esperando(marketingQ)))
  const tab = seccionInicial(params.get('tab'), pend, cargando)
  const irA = (next) => setParams((prev) => {
    const p = new URLSearchParams(prev)
    p.set('tab', next)
    return p
  }, { replace: true })
  // La pendiente solo decide la apertura: al resolverla se fija en la URL, así guardar
  // una credencial (que apaga lo pendiente) no cambia la pestaña bajo los pies.
  useEffect(() => { if (tab && !params.get('tab')) irA(tab) }, [tab]) // eslint-disable-line react-hooks/exhaustive-deps
  const [canalAbierto, setCanalAbierto] = useState(null)
  const [activando, setActivando] = useState(false)

  return (
    <motion.div className="workspace-page" initial="hidden" animate="show" variants={rise}>
      <motion.div variants={surface}>
        <WorkspaceHero eyebrow="Administración" title="Configuración"
          description="Conexiones del agente, anuncios y sistema. Se abre en lo que tenga algo pendiente."
          icon={Settings2} />
      </motion.div>
      <section className="workspace-section">
        <WorkspaceSectionHeading eyebrow="Ajustes" title="Qué falta y dónde"
          description="Cada tarjeta dice arriba si está lista y qué hacer en una frase." />
      {/* Carga y error dentro de la sección: el hero se ve siempre, así la página nunca
          queda sin título mientras la configuración llega o falla. */}
      {!tab ? <div className="max-w-xl space-y-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28 w-full" />)}</div>
      : (
        <Tabs value={tab} onValueChange={irA} className="w-full max-w-xl">
          <TabsList aria-label="Secciones de configuración">
            {SECCIONES.map(({ clave, titulo }) => {
              const Icono = ICONO_SECCION[clave]
              return (
                <TabsTrigger key={clave} value={clave}>
                  <Icono size={14} aria-hidden /> {titulo}
                  {pend[clave] === true && <><span className="ml-0.5 inline-block h-1.5 w-1.5 rounded-full bg-amber-500" aria-hidden /><span className="sr-only"> (pendiente)</span></>}
                </TabsTrigger>
              )
            })}
          </TabsList>

          <TabsContent value="conexiones" forceMount className="mt-6 space-y-4 data-[state=inactive]:hidden">
            <motion.div variants={surface}><ClientChannelsCard key={client || 'sin-cliente'} client={client} canalAbierto={canalAbierto} /></motion.div>
            <motion.div variants={surface}><LlavesConfigurables /></motion.div>
          </TabsContent>

          <TabsContent value="anuncios" forceMount className="mt-6 space-y-4 data-[state=inactive]:hidden">
            <motion.div variants={surface}><MetaAdsCard key={client || 'sin-cliente'} client={client} /></motion.div>
          </TabsContent>

          <TabsContent value="sistema" forceMount className="mt-6 space-y-4 data-[state=inactive]:hidden">
            {error && (
              <Card role="alert" className="p-6">
                <p className="text-rose-600 font-medium">No se pudo cargar la configuración del sistema.</p>
                <p className="text-xs text-zinc-500 mt-1">{error.message}</p>
                <Button variant="soft" className="mt-3" onClick={() => refetch()}>Reintentar</Button>
              </Card>
            )}
            {!error && <>
            <motion.div variants={surface}>
              <IntegrationCard title="Respaldo en la nube" ok={!!cfg?.supabase}
                accion={cfg?.supabase ? 'Las llaves se respaldan en Supabase y sobreviven a los redeploys.' : 'Conecta Supabase para que las llaves no se borren en cada redeploy.'}
                detalles={<CloudBackupDetail backedUp={cfg?.backed_up || []} supabase={cfg?.supabase} />}>
                <div className="space-y-2">
                  <Input placeholder="Project URL (https://xxxx.supabase.co)" value={vals.su || ''} onChange={(e) => set('su', e.target.value)} />
                  <Input type="password" autoComplete="off" aria-label="Llave de servicio de Supabase" placeholder="service_role key" value={vals.sk || ''} onChange={(e) => set('sk', e.target.value)} />
                  <Button onClick={() => save({
                    ...(vals.su && { supabase_url: vals.su }),
                    ...(vals.sk && { supabase_key: vals.sk }),
                  }, ['su', 'sk'])}>Conectar Supabase</Button>
                </div>
              </IntegrationCard>
            </motion.div>

            <motion.div variants={surface}>
              <TestEmailCard client={client} integraciones={integracionesQ.data} onIr={() => { setCanalAbierto('email'); irA('conexiones') }} />
            </motion.div>

            <motion.div variants={surface}>
              <Card className="p-6">
                <CabeceraTarjeta titulo="Envío real"
                  estado={cfg?.outbox_live ? { palabra: 'Activo', tono: 'listo' } : { palabra: 'Pausado', tono: 'desconocido' }}
                  accion={cfg?.outbox_live
                    ? 'Los mensajes se ENVÍAN de verdad por los canales conectados.'
                    : 'Los mensajes se registran pero no llegan a los leads. Actívalo solo para enviar de verdad.'} />
                <Button className="mt-4" variant={cfg?.outbox_live ? 'soft' : 'accent'}
                  onClick={() => (cfg?.outbox_live ? save({ outbox_live: false }, []) : setActivando(true))}>
                  {cfg?.outbox_live ? 'Pausar envío' : 'Activar envío real'}
                </Button>
              </Card>
            </motion.div>
            </>}

            <motion.div variants={fade}>
              <AgentTester />
            </motion.div>
          </TabsContent>
        </Tabs>
      )}
      </section>
      {activando && (
        <ConfirmDialog title="¿Activar el envío real?" confirmLabel="Activar envío real"
          onConfirm={() => save({ outbox_live: true }, [])} onClose={() => setActivando(false)}>
          <p>Afecta a <b>todos los negocios</b>, no solo al que tienes elegido.</p>
          <p>Desde ese momento, lo que se apruebe y lo que responda el agente podrá llegarles a personas reales
            por los canales conectados. Un mensaje enviado no se puede deshacer.</p>
        </ConfirmDialog>
      )}
    </motion.div>
  )
}

/* Cabecera común: título, estado en una palabra y la acción en una frase. */
function CabeceraTarjeta({ titulo, estado, accion }) {
  return (
    <div>
      <div className="flex items-center justify-between gap-3">
        <SectionTitle>{titulo}</SectionTitle>
        {estado && <Badge color={COLOR_TONO[estado.tono]} className="shrink-0">{estado.palabra}</Badge>}
      </div>
      {accion && <p className="text-sm text-zinc-600 mt-1">{accion}</p>}
    </div>
  )
}

/* Texto de ayuda largo, plegado. */
function MasDetalles({ children, className = '' }) {
  return (
    <details className={'group text-xs text-zinc-500 ' + className}>
      <summary className="cursor-pointer select-none font-medium text-zinc-500 hover:text-gold-deep focus-ring rounded w-fit">Más detalles</summary>
      <div className="mt-2 space-y-1.5">{children}</div>
    </details>
  )
}

function LlavesConfigurables() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['config', 'llaves'], queryFn: api.configLlaves,
  })
  const n = conteoLlaves(data)
  const estado = error ? palabraEstado(null) : n ? palabraEstado(n.listas === n.total) : null
  return (
    <Card className="p-6 space-y-4">
      <CabeceraTarjeta titulo="Llaves y conexiones" estado={estado}
        accion={n ? (n.listas === n.total ? 'Todas las llaves de la agencia están cargadas.' : `${n.listas} de ${n.total} cargadas. Carga solo las de los servicios que uses.`) : null} />
      <MasDetalles>
        <p>Llaves globales de la agencia (motores, Linear, voz). Se guardan enmascaradas: aquí solo se ven los últimos cuatro caracteres.</p>
        <p>«Probar» verifica la llave guardada contra el servicio; para probar una nueva, guárdala primero.</p>
      </MasDetalles>
      {isLoading && <Skeleton className="h-20 w-full" />}
      {error && <div role="alert" className="space-y-2">
        <p className="text-sm text-rose-600">{error.message}</p>
        <Button variant="soft" onClick={() => refetch()}>Reintentar</Button>
      </div>}
      {data?.map((llave) => <FilaLlave key={llave.nombre} llave={llave} />)}
    </Card>
  )
}

function FilaLlave({ llave: { nombre, etiqueta, ayuda, configurada, final } }) {
  const qc = useQueryClient()
  const [valor, setValor] = useState('')
  const [accion, setAccion] = useState('')
  const guardar = async (evento) => {
    evento.preventDefault()
    if (accion || !valor.trim()) return
    setAccion('guardar')
    try {
      const res = await api.guardarLlave(nombre, valor)
      setValor('')
      qc.invalidateQueries({ queryKey: ['config'] })
      if (res.aviso) toast.warning(res.aviso)
      if (res.backed_up) toast.success(`${etiqueta} guardada y respaldada`)
      else toast.warning(`${etiqueta} guardada localmente. Falta el respaldo en la nube.`)
    } catch (error) { toast.error(error.message) }
    finally { setAccion('') }
  }
  const probar = async () => {
    setAccion('probar')
    try {
      const { ok, motivo } = await api.probarLlave(nombre)
      toast[ok ? 'success' : 'error'](motivo)
    } catch (error) { toast.error(error.message) }
    finally { setAccion('') }
  }
  return (
    <form onSubmit={guardar} className="space-y-2 border-t border-zinc-200 pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label htmlFor={nombre} className="text-sm font-semibold">{etiqueta}</label>
        <Badge>{configurada ? (final ? `✓ ···${final}` : '✓ Configurada') : 'Sin configurar'}</Badge>
      </div>
      <p id={`${nombre}-ayuda`} className="text-xs text-zinc-500">{ayuda}</p>
      <div className="flex flex-col gap-2 sm:flex-row">
        <Input id={nombre} aria-describedby={`${nombre}-ayuda`} type="password" autoComplete="off"
          value={valor} onChange={(e) => setValor(e.target.value)} disabled={!!accion} />
        <Button type="submit" disabled={!!accion || !valor.trim()}>{accion === 'guardar' ? 'Guardando…' : 'Guardar'}</Button>
        <Button type="button" variant="soft" onClick={probar} disabled={!!accion || !configurada || !!valor}>
          {accion === 'probar' ? 'Probando…' : 'Probar'}
        </Button>
      </div>
    </form>
  )
}

const CHANNEL_FIELDS = {
  email: [
    ['SMTP_HOST', 'Servidor SMTP'], ['SMTP_PORT', 'Puerto (587)'],
    ['SMTP_USER', 'Usuario'], ['SMTP_PASS', 'Contraseña', true], ['SMTP_FROM', 'Remitente (correo)'],
  ],
  vapi: [
    ['VAPI_API_KEY', 'API key de Vapi', true], ['VAPI_ASSISTANT_ID', 'Assistant ID (opcional)'],
    ['VAPI_PHONE_NUMBER_ID', 'Phone Number ID (opcional)'],
  ],
  whatsapp: [
    ['WHATSAPP_TOKEN', 'Token de WhatsApp Cloud', true], ['WHATSAPP_PHONE_ID', 'Phone Number ID'],
    ['WHATSAPP_VERIFY_TOKEN', 'Verify token del webhook', true],
    ['WHATSAPP_APP_SECRET', 'App Secret de Meta', true],
  ],
}

function ClientChannelsCard({ client, canalAbierto }) {
  const clientLabel = useClientLabel()
  const qc = useQueryClient()
  const { data: status } = useQuery({ queryKey: ['integrations', client], queryFn: () => api.clientIntegrations(client), enabled: !!client })
  const [values, setValues] = useState({})
  const [busy, setBusy] = useState('')
  const save = async (channel) => {
    const fields = [...CHANNEL_FIELDS[channel].map(([key]) => key), ...(channel === 'whatsapp' ? ['WHATSAPP_PROVIDER'] : [])]
    const payload = Object.fromEntries(fields.filter((key) => values[key]?.trim()).map((key) => [key, values[key].trim()]))
    if (!client || !Object.keys(payload).length) return
    setBusy(channel)
    try {
      const result = await api.setClientIntegration(client, channel, payload)
      setValues((old) => Object.fromEntries(Object.entries(old).filter(([key]) => !fields.includes(key))))
      qc.invalidateQueries({ queryKey: ['integrations', client] })
      toast[result.backed_up ? 'success' : 'warning'](result.backed_up ? `Conexión de ${clientLabel(client)} respaldada` : 'Guardado localmente; falta respaldo en la nube')
    } catch (error) { toast.error(error.message) }
    finally { setBusy('') }
  }
  const wa = client ? whatsappConectado(status) : null
  const canal = (channel) => <Canal key={channel} channel={channel} fields={CHANNEL_FIELDS[channel]} status={status}
    client={client} busy={busy} values={values} setValues={setValues} onSave={() => save(channel)} />
  return (
    <Card className="p-6 space-y-5">
      <div className="space-y-2">
        <CabeceraTarjeta titulo={`Integraciones de ${client ? clientLabel(client) : 'un negocio'}`}
          estado={client ? palabraEstado(wa) : null}
          accion={!client ? 'Elige un negocio en el encabezado para ver sus conexiones.'
            : wa ? 'WhatsApp está conectado. Correo y llamadas son opcionales.'
            : wa === false ? `Conecta el WhatsApp de ${clientLabel(client)} para que el agente responda.` : null} />
        <MasDetalles>
          <p>Estas credenciales solo se usan para el negocio seleccionado.</p>
          <p>WhatsApp Web se vincula por negocio desde la sección WhatsApp; con Meta Cloud API se cargan aquí el token, el Phone Number ID y los datos del webhook.</p>
        </MasDetalles>
      </div>
      {canal('whatsapp')}
      {['email', 'vapi'].map((channel) => (
        <details key={channel} open={canalAbierto === channel || undefined} className="group border-t border-zinc-200 pt-4">
          <summary className="cursor-pointer select-none list-none flex items-center justify-between gap-2 focus-ring rounded">
            <strong className="text-sm">{CHANNEL_NAMES[channel]} <span className="font-normal text-zinc-400">· opcional</span></strong>
            <EstadoCanal channel={channel} status={status} />
          </summary>
          <div className="mt-3">{canal(channel)}</div>
        </details>
      ))}
    </Card>
  )
}

const CHANNEL_NAMES = { email: 'Email SMTP', vapi: 'Llamadas Vapi', whatsapp: 'WhatsApp Cloud API' }

function canalConfigurado(channel, status) {
  return channel === 'whatsapp' ? whatsappConectado(status) : status?.[channel]
}

function EstadoCanal({ channel, status }) {
  const ok = canalConfigurado(channel, status)
  return <Badge color={ok ? '#16a34a' : '#8C929B'}>{ok ? 'Configurado' : 'Sin conectar'}</Badge>
}

function Canal({ channel, fields, status, client, busy, values, setValues, onSave }) {
  return (
    <div className={channel === 'whatsapp' ? 'border-t border-zinc-200 pt-4 space-y-2' : 'space-y-2'}>
      {channel === 'whatsapp' && <div className="flex justify-between items-center gap-2"><strong className="text-sm">WhatsApp</strong><EstadoCanal channel={channel} status={status} /></div>}
      {channel === 'whatsapp' && <Select aria-label="Proveedor de WhatsApp" value={values.WHATSAPP_PROVIDER || status?.whatsapp_provider || 'meta'} onChange={(event) => setValues((old) => ({ ...old, WHATSAPP_PROVIDER: event.target.value }))} disabled={!client || !!busy}>
        <option value="web">WhatsApp Web (sesión propia)</option><option value="meta">Meta Cloud API</option>
      </Select>}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {fields.map(([key, label, secret]) => <Input key={key} type={secret ? 'password' : 'text'} autoComplete="off" aria-label={label} placeholder={label} value={values[key] || ''} onChange={(event) => setValues((old) => ({ ...old, [key]: event.target.value }))} disabled={!client || !!busy} />)}
      </div>
      <Button variant="soft" onClick={onSave} disabled={!client || !!busy}>Guardar {channel}</Button>
    </div>
  )
}

/* El token pertenece al negocio seleccionado. La cuenta se asigna en Campañas. */
function MetaAdsCard({ client }) {
  const clientLabel = useClientLabel()
  const qc = useQueryClient()
  const { data: marketing, isError } = useQuery({
    queryKey: ['marketing', client], queryFn: () => api.marketing(client), enabled: !!client,
  })
  const [token, setToken] = useState('')
  const [probe, setProbe] = useState(null)
  const [busy, setBusy] = useState(false)
  const connected = !!marketing?.metaads_connected
  const status = probe?.ok === false
    ? { palabra: 'Falta', label: 'error de acceso', color: COLOR_TONO.error, icon: AlertCircle }
    : probe?.ok && probe.check && !probe.check.ready
      ? { palabra: 'Falta', label: 'la cuenta asignada está por revisar', color: COLOR_TONO.falta, icon: AlertCircle }
      : connected
      ? { palabra: 'Listo', label: 'configurado', color: COLOR_TONO.listo, icon: CheckCircle2 }
      : { palabra: 'Falta', label: 'sin conectar', color: COLOR_TONO.desconocido, icon: WifiOff }

  const testConnection = async () => {
    setBusy(true)
    try {
      const result = await api.metaadsAccounts(client)
      // Un backend sin diagnóstico (anterior a `check`) no es una cuenta con
      // problemas: se trata como la prueba simple de siempre.
      const check = result.check || null
      setProbe({ ok: true, accounts: result.accounts || [], check })
      if (!check) toast.success('Conexión con Meta OK')
      else if (check.ready) toast.success('Cuenta e Insights de Meta verificados')
      else toast.warning('El token responde, pero la cuenta asignada aún no está lista')
    } catch (e) {
      setProbe({ ok: false, error: e.message })
      toast.error('Conexión falló: ' + e.message)
    } finally { setBusy(false) }
  }

  const connect = async () => {
    if (!client || !token.trim()) return
    setBusy(true)
    try {
      const saved = await api.setMetaadsToken(client, token.trim())
      setToken('')
      setProbe(null)
      await qc.invalidateQueries({ queryKey: ['marketing', client] })
      if (saved.backed_up) toast.success(`Token de Meta Ads guardado para ${clientLabel(client)}`)
      else toast.warning('Token guardado localmente; no se pudo respaldar en la nube')
    } catch (e) { toast.error('No se pudo guardar: ' + e.message) }
    finally { setBusy(false) }
  }

  return (
    <Card className="p-6">
      <div className="flex items-center justify-between gap-3">
        <SectionTitle>Meta Ads · {client ? clientLabel(client) : 'elige un negocio'}</SectionTitle>
        <Badge color={status.color} className="inline-flex items-center gap-1 shrink-0">
          <status.icon size={12} /> {status.palabra}
        </Badge>
      </div>
      <p className="text-sm text-zinc-600 mt-1">{!client ? 'Elige un negocio en el encabezado.' : connected ? 'Token guardado. Prueba la conexión si cambiaste algo.' : 'Guarda el token de Meta Ads del negocio y prueba la conexión.'}</p>
      <MasDetalles className="mt-2 mb-3">
        <p>La credencial se guarda solo para este negocio. La cuenta publicitaria se asigna en <Link to="/campanas" className="text-gold-deep underline">Campañas</Link>.</p>
        <p>Estado del token: {status.label}.</p>
      </MasDetalles>
      {isError && <p className="text-xs text-rose-600 mb-2">No se pudo leer la configuración de este negocio.</p>}
      {marketing?.config?.ad_account && <p className="text-xs text-zinc-500 mb-3">Cuenta asignada: <code>{marketing.config.ad_account}</code></p>}

      {probe?.ok === false && probe.error && (
        <div className="text-xs text-rose-600 mb-2 break-words">{probe.error}</div>
      )}

      <div className="space-y-2">
        <Input type="password" autoComplete="off" aria-label="Token Meta Ads del negocio" placeholder="Access token para este negocio" value={token} onChange={(e) => setToken(e.target.value)} disabled={!client || busy} />
        <div className="flex flex-wrap gap-2">
          <Button onClick={connect} disabled={!client || !token.trim() || busy}>Guardar token</Button>
          <Button variant="soft" onClick={testConnection} disabled={!client || busy}>{busy ? 'Probando…' : 'Probar conexión'}</Button>
        </div>
      </div>

      {probe?.check && (
        <div className="mt-3 rounded-lg border border-zinc-200 bg-zinc-50 dark:bg-zinc-100 p-3 text-xs text-zinc-700 space-y-1">
          <div>Cuenta asignada: {probe.check.assigned_account || 'falta asignar en Campañas'}</div>
          {probe.check.assigned_account && <div>Acceso a la cuenta: {probe.check.account_found ? 'sí' : 'no — este token no la ve'}</div>}
          {probe.check.account_found && <div>Estado: {probe.check.account_active ? 'activa' : 'no activa'} · Moneda: {probe.check.currency || 'desconocida'}</div>}
          {probe.check.account_found && <div>Lectura de Insights: {probe.check.insights_readable ? 'correcta' : 'falló'}</div>}
          {probe.check.error && <div role="alert" className="text-rose-600 break-words">{probe.check.error}</div>}
        </div>
      )}
      {probe?.ok && (
        <div className="mt-3 space-y-1">
          {probe.accounts.length === 0 && <div className="text-xs text-zinc-400">El token no ve cuentas publicitarias.</div>}
          {probe.accounts.map((a) => (
            <div key={a.id} className="text-xs flex items-center gap-2 bg-zinc-50 dark:bg-zinc-100 rounded-lg px-2 py-1">
              <code className="text-gold-deep font-semibold">{a.id}</code>
              <span className="text-zinc-500">{a.name}</span>
            </div>
          ))}
          {probe.accounts.length > 0 && <div className="text-[11px] text-zinc-500 mt-1">Asigna el <code>act_…</code> correspondiente en Campañas → Config del cliente.</div>}
        </div>
      )}
    </Card>
  )
}

/* Correo de prueba (Sistema): solo tiene sentido con el SMTP del negocio cargado. */
function TestEmailCard({ client, integraciones, onIr }) {
  const clientLabel = useClientLabel()
  const ok = client && integraciones ? !!integraciones.email : null
  return (
    <Card className="p-6 space-y-4">
      <CabeceraTarjeta titulo="Correo de prueba" estado={client ? palabraEstado(ok) : null}
        accion={!client ? 'Elige un negocio en el encabezado.'
          : ok ? `Envía un correo de prueba con el SMTP de ${clientLabel(client)}.`
          : ok === false ? 'Falta configurar el correo SMTP del negocio.' : null} />
      {ok && <TestEmailRow client={client} />}
      {ok === false && <Button variant="soft" onClick={onIr}>Ir a Conexiones</Button>}
    </Card>
  )
}

/* Manda un correo de prueba a tu propia dirección para verificar que el SMTP envía. */
function TestEmailRow({ client }) {
  const [to, setTo] = useState('')
  const [busy, setBusy] = useState(false)
  const send = async () => {
    if (!to.trim()) return
    setBusy(true)
    try {
      await api.testEmail(client, to.trim())
      toast.success('Correo de prueba enviado — revisa tu inbox (y spam)')
    } catch (e) { toast.error('No se pudo enviar: ' + e.message) }
    finally { setBusy(false) }
  }
  return (
    <div>
      <div className="text-xs text-zinc-500 mb-2">Te llega un correo a esta dirección (revisa también spam).</div>
      <div className="flex flex-col sm:flex-row gap-2">
        <Input type="email" placeholder="tu-correo@gmail.com" value={to} onChange={(e) => setTo(e.target.value)} />
        <Button variant="soft" onClick={send} disabled={busy}>{busy ? 'Enviando…' : 'Probar envío'}</Button>
      </div>
    </div>
  )
}

/* Aviso de blindaje: muestra qué keys están respaldadas en la nube (sobreviven
   a redeploys) para que el usuario tenga certeza de que no se borrarán. */
const _NAMES = {
  VAPI: 'Vapi', SMTP: 'Email', ELEVENLABS: 'ElevenLabs', META: 'Meta Ads',
  WHATSAPP: 'WhatsApp', ANTHROPIC: 'Anthropic', AUTH: 'Login', OUTBOX: 'Envío real', SUPABASE: 'Supabase',
}
function CloudBackupDetail({ backedUp, supabase }) {
  const names = [...new Set(backedUp.map((k) => _NAMES[k.split('_')[0]] || k))]
  if (!supabase) return <p><AlertCircle className="inline w-3.5 h-3.5 mr-1 -mt-0.5" aria-hidden />Sin Supabase conectado, las llaves no se respaldan y se borran en cada redeploy. Al conectarlo, el CRM también pasa de archivos locales a Postgres compartido.</p>
  if (names.length === 0) return <p><Lock className="inline w-3.5 h-3.5 mr-1 -mt-0.5" aria-hidden />Las llaves que guardes quedan respaldadas en la nube. Aún no hay ninguna guardada.</p>
  return <p><Lock className="inline w-3.5 h-3.5 mr-1 -mt-0.5" aria-hidden />Protegido en la nube: {names.join(' · ')}.</p>
}

/* Si ya está conectado, se colapsa a "Conectado ✓" y oculta el input
   (con opción de reconfigurar). Si no, muestra los campos. */
function IntegrationCard({ title, ok, accion, detalles, children }) {
  const [editing, setEditing] = useState(false)
  return (
    <Card className="p-6 space-y-3">
      <CabeceraTarjeta titulo={title} estado={palabraEstado(ok)} accion={accion} />
      {detalles && <MasDetalles>{detalles}</MasDetalles>}
      {ok && !editing ? (
        <button onClick={() => setEditing(true)} className="text-xs text-gold-deep hover:underline">Reconfigurar</button>
      ) : children}
    </Card>
  )
}
