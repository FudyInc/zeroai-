// Reglas puras de las fotos del chat; el componente (ChatPhoto.jsx) solo dibuja.
const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']

export const isPhotoType = type => PHOTO_TYPES.includes(String(type || '').split(';')[0].trim().toLowerCase())

// Motivo que acompaña a «Foto no disponible». El backend ya lo manda en español;
// "Not Found" a secas es la ruta inexistente de FastAPI, no una foto perdida.
export function photoReason(error) {
  if (!error?.status) return error?.reason || 'No hubo respuesta del servidor.'
  if (error.status === 404 && error.message === 'Not Found') return 'El servidor todavía no entrega fotos.'
  return error.message || ''
}

export function photoLabel(outgoing, time) {
  return 'Foto ' + (outgoing ? 'enviada' : 'recibida') + (time ? ' a las ' + time : '')
}
