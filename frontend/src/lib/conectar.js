// Lógica de «Conecta tu agente», aparte de las pantallas para poder probarla.

/* Cada negocio vuelve de Facebook a la misma dirección: se recuerda cuál partió, porque al
   recargar el panel puede quedar elegido otro. */
export const CLAVE_META = 'asxum-meta-negocio'

export function retornoMeta(search) {
  const p = new URLSearchParams(search)
  const state = p.get('state')
  if (p.get('code') && state) return { code: p.get('code'), state }
  if (p.get('error')) return { cancelado: true }
  return null
}

export function estadoWhatsapp(w) {
  if (!w) return { clave: 'cargando', texto: 'Consultando…' }
  if (w.vinculado) return { clave: 'listo', texto: 'Conectado' }
  switch (w.state) {
    case 'sin_iniciar': return { clave: 'inicio', texto: 'Sin conectar' }
    case 'scan_qr': return w.qr ? { clave: 'qr', texto: 'Escanea el código' } : { clave: 'espera', texto: 'Preparando el código…' }
    case 'ready': return w.numero ? { clave: 'otro_numero', texto: 'Cambió el teléfono' } : { clave: 'confirmando', texto: 'Guardando tu número…' }
    case 'auth_failed': return { clave: 'error', texto: 'No se pudo vincular' }
    case 'disconnected': return { clave: 'espera', texto: 'Se desconectó; reintentando…' }
    default: return { clave: 'espera', texto: 'Preparando la conexión…' }
  }
}

export const proveedorDeCorreo = (correo, proveedores = []) => {
  const dominio = String(correo).trim().toLowerCase().split('@')[1]
  return dominio ? proveedores.find((p) => p.dominios.includes(dominio)) || null : null
}

/* 56911112222 → +56 9 1111 2222; otros países, solo con el «+». */
export const telefono = (n) => {
  const m = /^569(\d{4})(\d{4})$/.exec(n || '')
  return m ? `+56 9 ${m[1]} ${m[2]}` : n ? '+' + n : ''
}

export const conversaciones = (n) => `${n} ${n === 1 ? 'conversación' : 'conversaciones'}`

/* Qué decirle al administrador sobre el saldo real. null = alcanza, no hay nada que avisar. */
export function avisoCobertura(c) {
  if (!c || c.alcanza === true) return null
  if (c.alcanza === false) {
    return `El saldo de Claude (US$ ${c.saldo_usd}) no cubre las ${conversaciones(c.conversaciones_asignadas)} asignadas (cerca de US$ ${c.necesario_usd}) sin tocar los US$ ${c.reserva_usd} reservados para PoolEdge.`
  }
  return c.saldo_usd == null
    ? 'No sé cuánto saldo de Claude queda: anótalo en el WhatsApp de PoolEdge para comprobar si alcanza.'
    : 'Aún no hay suficientes conversaciones medidas para saber si el saldo de Claude alcanza.'
}
