import { errorText } from './util.js'

/* Qué pasó de verdad al aprobar un borrador. El servidor responde 200 aunque el envío
   falle, y desde ese momento ya no acepta reenviarlo (zero/orchestrator.py,
   send_pending_outreach): solo un borrador sin procesar se puede volver a intentar.
     sent       salió
     simulated  quedó registrado, pero no salió ningún mensaje
     failed     es seguro que no salió
     unknown    pudo haber salido: nunca se ofrece reenviar */

const SENDABLE = ['email', 'whatsapp']
// Rechazos previos al envío: no hay credenciales, así que nada llegó al canal.
const NOT_CONFIGURED = ['sin_integracion', 'unconfigured']

export const PROBLEM_TITLE = { failed: 'No se envió', unknown: 'No sabemos si salió', simulated: 'No salió ningún mensaje' }

export function sendOutcome(response) {
  const result = response?.result
  const detail = result?.error || ''
  if (result?.status === 'sent') {
    if (result.via !== 'mock') return { kind: 'sent' }
    return {
      kind: 'simulated',
      detail: SENDABLE.includes(result.channel)
        ? 'El envío real está pausado. El lead quedó como contactado, pero no recibió nada.'
        : 'Este canal no se envía desde aquí: hazlo a mano. El lead ya quedó como contactado.',
    }
  }
  if (result?.status === 'skipped' || (result?.status === 'error' && NOT_CONFIGURED.includes(result.via)))
    return { kind: 'failed', detail }
  // Un error del canal puede llegar después de que el mensaje salió (p. ej. un tiempo de espera agotado).
  return { kind: 'unknown', detail }
}

export function sendErrorOutcome(error) {
  // Otra persona, u otra pestaña, ya lo aprobó: pudo salir en ese intento.
  if (error?.status === 400 && /borrador pendiente/.test(error.message))
    return { kind: 'unknown', detail: 'Este borrador ya se había procesado desde otra parte.' }
  // 4xx: el servidor rechazó la solicitud antes de enviar y el borrador sigue pendiente.
  if (error?.status >= 400 && error.status < 500) return { kind: 'failed', retry: true, detail: errorText(error) }
  if (error?.message === 'Sesión no autorizada') return { kind: 'failed', retry: true, detail: error.message }
  return { kind: 'unknown', detail: errorText(error) }
}

// Incluye el texto tal como lo entregó el servidor: un borrador nuevo para el mismo lead
// no debe quedar oculto por el anterior, y el servidor no les pone identificador.
export const draftKey = (item) => [item.client_id, item.key, item.outreach?.body || ''].join(':')

// En sessionStorage: recargar la página no debe borrar el aviso ni volver a ofrecer el envío.
const storageKey = (client) => 'zero-envios-con-problemas:' + client
export function loadHeld(client) {
  try { return JSON.parse(sessionStorage.getItem(storageKey(client))) || [] } catch { return [] }
}
export function saveHeld(client, held) {
  try { sessionStorage.setItem(storageKey(client), JSON.stringify(held)) } catch { /* sin almacenamiento: queda en memoria */ }
  return held
}

// Los que tuvieron problemas siguen a la vista aunque el servidor ya no los liste, y no
// vuelven a aparecer como borradores listos para enviar.
export function splitDrafts(pending, held) {
  const keys = new Set(held.map((h) => h.id))
  return { held, ready: pending.filter((item) => !keys.has(draftKey(item))) }
}
