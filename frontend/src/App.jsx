import { createContext, useContext, useEffect, useRef, useState } from 'react'
import { Routes, Route, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion, AnimatePresence } from 'framer-motion'
import { Toaster, toast } from 'sonner'
import { Plus, Menu, ArrowLeft, Search, ChevronDown, Check } from 'lucide-react'
import { api, setToken } from './lib/api'
import { supabase } from './lib/supabase'
import { Button, Input, Select, Card } from './components/ui'
import { Button as RowButton } from './components/ui/button'
import { Switch } from './components/ui/neu/switch'
import { RadioGroup, RadioGroupItem } from './components/ui/neu/radio-group'
import { Glow } from './components/Glow'
import Sidebar from './components/Sidebar'
import Login from './components/Login'
import LeadModal from './components/LeadModal'
import CommandPalette from './components/CommandPalette'
import ThemeToggle from './components/ThemeToggle'
import WhatsAppAttentionWatcher from './components/WhatsAppAttentionWatcher'
import { canSeePage, canStartPipeline, isScoped, homePath } from './lib/roles'
import Dashboard from './pages/Dashboard'
import Vender from './pages/Vender'
import Campanas from './pages/Campanas'
import Leads from './pages/Leads'
import Pipeline from './pages/Pipeline'
import Forecast from './pages/Forecast'
import Clientes, { NewClientModal } from './pages/Clientes'
import Arquitectura from './pages/Arquitectura'
import Llamadas from './pages/Llamadas'
import Whatsapp from './pages/Whatsapp'
import Agentes from './pages/Agentes'
import Config from './pages/Config'
import Finanzas from './pages/Finanzas'
import Equipo from './pages/Equipo'
import Funciones from './pages/Funciones'
import Ciclo from './pages/Ciclo'
import Aprobar from './pages/Aprobar'
import Preferencias from './pages/Preferencias'
import Avances from './pages/Avances'
import Onboarding from './pages/Onboarding'
import Conectar from './pages/Conectar'
import Conversaciones from './pages/Conversaciones'
import { useClientLabel } from './lib/clientLabels'

const AppCtx = createContext(null)
export const useApp = () => useContext(AppCtx)

const TITLES = {
  '/': ['Inicio', 'Lo que necesita atención hoy'],
  '/vender': ['Vender', 'Escribe a un posible cliente por correo'],
  '/campanas': ['Campañas', 'Cuánto gastan tus anuncios y qué traen'],
  '/leads': ['Leads', 'Posibles clientes de este negocio'],
  '/pipeline': ['Pipeline', 'El tablero por etapas'],
  '/agentes': ['Agentes', 'Los canales por donde se atiende y se contacta'],
  '/llamadas': ['Llamadas', 'Llama a un prospecto con un agente de voz'],
  '/whatsapp': ['WhatsApp', 'Bandeja, atención, configuración del agente y pruebas, en pestañas'],
  '/forecast': ['Forecast', 'Ventas que se pueden esperar'],
  '/clientes': ['Clientes', 'Tus cuentas'],
  '/clientes/:id/onboarding': ['Onboarding', 'Deja listo el agente de WhatsApp de un negocio nuevo'],
  '/conectar': ['Conecta tu agente', 'Tus canales, tu información y el encendido'],
  '/conversaciones': ['Conversaciones', 'Los chats de tu WhatsApp'],
  '/finanzas': ['Finanzas', 'Entra, sale y margen de la agencia'],
  '/arquitectura': ['Arquitectura', 'Cómo está armado ASXUM por dentro'],
  '/config': ['Configuración', 'Ajustes y conexiones'],
  '/equipo': ['Equipo', 'Quién tiene cuenta, qué rol y quién está conectado'],
  '/funciones': ['Funciones', 'Código a medida corriendo aislado contra leads reales'],
  '/ciclo': ['Ciclo autónomo', 'Qué hizo ASXUM por su cuenta: cola, agentes y auditoría diaria'],
  '/aprobar': ['Por aprobar', 'Lo que los agentes redactaron y espera tu visto bueno'],
  '/preferencias': ['Preferencias', 'Cómo ves tu propio dashboard — por dispositivo'],
  '/avances': ['Avances', 'Decisiones, cambios y estado real de cada pedido'],
}

