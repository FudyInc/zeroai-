/* Reglas de presentación de la bandeja estilo WhatsApp Web. Lógica pura, sin
   React ni imports, para poder probarla con node --test. */

// El puente manda los adjuntos como «[tipo]»: se muestran como en WhatsApp.
const MEDIA_PREVIEW = {
  image: 'Foto', video: 'Video', ptt: 'Mensaje de voz', audio: 'Audio', document: 'Documento',
  sticker: 'Sticker', location: 'Ubicación', vcard: 'Contacto', revoked: 'Se eliminó este mensaje',
  poll_creation: 'Encuesta', archivo: 'Archivo',
}

export function previewText(text) {
  const raw = String(text || '').trim()
  const media = raw.match(/^\[([a-z_]+)\]$/)
  if (media) return MEDIA_PREVIEW[media[1]] || 'Archivo'
  return raw
}

const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
const WEEKDAYS = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado']

// Separador de día como WhatsApp Web: Hoy, Ayer, el día de la semana dentro de
// la última semana y, más atrás, la fecha.
export function dayLabel(date, now = new Date()) {
  const diff = Math.round((startOfDay(now) - startOfDay(date)) / 86400000)
  if (diff === 0) return 'Hoy'
  if (diff === 1) return 'Ayer'
  if (diff > 1 && diff < 7) return WEEKDAYS[date.getDay()].replace(/^./, (c) => c.toUpperCase())
  const dd = String(date.getDate()).padStart(2, '0')
  const mm = String(date.getMonth() + 1).padStart(2, '0')
  return `${dd}-${mm}-${date.getFullYear()}`
}

// Hora en la lista de chats: la hora si es de hoy; si no, la misma regla del separador.
export function listTime(date, now = new Date()) {
  const diff = Math.round((startOfDay(now) - startOfDay(date)) / 86400000)
  if (diff === 0) return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
  return dayLabel(date, now)
}

// Mismo autor seguido (y mismo día) = un grupo: solo el primero lleva colita y nombre.
export function startsGroup(message, previous) {
  if (!previous) return true
  if (Boolean(message.fromMe) !== Boolean(previous.fromMe)) return true
  if ((message.author || '') !== (previous.author || '')) return true
  const a = new Date((message.timestamp || 0) * 1000)
  const b = new Date((previous.timestamp || 0) * 1000)
  return startOfDay(a) !== startOfDay(b)
}

// Iniciales para el avatar; sin nombre real (número enmascarado, grupo sin nombre) no hay.
export function initials(label) {
  const words = String(label || '').replace(/[^\p{L}\p{N}\s]/gu, ' ').trim().split(/\s+/).filter(Boolean)
  if (!words.length || /^\d+$/.test(words[0]) || /sin nombre$/i.test(label)) return ''
  return (words[0][0] + (words[1]?.[0] || '')).toUpperCase()
}

// Número del encabezado: solo los @c.us traen teléfono. Formato chileno si calza.
export function chatPhone(chatId) {
  const id = String(chatId || '')
  if (!id.endsWith('@c.us')) return ''
  const d = id.split('@')[0].replace(/\D/g, '')
  if (/^569\d{8}$/.test(d)) return `+56 9 ${d.slice(3, 7)} ${d.slice(7)}`
  return d.length >= 8 ? '+' + d : ''
}

// Checks de entrega. Solo con ack del puente; sin dato, nada.
export function receipt(ack) {
  if (ack === null || ack === undefined || ack === '') return null
  switch (Number(ack)) {
    case -1: return { kind: 'error', label: 'Error de envío' }
    case 0: return { kind: 'pending', label: 'Pendiente' }
    case 1: return { kind: 'sent', label: 'Enviado' }
    case 2: return { kind: 'delivered', label: 'Entregado' }
    case 3: return { kind: 'read', label: 'Leído' }
    case 4: return { kind: 'read', label: 'Reproducido' }
    default: return null
  }
}
