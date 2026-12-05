import { needsPopup } from '../../lib/whatsapp-attention'

// Los identificadores @lid y @g.us no son números de teléfono.
export function chatLabel(chat) {
  const name = String(chat?.name || '').trim()
  if (name && !name.includes('@') && !/^[+\d()\s.-]+$/.test(name)) return name
  const id = String(chat?.id || '')
  if (chat?.isGroup || id.endsWith('@g.us')) return 'Grupo sin nombre'
  const number = name && /^[+\d()\s.-]+$/.test(name) && name !== id.split('@')[0]
    ? name
    : id.endsWith('@c.us') ? id.split('@')[0] : ''
  const digits = number.replace(/\D/g, '')
  return digits.length >= 4 ? '••• ' + digits.slice(-4) : 'Contacto sin nombre'
}

export const statusLabels = {
  attention: 'Requiere atención',
  paused: 'En pausa',
  manual: 'Atención manual',
  agent: 'Agente activo',
  unknown: 'Estado sin confirmar',
}

export function chatStatus(chat, responseMode, attention) {
  if (attention || needsPopup(chat, responseMode)) return 'attention'
  if (chat?.handoff) return 'paused'
  if (responseMode === 'manual') return 'manual'
  if (responseMode === 'automatic' && !chat?.isGroup) return 'agent'
  return 'unknown'
}