export default function App() {
  // La paleta puede seleccionar un negocio y abrir su lead en el mismo evento.
  const [{ client, leadKey }, setSelection] = useState({ client: null, leadKey: null })
  const setClient = (nextClient) => setSelection((current) =>
    current.client === nextClient ? current : { client: nextClient, leadKey: null })
  const setLeadKey = (key) => setSelection((current) => ({ ...current, leadKey: key }))
  const [runOpen, setRunOpen] = useState(false)
  /* La corrida recién disparada. Vive acá y no en Leads porque quien la dispara es el
     modal global —desde cualquier página— y quien la muestra es Leads: es el único
     punto que los dos ven. Tras un F5 se pierde, y ahí Leads lo reengancha solo
     preguntando por /api/pipeline/runs. */
  const [run, setRun] = useState(null)
  const runId = run?.client === client ? run.id : null
  const setRunId = (id, owner = client) => setRun({ client: owner, id })
  const { pathname } = useLocation()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [title, sub] = TITLES[pathname] || (/^\/clientes\/[^/]+\/onboarding$/.test(pathname) && TITLES['/clientes/:id/onboarding']) || ['ASXUM', '']
  const [authed, setAuthed] = useState(null)   // null=checking · false=login · true=in
  const [authError, setAuthError] = useState(null)
  const [username, setUsername] = useState(null)
  const [fullName, setFullName] = useState(null) // nombre real (Google), si el backend lo manda — hoy puede no venir
  const [role, setRole] = useState(null)         // "admin" | "cro" | "cto" | null
  const [authEnabled, setAuthEnabled] = useState(false) // false = sin cuentas dadas de alta (mock/dev), sin restricciones
  const [navOpen, setNavOpen] = useState(false) // drawer móvil del sidebar
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [newBusinessOpen, setNewBusinessOpen] = useState(false)
  const canAddBusiness = !authEnabled || role === 'admin' || role === 'cro'
  const [authClients, setAuthClients] = useState([]) // client_ids del alcance (rol operador)
  const [googleClientId, setGoogleClientId] = useState(null)
  const scoped = isScoped(role)

  // Cmd/Ctrl+K en cualquier parte de la app abre el buscador de páginas/clientes.
  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((v) => !v)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  const refreshAuth = () => api.authStatus()
    .then((s) => {
      setAuthError(null)
      setAuthed(s.authenticated); setUsername(s.username || null)
      setFullName(s.full_name || null)
      setRole(s.role || null); setAuthEnabled(!!s.enabled)
      setAuthClients(s.clients || [])
      setGoogleClientId(s.google_client_id || null)
    })
    .catch((error) => setAuthError(error))

  useEffect(() => {
    refreshAuth()
    const onUnauth = () => { setAuthed(false); setUsername(null); setFullName(null); setRole(null); setAuthEnabled(false); setAuthClients([]) }
    window.addEventListener('zero-unauth', onUnauth)
    return () => window.removeEventListener('zero-unauth', onUnauth)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Login con Google: al volver del redirect (o si ya había sesión activa),
  // Supabase dispara este evento con el JWT — lo guardamos con el MISMO
  // mecanismo que usa el login local (setToken) y refrescamos el status
  // contra nuestro backend, que es quien de verdad decide rol/permiso.
  useEffect(() => {
    const { data: sub } = supabase.auth.onAuthStateChange((_event, session) => {
      if (session?.access_token) {
        setToken(session.access_token)
        refreshAuth()
      }
    })
    return () => sub.subscription.unsubscribe()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const { data: clients = [], error: clientsError, refetch: retryClients } = useQuery({ queryKey: ['clients'], queryFn: api.clients, enabled: authed === true })
  const { data: businessAccounts, error: businessAccountsError, refetch: retryBusinessAccounts } = useQuery({
    queryKey: ['accounts'], queryFn: api.accounts, enabled: authed === true && newBusinessOpen,
  })
  useEffect(() => {
    if (!client && clients.length) {
      setClient(clients.includes('losetaschile') ? 'losetaschile' : clients[0])
    }
  }, [clients, client])

  // Rol con alcance sin clientes asignados: el backend responde 403 a todo; se
  // explica acá en vez de mostrarlo como un fallo de conexión.
  if (authed === true && scoped && !authError && authClients.length === 0) return <NoClientsScreen username={username} onLogout={() => api.logout()} />
  if (authError || (authed === true && clientsError)) return (
    <div className="min-h-screen grid place-items-center p-6">
      <div className="text-center max-w-md" role="alert">
        <p className="font-semibold">No se pudo conectar con tus datos.</p>
        <p className="text-sm text-zinc-500 mt-2">No pudimos cargar la cuenta. Reintenta la conexión para ver tus clientes y leads.</p>
        <Button className="mt-4" onClick={() => authError ? refreshAuth() : retryClients()}>Reintentar conexión</Button>
      </div>
    </div>
  )
  if (authed === null) return <div className="min-h-screen grid place-items-center text-zinc-400">Cargando…</div>
  if (authed === false) return <Login onSuccess={refreshAuth} googleClientId={googleClientId} />
  // Login válido (Google u otro) pero sin app_metadata.role asignado todavía
  // en Supabase — el backend ya bloquea todo con 403 (fail closed); acá se
  // corta ANTES de intentar cargar páginas, para no mostrar una app rota.
  if (authEnabled && !role) return <NoRoleScreen username={username} onLogout={() => api.logout()} />

  return (
    <AppCtx.Provider value={{ client, setClient, clients, openLead: setLeadKey, openRun: () => setRunOpen(true), runId, setRunId, scoped, role }}>
      {/* Fondo: --surface en <body> (index.css): suelo neumórfico, liso. */}
      <div className="min-h-screen flex text-zinc-900">
        <Sidebar client={client} mobileOpen={navOpen} onClose={() => setNavOpen(false)} username={username} fullName={fullName} role={role} authEnabled={authEnabled} />
        <div className="flex-1 min-w-0">
          <header className="neu h-[68px] sticky top-0 z-20 rounded-none flex items-center px-4 md:px-8 gap-3">
            <Button variant="ghost" size="icon" shape="control" onClick={() => setNavOpen(true)} aria-label="Abrir menú"
              className="md:hidden -ml-1">
              <Menu size={20} />
            </Button>
            {pathname !== '/' && (
              <Button variant="ghost" size="icon" shape="control" onClick={() => nav(-1)} aria-label="Volver" title="Volver"
                className="shrink-0 -ml-1 md:ml-0">
                <ArrowLeft size={18} />
              </Button>
            )}
            {/* En 390px la barra lleva menú + volver + título + tema + cliente
                + "Buscar leads": el título quedaba truncado a una letra ("P…").
                El subtítulo es contexto, no navegación, así que desaparece
                primero y el título recupera el ancho. */}
            <div className="min-w-0 flex-1">
              <div className="font-display text-lg font-bold tracking-tight leading-tight truncate text-brand">{title}</div>
              <div className="text-xs text-zinc-500 truncate max-sm:hidden">{sub}</div>
            </div>
            <div className="ml-auto flex items-center gap-2">
              <ThemeToggle />
              <Button variant="soft" shape="control" onClick={() => setPaletteOpen(true)} title="Buscar (⌘K)"
                className="hidden sm:inline-flex gap-1.5 text-xs text-zinc-500 px-2.5 py-2 hover:text-zinc-700">
                <Search size={13} /> <kbd className="font-sans">⌘K</kbd>
              </Button>
              {(scoped ? clients.length > 1 : (clients.length > 0 || canAddBusiness)) && (
                <BusinessSwitcher clients={clients} client={client} onSelect={setClient}
                  canAdd={canAddBusiness} onAdd={() => setNewBusinessOpen(true)} />
              )}
              {canStartPipeline(role, authEnabled) && <Glow>
                {/* En móvil queda solo el "+": la etiqueta se come el ancho del
                    título y la acción se entiende igual por el icono. */}
                <Button variant="primary" onClick={() => setRunOpen(true)}
                  className="max-sm:px-3" title="Buscar leads">
                  <Plus size={15} /> <span className="max-sm:hidden">Buscar leads</span>
                </Button>
              </Glow>}
            </div>
          </header>

          <main className="p-4 md:p-8">
            <motion.div
              key={`${pathname}:${client || ''}`}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
            >
              {/* Guard solo para roles con alcance: una ruta fuera de su lista (incluida "/",
                  el Dashboard con todos los clientes) ni monta, redirige a su inicio. */}
              {scoped && !canSeePage(pathname, role, authEnabled) ? <Navigate to={homePath(role)} replace /> : (
              <Routes>
                <Route path="/" element={<Dashboard />} />
                <Route path="/vender" element={<Vender />} />
                <Route path="/campanas" element={<Campanas />} />
                <Route path="/leads" element={<Leads />} />
                <Route path="/pipeline" element={<Pipeline />} />
                <Route path="/forecast" element={<Forecast />} />
                <Route path="/clientes" element={<Clientes />} />
                <Route path="/clientes/:id/onboarding" element={<Onboarding />} />
                <Route path="/conectar" element={<Conectar />} />
                <Route path="/conversaciones" element={<Conversaciones />} />
                <Route path="/finanzas" element={<Finanzas />} />
                <Route path="/arquitectura" element={<Arquitectura />} />
                <Route path="/agentes" element={<Agentes />} />
                <Route path="/llamadas" element={<Llamadas />} />
                <Route path="/whatsapp" element={<Whatsapp />} />
                <Route path="/config" element={<Config />} />
                <Route path="/equipo" element={<Equipo />} />
                <Route path="/funciones" element={<Funciones />} />
                <Route path="/ciclo" element={<Ciclo />} />
                <Route path="/aprobar" element={<Aprobar />} />
                <Route path="/preferencias" element={<Preferencias />} />
                <Route path="/avances" element={<Avances />} />
              </Routes>
              )}
            </motion.div>
          </main>
        </div>

        <LeadModal key={client} client={client} leadKey={leadKey} onClose={() => setLeadKey(null)} />
        <RunModal open={runOpen} onClose={() => setRunOpen(false)} onStarted={setRunId} />
        {newBusinessOpen && (businessAccounts ? (
          <NewClientModal plans={businessAccounts.plans} existingClients={clients}
            onClose={() => setNewBusinessOpen(false)}
            onCreated={(id) => {
              qc.invalidateQueries({ queryKey: ['accounts'] })
              qc.invalidateQueries({ queryKey: ['clients'] })
              setClient(id)
              setNewBusinessOpen(false)
              nav(canSeePage('/whatsapp', role, authEnabled) ? '/whatsapp' : '/clientes')
            }} />
        ) : (
          <div className="fixed inset-0 z-50 bg-black/30 backdrop-blur-[3px] grid place-items-center p-4" onClick={() => setNewBusinessOpen(false)}>
            <Card className="neu-overlay w-full max-w-sm p-6 text-center" onClick={(e) => e.stopPropagation()}>
              {businessAccountsError ? <>
                <p className="text-sm font-medium">No se pudieron cargar los planes.</p>
                <Button variant="soft" className="mt-4" onClick={() => retryBusinessAccounts()}>Reintentar</Button>
              </> : <p className="text-sm text-zinc-500">Cargando planes…</p>}
              <Button variant="ghost" className="mt-4" onClick={() => setNewBusinessOpen(false)}>Cancelar</Button>
            </Card>
          </div>
        ))}
        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          pages={Object.entries(TITLES)
            .filter(([path]) => canSeePage(path, role, authEnabled) && (client || !path.includes(':id')))
            .map(([path, [label]]) => ({ path: path.replace(':id', encodeURIComponent(client || '')), label }))}
          clients={clients}
          currentClient={client}
          onNavigate={nav}
          onSelectClient={setClient}
          onOpenLead={setLeadKey}
          scoped={scoped}
        />
        <Toaster richColors position="top-right" offset={{ top: 84, right: 24 }} toastOptions={{ style: { borderRadius: '12px' } }} />
        <WhatsAppAttentionWatcher client={client} enabled={canSeePage('/whatsapp', role, authEnabled)}
          onOpen={(chatId, forClient) => nav('/whatsapp?tab=bandeja#wa-bandeja', { state: chatId ? { waChat: chatId, client: forClient } : undefined })} />
      </div>
    </AppCtx.Provider>
  )
}

function BusinessSwitcher({ clients, client, onSelect, canAdd, onAdd }) {
  const clientLabel = useClientLabel()
  const [open, setOpen] = useState(false)
  const root = useRef(null)

  useEffect(() => {
    if (!open) return
    const closeOutside = (event) => { if (!root.current?.contains(event.target)) setOpen(false) }
    const closeEscape = (event) => { if (event.key === 'Escape') setOpen(false) }
    document.addEventListener('pointerdown', closeOutside)
    document.addEventListener('keydown', closeEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOutside)
      document.removeEventListener('keydown', closeEscape)
    }
  }, [open])

  return (
    <div className="relative shrink-0" ref={root}>
      <Button variant="soft" shape="control" type="button" aria-label="Seleccionar negocio" aria-expanded={open} aria-haspopup="menu"
        onClick={() => setOpen((value) => !value)}
        className="max-w-[10rem] max-sm:max-w-[7rem] gap-1.5 px-3 max-sm:px-2 py-1.5 font-normal text-zinc-900">
        <span className="truncate">{client ? clientLabel(client) : 'Negocios'}</span><ChevronDown size={14} className="shrink-0 text-zinc-500" />
      </Button>
      {open && (
        <div role="menu" aria-label="Negocios" className="neu-ground neu-overlay animate-pop-in absolute right-0 top-full mt-2 w-56 max-w-[calc(100vw-2rem)] rounded-[14px] p-1.5 z-30 max-h-[min(70vh,22rem)] overflow-y-auto">
          {clients.map((name) => (
            <RowButton key={name} variant="ghost" size="auto" type="button" role="menuitemradio" aria-checked={name === client}
              onClick={() => { onSelect(name); setOpen(false) }}
              className="w-full justify-between gap-3 px-3 py-2 text-left font-normal text-zinc-700 [--neu-radius:8px]">
              <span className="truncate">{clientLabel(name)}</span>{name === client && <Check size={15} className="shrink-0 text-gold-deep" />}
            </RowButton>
          ))}
          {canAdd && <>
            {clients.length > 0 && <div className="-mx-1.5 my-1.5 border-t border-zinc-900/[0.08] dark:border-white/[0.08]" />}
            <RowButton variant="ghost" size="auto" type="button" role="menuitem" onClick={() => { setOpen(false); onAdd() }}
              className="w-full justify-start gap-2 px-3 py-2 text-left font-semibold text-gold-deep hover:text-gold-deep [--neu-radius:8px]">
              <Plus size={15} /> Agregar negocio
            </RowButton>
          </>}
        </div>
      )}
    </div>
  )
}

function NoClientsScreen({ username, onLogout }) {
  return (
    <div className="min-h-screen grid place-items-center p-4">
      <Card className="p-8 w-full max-w-sm text-center">
        <div className="font-display font-bold text-lg tracking-tight text-brand mb-2">Sin clientes asignados</div>
        <div className="text-sm text-zinc-500 mb-6">
          Tu cuenta{username ? <> (<b className="text-zinc-700">{username}</b>)</> : ''} aún no tiene clientes asignados. Avísale a Diego.
        </div>
        <Button variant="soft" onClick={onLogout} className="w-full">Salir</Button>
      </Card>
    </div>
  )
}

function NoRoleScreen({ username, onLogout }) {
  return (
    <div className="min-h-screen grid place-items-center p-4">
      <Card className="p-8 w-full max-w-sm text-center">
        <div className="font-display font-bold text-lg tracking-tight text-brand mb-2">Cuenta reconocida, sin rol asignado</div>
        <div className="text-sm text-zinc-500 mb-1">
          {username ? <>Tu cuenta (<b className="text-zinc-700">{username}</b>) inició sesión bien</> : 'Tu cuenta inició sesión bien'},
          pero todavía no tiene un rol asignado en ASXUM.
        </div>
        <div className="text-sm text-zinc-500 mb-6">Avísale a Diego para que te asigne uno.</div>
        <Button variant="soft" onClick={onLogout} className="w-full">Salir</Button>
      </Card>
    </div>
  )
}

function RunModal({ open, onClose, onStarted }) {
  const { setClient, client: ctxClient, clients, scoped, role } = useApp()
  const nav = useNavigate()
  const qc = useQueryClient()
  const EMPTY_ICP = { sells: '', industry: '', roles: '', companySize: '', regions: '', mustHave: '', exclude: '', context: '' }
  // Sin cliente por defecto: con acme, demo, heladerias y zeroai ya borrados del CRM, ese
  // default resucitaba un cliente de prueba en la base real con solo abrir el modal.
  const [form, setForm] = useState({ client: '', tier: 'GROWTH', query: '', count: 8, autoSend: false, provider: '', ...EMPTY_ICP })
  const [starting, setStarting] = useState(false)
  const [runError, setRunError] = useState('')
  const [showIcp, setShowIcp] = useState(false)
  const [icpLoaded, setIcpLoaded] = useState(false)

  // Precarga el cliente activo del encabezado si el campo sigue vacío — no pisa
  // lo que el usuario ya haya escrito a mano.
  useEffect(() => {
    if (ctxClient && !form.client) setForm((f) => (f.client ? f : { ...f, client: ctxClient }))
  }, [ctxClient]) // eslint-disable-line react-hooks/exhaustive-deps

  // Map a saved (normalized) ICP back into the form so it's editable, not write-only.
  const fillFromIcp = (icp) => setForm((f) => ({
    ...f,
    sells: icp.sells || '', industry: icp.industry || '',
    roles: (icp.buyer_roles || []).join(', '), companySize: icp.company_size || '',
    regions: (icp.regions || []).join(', '), mustHave: (icp.must_have || []).join(', '),
    exclude: (icp.exclude || []).join(', '), context: icp.context || '',
  }))

  const loadSavedIcp = () => {
    const c = form.client.trim()
    if (!c) { setIcpLoaded(true); return }
    api.icp(c).then(fillFromIcp).catch(() => {}).finally(() => setIcpLoaded(true))
  }

  // When the ICP panel opens, pull the client's saved profile so they see/edit it.
  useEffect(() => {
    if (open && showIcp && !icpLoaded) loadSavedIcp()
  }, [open, showIcp]) // eslint-disable-line react-hooks/exhaustive-deps

  // No se espera acá adentro (sin await bloqueando el modal): el motor real
  // (modelo local + búsqueda web) puede tardar varios minutos — encontrado en
  // vivo (2026-07-19) corriendo "empresas de mudanzas" real, tardó más de lo
  // que cualquier modal debería tener a alguien mirando la pantalla. Dispara
  // la corrida, cierra el modal al toque, y el progreso sigue en un toast
  // (toast.promise) que vive independiente del modal/componente — aunque
  // Diego navegue a otra página, el toast lo sigue avisando cuando termine.
  const run = () => {
    if (starting || !form.provider) return
    setRunError('')
    const icp = {}
    if (form.sells.trim()) icp.sells = form.sells.trim()
    if (form.industry.trim()) icp.industry = form.industry.trim()
    if (form.roles.trim()) icp.buyer_roles = form.roles.trim()
    if (form.companySize.trim()) icp.company_size = form.companySize.trim()
    if (form.regions.trim()) icp.regions = form.regions.trim()
    if (form.mustHave.trim()) icp.must_have = form.mustHave.trim()
    if (form.exclude.trim()) icp.exclude = form.exclude.trim()
    if (form.context.trim()) icp.context = form.context.trim()
    const targetClient = form.client.trim()
    if (!targetClient) { toast.error('Elige un cliente antes de buscar leads.'); return }

    /* Antes esto llamaba a /api/pipeline, que deja la request abierta los minutos que
       tarda la corrida real y solo devuelve algo al final: el único rastro era un toast.
       Ahora arranca y responde al instante, y el avance se ve empresa por empresa en la
       pantalla de Leads, que es donde uno quiere estar mirando mientras corre. */
    setStarting(true)
    api.startPipeline({
      provider: form.provider,
      client: targetClient,
      tier: form.tier,
      query: form.query.trim() || 'leads B2B',
      count: Number(form.count) || 8,
      auto_send: scoped ? false : form.autoSend,
      ...(Object.keys(icp).length ? { icp } : {}),
    })
      .then((d) => {
        setClient(targetClient)
        onClose()
        onStarted?.(d.run, targetClient)
        nav(scoped ? homePath(role) : '/leads')
      })
      .catch((e) => setRunError(`No se pudo iniciar la búsqueda: ${e.message}`))
      .finally(() => setStarting(false))
  }

  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 bg-black/30 backdrop-blur-[3px] flex items-center justify-center p-4"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => { if (!starting) onClose() }}>
          <motion.div className="neu-ground neu-overlay panel max-w-md w-full p-6 space-y-4 max-h-[90dvh] overflow-y-auto" role="dialog" aria-modal="true" aria-label="Buscar leads"
            initial={{ opacity: 0, scale: 0.98, y: 6 }} animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.98, y: 6 }} transition={{ duration: 0.2, ease: [0.2, 0.8, 0.2, 1] }}
            onClick={(e) => e.stopPropagation()}>
            <div className="font-display text-lg font-bold tracking-tight text-brand">Buscar leads</div>
            <fieldset disabled={starting}>
              <legend className="text-sm font-medium mb-2">¿Qué motor quieres usar?</legend>
              <RadioGroup name="pipeline-provider" value={form.provider} className="grid-cols-3 gap-2"
                onValueChange={(value) => { setForm(f => ({ ...f, provider: value })); setRunError('') }}>
                {[['openai', 'OpenAI', 'API de pago'], ['anthropic', 'Anthropic', 'API de pago'], ['qwen', 'Qwen', 'Modelo local']].map(([value, label, detail]) => (
                  <label key={value} className={`${form.provider === value ? 'neu-pressed' : 'neu neu-active-sink'} neu-tile flex flex-col items-center p-3 text-center cursor-pointer`}>
                    <RadioGroupItem value={value} />
                    <span className="flex items-center justify-center h-10 mt-2" aria-hidden="true">
                      <img src={`/technology/${value}.svg`} alt="" width={32} height={32}
                        style={{ display: 'block', width: 32, height: 32, objectFit: 'contain' }} />
                    </span>
                    <span className="block text-sm font-semibold mt-1">{label}</span>
                    <span className="block text-[11px] text-zinc-500 mt-1">{detail}</span>
                  </label>
                ))}
              </RadioGroup>
              <p className="text-xs text-zinc-500 mt-2">Se usará solo en esta búsqueda. Si no está disponible, te avisaremos.</p>
            </fieldset>
            {runError && <p role="alert" className="text-sm text-rose-600">{runError}</p>}
            <div className="grid grid-cols-2 gap-3">
              <div className={scoped ? 'col-span-2' : ''}><label className="block text-xs text-zinc-500 mb-1">Cliente</label>
                {scoped ? (
                  clients.length === 1
                    ? <div className="text-sm font-medium py-2">{clients[0]}</div>
                    : <Select className="w-full" value={form.client} onChange={(e) => { setForm({ ...form, client: e.target.value }); setIcpLoaded(false) }}>
                      {clients.map((c) => <option key={c} value={c}>{clientLabel(c)}</option>)}
                    </Select>
                ) : (
                  <Input value={form.client} onChange={(e) => { setForm({ ...form, client: e.target.value }); setIcpLoaded(false) }} placeholder="nombre del cliente" />
                )}</div>
              {!scoped && <div><label className="block text-xs text-zinc-500 mb-1">Plan</label>
                <Select className="w-full" value={form.tier} onChange={(e) => setForm({ ...form, tier: e.target.value })}>
                  {['STARTER', 'GROWTH', 'SCALE', 'ENTERPRISE'].map((t) => <option key={t}>{t}</option>)}
                </Select></div>}
            </div>
            <div><label className="block text-xs text-zinc-500 mb-1">Búsqueda</label>
              <Input value={form.query} onChange={(e) => setForm({ ...form, query: e.target.value })} placeholder="agencias de marketing en Santiago" /></div>
            <div><label className="block text-xs text-zinc-500 mb-1">Cantidad</label>
              <Input type="number" value={form.count} onChange={(e) => setForm({ ...form, count: e.target.value })} className="w-28" /></div>

            {scoped ? (
              <p className="text-xs text-zinc-500">El primer mensaje queda en borrador: lo revisas y mandas desde la ficha del lead en el Pipeline.</p>
            ) : <label className="flex items-start gap-2 text-xs text-zinc-500 cursor-pointer">
              <Switch size="sm" checked={form.autoSend}
                onCheckedChange={(v) => setForm({ ...form, autoSend: v })}
                className="mt-0.5" />
              <span>
                <span className="font-medium text-zinc-700">Enviar automático al calificar</span>
                <br />Si lo dejas apagado, el primer mensaje queda en borrador — lo revisas y mandas
                desde la ficha del lead en el Pipeline.
              </span>
            </label>}

            <div className="border-t border-zinc-100 pt-3">
              <div className="flex items-center justify-between">
                <Button variant="link" type="button" onClick={() => setShowIcp((v) => !v)}
                  className="h-auto p-0 text-left whitespace-normal text-xs">
                  {showIcp ? '− Ocultar' : '+ Definir'} perfil del cliente (ICP) — adaptación a medida
                </Button>
                {showIcp && (
                  <Button variant="link" type="button" onClick={loadSavedIcp}
                    className="h-auto p-0 text-[11px] text-zinc-400 hover:text-zinc-600">
                    ↻ cargar guardado
                  </Button>
                )}
              </div>
              {showIcp && (
                <div className="grid grid-cols-2 gap-3 mt-3">
                  <div className="col-span-2"><label className="block text-xs text-zinc-500 mb-1">Qué vende el cliente</label>
                    <Input value={form.sells} onChange={(e) => setForm({ ...form, sells: e.target.value })} placeholder="pallets de madera" /></div>
                  <div><label className="block text-xs text-zinc-500 mb-1">Rubro / industria</label>
                    <Input value={form.industry} onChange={(e) => setForm({ ...form, industry: e.target.value })} placeholder="logística, agro" /></div>
                  <div><label className="block text-xs text-zinc-500 mb-1">Tamaño de empresa</label>
                    <Input value={form.companySize} onChange={(e) => setForm({ ...form, companySize: e.target.value })} placeholder="PyME, 50–200" /></div>
                  <div><label className="block text-xs text-zinc-500 mb-1">Decisor (roles)</label>
                    <Input value={form.roles} onChange={(e) => setForm({ ...form, roles: e.target.value })} placeholder="Jefe de Logística" /></div>
                  <div><label className="block text-xs text-zinc-500 mb-1">Zonas</label>
                    <Input value={form.regions} onChange={(e) => setForm({ ...form, regions: e.target.value })} placeholder="RM, Valparaíso" /></div>
                  <div className="col-span-2"><label className="block text-xs text-zinc-500 mb-1">Requisitos (must-have)</label>
                    <Input value={form.mustHave} onChange={(e) => setForm({ ...form, mustHave: e.target.value })} placeholder="camión >12m, frío" /></div>
                  <div className="col-span-2"><label className="block text-xs text-zinc-500 mb-1">Excluir</label>
                    <Input value={form.exclude} onChange={(e) => setForm({ ...form, exclude: e.target.value })} placeholder="competidores, retail" /></div>
                  <div className="col-span-2"><label className="block text-xs text-zinc-500 mb-1">Contexto extra</label>
                    <Input value={form.context} onChange={(e) => setForm({ ...form, context: e.target.value })} placeholder="vende solo B2B, ticket alto" /></div>
                  <div className="col-span-2 text-[11px] text-zinc-400">Separa varios con coma. Se guarda por cliente y adapta el scoring y los mensajes.</div>
                </div>
              )}
            </div>

            <div className="flex justify-end gap-2 pt-1">
              <Button variant="ghost" onClick={onClose} disabled={starting}>Cancelar</Button>
              <Button variant="accent" onClick={run} disabled={starting || !form.provider}>{starting ? 'Iniciando…' : 'Iniciar búsqueda'}</Button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
