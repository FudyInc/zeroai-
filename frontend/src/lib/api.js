import { supabase, supabaseAuthDisponible } from './supabase'
import { entrarConSupabase } from './acceso-google'
import { setClientLabels } from './clientLabels'

// En dev: '' → el proxy de Vite manda /api a localhost:8800.
// En prod (Vercel): definí VITE_API_URL con la URL del backend en Render.
export const BASE = import.meta.env.VITE_API_URL || ''

const TOKEN_KEY = 'zero_token'
export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY))

const RUTA_CONTRASENA = '/api/conectar/contrasena'
let cambioContrasena = null

// Respuesta cruda con sesión y errores ya resueltos; `req` la lee como JSON.
async function request(path, opts = {}) {
  const headers = { ...(opts.headers || {}) }
  const t = getToken()
  if (t) headers.Authorization = 'Bearer ' + t
  // El backend hoy vive detrás de un túnel gratis de ngrok — sin este header,
  // ngrok le muestra a cualquier request con pinta de navegador (Chrome, etc.)
  // una página HTML de advertencia en vez de dejar pasar la respuesta JSON real.
  // Curl/Postman no la disparan (por eso "funcionaba" al probarlo a mano) pero
  // el dashboard sí, silenciosamente: r.json() fallaba y cada panel quedaba
  // vacío. Header inofensivo si el backend deja de estar detrás de ngrok.
  headers['ngrok-skip-browser-warning'] = 'true'
  const r = await fetch(BASE + path, { ...opts, headers })
  if (r.status === 401) {
    // Cambiar la contraseña anula la sesión anterior: lo que iba en camino se repite con la nueva.
    if (path !== RUTA_CONTRASENA) await cambioContrasena
    const vigente = getToken()
    if (t && vigente && vigente !== t) return request(path, opts)
    setToken(null)
    window.dispatchEvent(new Event('zero-unauth'))
    throw new Error('Sesión no autorizada')
  }
  if (!r.ok) {
    let body = null
    try { body = await r.json() } catch { /* respuesta sin JSON */ }
    // `detail` es texto, salvo en la validación de FastAPI/Pydantic: ahí es una lista de {loc, msg}.
    const detail = body && Array.isArray(body.detail)
      ? body.detail.map((d) => (d && d.msg ? [...(d.loc || []).filter((x) => x !== 'body'), d.msg].join(': ') : String(d))).join('; ')
      : body && body.detail
    const err = new Error(detail || r.statusText || 'HTTP ' + r.status)
    err.status = r.status
    err.body = body
    throw err
  }
  return r
}
const req = async (path, opts) => (await request(path, opts)).json()
const q = encodeURIComponent

// Una sesión vieja de Supabase guardada en el navegador se vuelve a emitir al recuperar
// el foco y pisaría este token: se borra solo de este navegador, sin depender de la red.
async function abrirSesionLocal(d) {
  try { await supabase.auth.signOut({ scope: 'local' }) } catch { /* Supabase caído */ }
  setToken(d.token)
  return d
}

