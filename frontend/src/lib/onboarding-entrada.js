/* Lógica pura de la entrada única del alta (components/onboarding/EntradaUnica.jsx). Qué es
   cada hoja, qué se pregunta y si se puede aplicar lo decide el backend
   (zero/onboarding_entrada.py); aquí solo se pone en palabras y se ordena. */

export const TIPOS = [
  { clave: 'catalogo', nombre: 'Catálogo', uno: 'producto', varios: 'productos' },
  { clave: 'faq', nombre: 'Preguntas frecuentes', uno: 'pregunta', varios: 'preguntas' },
  { clave: 'negocio', nombre: 'Datos del negocio', uno: 'dato', varios: 'datos' },
]

export function leerBase64(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onload = () => resolve(String(r.result).split(',')[1] || '')
    r.onerror = () => reject(new Error('no se pudo leer el archivo'))
    r.readAsDataURL(file)
  })
}

export const contar = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`

/* Suma archivos a los ya elegidos; uno con el mismo nombre reemplaza al anterior (la persona
   corrigió la planilla y la soltó de nuevo). */
export function sumarArchivos(actuales, nuevos) {
  const nombres = new Set(nuevos.map((f) => f.name))
  return [...actuales.filter((f) => !nombres.has(f.name)), ...nuevos]
}

// Qué dice una hoja en una línea: «Catálogo · 42 filas», o por qué no se usó.
export function resumenHoja(hoja) {
  if (hoja.motivo) return `No se usó: ${hoja.motivo}`
  if (hoja.kind === 'texto') return `Texto · ${contar(hoja.filas, 'línea', 'líneas')} con información`
  const filas = contar(hoja.filas, 'fila', 'filas')
  const tipo = TIPOS.find((t) => t.clave === hoja.kind)
  return tipo ? `${tipo.nombre} · ${filas}` : `Falta que me digas qué es · ${filas}`
}

// «1 entra nuevo · 3 cambian · 2 se quitan». Vacío si no llegó nada de ese tipo.
export function resumenCambios(e) {
  if (!e || !e.recibidas) return ''
  return [
    e.nuevas && contar(e.nuevas, 'entra nuevo', 'entran nuevos'),
    e.cambian && contar(e.cambian, 'cambia', 'cambian'),
    e.sin_cambio && contar(e.sin_cambio, 'sigue igual', 'siguen igual'),
    e.se_quitan && contar(e.se_quitan, 'se quita', 'se quitan'),
  ].filter(Boolean).join(' · ')
}

// Por qué el botón de confirmar está apagado; '' si se puede confirmar.
export function motivoBloqueo(r) {
  if (!r || r.puede_aplicar) return ''
  if (r.pendientes) return `Responde ${contar(r.pendientes, 'pregunta', 'preguntas')} para continuar.`
  const algo = TIPOS.some((t) => r.entendido?.[t.clave]?.recibidas)
  return algo ? 'El agente ya tiene exactamente esto: no hay nada que cambiar.' : 'No encontré información que cargar.'
}

/* Productos con precio en duda que siguen sin responder: con dos o más se ofrece dejarlos
   fuera de una vez. */
export function preciosPorOmitir(preguntas = []) {
  const ids = preguntas.filter((p) => p.admite_precio && !p.respuesta).map((p) => p.id)
  return ids.length > 1 ? ids : []
}

// Pendientes primero; dentro de cada grupo, el orden del backend.
export function ordenarPreguntas(preguntas = []) {
  return [...preguntas.filter((p) => !p.respuesta), ...preguntas.filter((p) => p.respuesta)]
}
