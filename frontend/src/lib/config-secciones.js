/* Lógica pura de Configuración (pages/Config.jsx): en qué pestaña vive cada tarjeta,
   qué pestaña se abre al entrar y cómo se dice el estado de una tarjeta en una palabra.
   Los datos vienen tal cual del backend (/api/config, /api/config/llaves,
   /api/integrations, /api/marketing); aquí no se decide nada de negocio. */

export const SECCIONES = [
  { clave: 'conexiones', titulo: 'Conexiones' },
  { clave: 'anuncios', titulo: 'Anuncios' },
  { clave: 'sistema', titulo: 'Sistema' },
]

const CLAVES = SECCIONES.map((s) => s.clave)

/* Al entrar sin ?tab=, se abre la primera con algo pendiente en este orden: primero lo
   que deja al agente de WhatsApp sin responder, luego el respaldo, al final los anuncios
   (frontera de pago, nunca urgente). */
const PRIORIDAD = ['conexiones', 'sistema', 'anuncios']

export function esSeccion(clave) {
  return CLAVES.includes(clave)
}

// true / false / null (sin datos). WhatsApp Web cuenta como conectado con el número
// vinculado; Meta Cloud, con sus credenciales cargadas (mismo criterio que pages/Whatsapp).
export function whatsappConectado(integraciones) {
  if (!integraciones) return null
  return integraciones.whatsapp_provider === 'web' ? !!integraciones.whatsapp_number : !!integraciones.whatsapp_cloud
}

export function conteoLlaves(llaves) {
  if (!Array.isArray(llaves)) return null
  return { listas: llaves.filter((l) => l.configurada).length, total: llaves.length }
}

/* Qué tiene algo pendiente, por sección: true / false / null (aún sin datos). Las llaves
   globales no cuentan: casi todas son opcionales (motores alternativos, voz de pago) y
   abrirían Conexiones para siempre. Sin cliente elegido, lo del negocio no se juzga. */
export function pendientes({ client, integraciones, marketing, cfg } = {}) {
  const wa = client ? whatsappConectado(integraciones) : null
  return {
    conexiones: wa == null ? null : !wa,
    anuncios: client && marketing ? !marketing.metaads_connected : null,
    sistema: cfg ? !cfg.supabase : null,
  }
}

/* La pestaña a mostrar: la de ?tab= si es válida; si no, la primera pendiente según
   PRIORIDAD; si nada falta, Conexiones. `cargando` sin ?tab= devuelve '' para no abrir
   una pestaña y saltar a otra cuando lleguen los datos. */
export function seccionInicial(param, pend = {}, cargando = false) {
  if (esSeccion(param)) return param
  if (cargando) return ''
  return PRIORIDAD.find((c) => pend[c] === true) || 'conexiones'
}

// Una palabra para la cabecera de la tarjeta. `ok` null = sin datos: no se afirma nada.
export function palabraEstado(ok) {
  if (ok === true) return { palabra: 'Listo', tono: 'listo' }
  if (ok === false) return { palabra: 'Falta', tono: 'falta' }
  return { palabra: 'Sin datos', tono: 'desconocido' }
}