export const api = {
  health: () => req('/api/health'),
  claudeCredit: () => req('/api/pooledge/claude-credit?client=losetaschile'),
  saveClaudeCredit: (body) => req('/api/pooledge/claude-credit?client=losetaschile', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  }),
  avances: () => req('/api/avances').then((d) => d.entries),
  clients: () => req('/api/clients').then((d) => { setClientLabels(d.labels); return d.clients }),
  accounts: () => req('/api/accounts'),
  setPlan: (c, tier) =>
    req('/api/accounts/' + q(c) + '/plan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tier }) }),
  kpis: (c) => req('/api/kpis?client=' + q(c)),
  pooledgeExcelReview: (c) => req('/api/pooledge/excel-review?client=' + q(c)),
  board: (c) => req('/api/board?client=' + q(c)),
  leads: (c, { group = 'todos', limit = 50, offset = 0 } = {}) =>
    req(`/api/leads?client=${q(c)}&group=${q(group)}&limit=${limit}&offset=${offset}`),
  lead: (c, k) => req('/api/leads/' + q(k) + '?client=' + q(c)),
  searchLeads: (client, query, limit = 20) => req(`/api/leads/search?client=${q(client)}&q=${q(query)}&limit=${limit}`),
  moveStage: (c, k, stage) =>
    req('/api/leads/' + q(k) + '/stage?client=' + q(c), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ stage }),
    }),
  reply: (c, k, body) =>
    req('/api/leads/' + q(k) + '/reply?client=' + q(c), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
    }),
  // Bandeja de aprobación. Sin cliente = de todos a la vez (lo que trabajaron
  // las corridas automáticas del día, ver /api/leads/pending).
  pendingOutreach: (c) =>
    req('/api/leads/pending' + (c ? '?client=' + q(c) : '')).then((d) => d.pending),
  sendOutreach: (c, k, body) =>
    req('/api/leads/' + q(k) + '/send?client=' + q(c), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
    }),
  team: () => req('/api/team'),
  setTeamRole: (userId, role) =>
    req('/api/team/' + q(userId) + '/role', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ role }),
    }),
  setTeamClients: (userId, clients) =>
    req('/api/team/' + q(userId) + '/clients', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clients }),
    }),
  icp: (c) => req('/api/icp?client=' + q(c)).then((d) => d.icp),
  campaigns: (c) => req('/api/campaigns?client=' + q(c)),
  optimizeCampaigns: (c) => req('/api/campaigns/optimize?client=' + q(c)),
  campaignReview: (c) => req('/api/campaigns/review?client=' + q(c)),
  runCampaignReview: (c) => req('/api/campaigns/review?client=' + q(c), { method: 'POST' }),
  campaignAds: (c, since) => req('/api/campaigns/ads?client=' + q(c) + (since ? '&since=' + q(since) : '')),
  suggestAd: (c, id) => req('/api/campaigns/ads/suggest?client=' + q(c) + '&ad_id=' + q(id)),
  syncAdLeads: (c) => req('/api/campaigns/sync-leads?client=' + q(c), { method: 'POST' }),
  leadsByAd: (c, ad_id) => req('/api/leads/by-ad/' + q(ad_id) + '?client=' + q(c)),
  instagramStatus: (c) => req('/api/instagram/status?client=' + q(c)),
  setInstagramForms: (c, ids) =>
    req('/api/instagram/forms?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lead_form_ids: ids }) }),
  marketing: (c) => req('/api/marketing?client=' + q(c)),
  setMarketing: (c, body) =>
    req('/api/marketing?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  forecast: (c) => req('/api/forecast?client=' + q(c)),
  finance: (month) => req('/api/finance' + (month ? '?month=' + q(month) : '')),
  runPipeline: (body) =>
    req('/api/pipeline', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),

  /* La corrida en dos tiempos. `runPipeline` (arriba) abre la request y la deja abierta
     los minutos que tarde el pipeline real: sirve para un script, pero deja al dashboard
     sin nada que mostrar mientras tanto. Estos tres devuelven al instante y el avance se
     lee por separado. El endpoint síncrono sigue existiendo a propósito. */
  startPipeline: async (body) => {
    try {
      return await req(body.provider ? '/api/pipeline/start-selected' : '/api/pipeline/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    } catch (error) {
      if (body.provider && error.status === 404 && error.message !== 'cliente no encontrado') throw new Error('El servidor necesita actualizarse o reiniciarse para permitir elegir motor. No se inició la búsqueda.')
      throw error
    }
  },

  /* 404 cuando la corrida no existe o el anillo de 20 ya la olvidó. Para la UI son el
     mismo caso —no hay nada que mostrar—, así que se deja pasar el error tal cual y lo
     resuelve quien consulta. */
  pipelineProgress: (run) => req('/api/pipeline/progress?run=' + q(run)),

  /* Las corridas que el proceso todavía recuerda: con esto la pantalla se reengancha
     sola después de un F5, sin guardar el id en el navegador. */
  pipelineRuns: (limit = 10) => req('/api/pipeline/runs?limit=' + q(limit)).then((d) => d.runs || []),
  testEmail: (client, to) =>
    req('/api/test-email', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ client, to }) }),
  simulateAgent: (body) =>
    req('/api/whatsapp/simulate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  vendors: () => req('/api/vendors'),
  saveVendor: (body) =>
    req('/api/vendors', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  vendorFor: (c) => req('/api/vendor?client=' + q(c)),
  agentProfile: (c) => req('/api/agent-profile?client=' + q(c)),
  setAgentProfile: (c, profile) =>
    req('/api/agent-profile?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(profile) }),
  setResponseMode: (c, response_mode) =>
    req('/api/whatsapp/response-mode?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ response_mode }) }),
  setVendor: (c, vendor_id) =>
    req('/api/vendor?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ vendor_id }) }),
  pricing: (c) => req('/api/pricing?client=' + q(c)),
  setPricing: (c, pricing) =>
    req('/api/pricing?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pricing }) }),
  knowledge: (c) => req('/api/knowledge?client=' + q(c)),
  /* Banco de casos: el set de preguntas con el que se vuelve a probar al agente
     después de cada cambio de ficha. POST reemplaza el banco completo (mismo patrón
     que pricing), no agrega. */
  cases: (c) => req('/api/cases?client=' + q(c)).then((d) => d.cases || []),
  setCases: (c, cases) =>
    req('/api/cases?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cases }) }),

  /* Historial de la ficha. La lista no trae los textos enteros —son miles de
     caracteres cada uno—, así que el texto completo se pide por versión. */
  knowledgeVersions: (c) => req('/api/knowledge/versions?client=' + q(c)),
  knowledgeVersion: (c, version) => req('/api/knowledge/versions?client=' + q(c) + '&version=' + q(version)),
  rollbackKnowledge: (c, version) =>
    req('/api/knowledge/rollback?client=' + q(c) + '&version=' + q(version), { method: 'POST' }),

  setKnowledge: (c, knowledge) =>
    req('/api/knowledge?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ knowledge }) }),
  /* Onboarding por archivo: plantilla, vista previa, aplicar, lista de chequeo y reglas del negocio. */
  onboardingStatus: (c) => req('/api/onboarding/status?client=' + q(c)),
  onboardingTemplate: async (kind) => {
    const t = getToken()
    const r = await fetch(BASE + '/api/onboarding/template?kind=' + q(kind), {
      headers: { ...(t ? { Authorization: 'Bearer ' + t } : {}), 'ngrok-skip-browser-warning': 'true' },
    })
    if (!r.ok) throw new Error(r.statusText || 'HTTP ' + r.status)
    return r.blob()
  },
  onboardingPreview: (c, body) =>
    req('/api/onboarding/preview?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  onboardingApply: (c, body) =>
    req('/api/onboarding/apply?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  /* Entrada única: archivos, enlace de Google Sheets o texto → qué se entendió; responder; confirmar. */
  onboardingSheets: (c) => req('/api/onboarding/sheets?client=' + q(c)),
  onboardingEntrada: (c, body) =>
    req('/api/onboarding/entrada?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  onboardingResponder: (c, token, respuestas) =>
    req('/api/onboarding/entrada/respuestas?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token, respuestas }) }),
  onboardingConfirmar: (c, token) =>
    req('/api/onboarding/entrada/aplicar?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) }),
  onboardingReglas: (c) => req('/api/onboarding/reglas?client=' + q(c)),
  setOnboardingReglas: (c, reglas) =>
    req('/api/onboarding/reglas?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ reglas }) }),
  conversation: (c, lead, limit = 50) =>
    req(`/api/conversation?client=${q(c)}&lead=${q(lead)}&limit=${limit}`),
  pitchCompose: (body) =>
    req('/api/pitch/compose', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  pitchGenerate: (body) =>
    req('/api/pitch/generate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  pitchSend: (body) =>
    req('/api/pitch/send', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  usedEmails: (c) => req('/api/emails?client=' + q(c)).then((d) => d.emails),
  authStatus: () => req('/api/auth/status'),
  login: (username, password) =>
    req('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password }) })
      .then((d) => abrirSesionLocal(d)),
  // Redirige a Google; a la vuelta, App.jsx toma la sesión vía
  // supabase.auth.onAuthStateChange y la guarda con setToken (mismo lugar de
  // verdad que el login local).
  signInWithGoogle: () => entrarConSupabase(supabaseAuthDisponible,
    () => supabase.auth.signInWithOAuth({ provider: 'google', options: { redirectTo: window.location.origin } })),
  // Google directo (sin Supabase): el backend valida la credencial y abre la sesión.
  loginGoogle: (credential) =>
    req('/api/login/google', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ credential }) })
      .then((d) => abrirSesionLocal(d)),
  cambiarContrasena: (actual, nueva) => {
    const cambio = req(RUTA_CONTRASENA, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ actual, nueva }) })
      .then((d) => { setToken(d.token) })
    cambioContrasena = cambio.catch(() => {})
    return cambio
  },
  logout: () => {
    setToken(null)
    supabase.auth.signOut().finally(() => window.location.reload())
  },
  metaadsAccounts: (c) => req('/api/metaads/accounts?client=' + q(c)),
  setMetaadsToken: (c, token) =>
    req('/api/metaads/token?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) }),
  whatsappStatus: (c) => req('/api/whatsapp/status?client=' + q(c)),
  whatsappWebStatus: (c) => req('/api/whatsapp/web/status' + (c ? '?client=' + q(c) : '')),
  whatsappReadiness: (c) => req('/api/whatsapp/readiness?client=' + q(c)),
  whatsappWebChats: (c) => req('/api/whatsapp/web/chats?client=' + q(c)),
  whatsappWebMessages: (c, chatId) => req('/api/whatsapp/web/chats/' + q(chatId) + '/messages?client=' + q(c)),
  // Bytes de una foto del chat (Blob), no JSON.
  whatsappWebPhoto: (c, chatId, messageId, signal) =>
    request(`/api/whatsapp/web/chats/${q(chatId)}/media?client=${q(c)}&message_id=${q(messageId)}`, { signal, cache: 'no-store' }).then((r) => r.blob()),
  whatsappWebHandoff: (c, chatId, active) =>
    req('/api/whatsapp/web/chats/' + q(chatId) + '/handoff?client=' + q(c), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ active }),
    }),
  whatsappWebReply: (c, chatId, text) =>
    req('/api/whatsapp/web/chats/' + q(chatId) + '/messages?client=' + q(c), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }),
    }),
  whatsappAttention: (c, includeResolved = false) =>
    req('/api/whatsapp/attention?client=' + q(c) + (includeResolved ? '&include_resolved=true' : '')),
  answerAttention: (c, clave, respuesta) =>
    req('/api/whatsapp/attention/answer?client=' + q(c), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clave, respuesta, send: true }),
    }),
  aliasAttention: (c, clave, opcion) =>
    req('/api/whatsapp/attention/alias?client=' + q(c), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clave, opcion }),
    }),
  dismissAttention: (c, clave) =>
    req('/api/whatsapp/attention/dismiss?client=' + q(c), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clave }),
    }),
  sendAttentionToLinear: (c, clave) =>
    req('/api/whatsapp/attention/linear?client=' + q(c), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clave }),
    }),
  config: () => req('/api/config'),
  configLlaves: () => req('/api/config/llaves'),
  guardarLlave: (nombre, valor) => req('/api/config/llaves', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ nombre, valor }),
  }),
  probarLlave: (nombre) => req('/api/config/llaves/probar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ nombre }),
  }),
  clientIntegrations: (c) => req('/api/integrations?client=' + q(c)),
  setClientIntegration: (c, channel, values) =>
    req('/api/integrations?client=' + q(c) + '&channel=' + q(channel), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ values }) }),
  /* «Conecta tu agente» (api_conectar.py). */
  conectar: (c) => req('/api/conectar?client=' + q(c)),
  conectarWhatsapp: (c) => req('/api/conectar/whatsapp?client=' + q(c)),
  conectarWhatsappIniciar: (c) => req('/api/conectar/whatsapp/iniciar?client=' + q(c), { method: 'POST' }),
  conectarWhatsappNumero: (c) => req('/api/conectar/whatsapp/numero?client=' + q(c), { method: 'POST' }),
  conectarCorreo: (c, body) => req('/api/conectar/correo?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  conectarCorreoQuitar: (c) => req('/api/conectar/correo/quitar?client=' + q(c), { method: 'POST' }),
  conectarMetaIniciar: (c) => req('/api/conectar/meta/iniciar?client=' + q(c), { method: 'POST' }),
  conectarMetaTerminar: (c, body) => req('/api/conectar/meta/terminar?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  conectarMetaOpciones: (c) => req('/api/conectar/meta/opciones?client=' + q(c)),
  conectarMetaElegir: (c, body) => req('/api/conectar/meta/elegir?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  conectarMetaQuitar: (c) => req('/api/conectar/meta/quitar?client=' + q(c), { method: 'POST' }),
  conectarEncender: (c, activo) => req('/api/conectar/encender?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ activo }) }),
  accesos: (c) => req('/api/accesos?client=' + q(c)),
  crearAcceso: (c, usuario, confirmar = false) => req('/api/accesos?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ usuario, confirmar }) }),
  quitarAcceso: (c, usuario) => req('/api/accesos/quitar?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ usuario }) }),
  cargarSaldo: (c, body) => req('/api/saldo?client=' + q(c), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  agentsTelemetry: (limit = 40) => req('/api/agents/telemetry?limit=' + limit),
  setConfig: (body) =>
    req('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  assistants: (c) => req('/api/assistants?client=' + q(c)).then((d) => d.assistants),
  vapiNumbers: (c) => req('/api/vapi/numbers?client=' + q(c)).then((d) => d.numbers),
  call: (body) =>
    req('/api/call', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  functions: (c) => req('/api/functions?client=' + q(c)).then((d) => d.functions),
  saveFunction: (body) =>
    req('/api/functions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  deleteFunction: (c, id) => req('/api/functions/' + q(id) + '?client=' + q(c), { method: 'DELETE' }),
  runFunction: (c, id) => req('/api/functions/' + q(id) + '/run?client=' + q(c), { method: 'POST' }),

  // El ciclo autónomo. Dos llamadas y no una porque cambian a ritmos muy distintos:
  // la cola se mueve durante una tanda, el historial de salud una vez al día. Juntarlas
  // haría que cada refresco de la cola pague un `git show` por informe.
  cicloEstado: () => req('/api/ciclo/estado'),
  cicloSalud: (dias = 14) => req('/api/ciclo/salud?dias=' + dias),
}
