/* Lógica pura del alta de cliente (pages/Onboarding.jsx): en qué orden van los pasos,
   cuál es el siguiente, cuántos están listos y cómo se resume cada uno en una línea.
   Qué cuenta como «listo» y qué es obligatorio lo decide el backend (/api/onboarding,
   ONBOARDING_CHECKLIST_REQUIRED en config.py); aquí solo se ordena y se presenta. */

// Orden del paso a paso. `clave` = la del checklist del backend. «Reglas» no tiene item
// en el checklist: siempre hay un valor vigente (el default), así que se cuenta como lista
// y se marca opcional — ajustarlas es una mejora, no un requisito para salir.
export const PASOS = [
  { clave: 'ficha', titulo: 'Ficha' },
  { clave: 'catalogo', titulo: 'Catálogo' },
  { clave: 'faq', titulo: 'Preguntas frecuentes' },
  { clave: 'whatsapp_conectado', titulo: 'WhatsApp conectado' },
  { clave: 'grupo_revision', titulo: 'Grupo de revisión' },
  { clave: 'reglas', titulo: 'Reglas del negocio', sinItem: true },
  { clave: 'huecos_abiertos', titulo: 'Probar el agente' },
]

// Las reglas que se ven sin abrir «Más reglas», en este orden. El resto queda plegado.
export const REGLAS_ESENCIALES = ['presupuestos_activos', 'abono_clp', 'despacho_por_comuna', 'despacho_gratis_desde_clp']

const RESUMEN_REGLAS = 'valores por defecto o los que se ajusten aquí'

/* Una frase: primera letra en mayúscula y punto final. El backend manda la acción en
   minúscula y sin punto («sube el catálogo (plantilla de catálogo)»). */
export function instruccion(accion) {
  const t = String(accion ?? '').trim()
  if (!t) return ''
  const frase = t[0].toUpperCase() + t.slice(1)
  return /[.!?]$/.test(frase) ? frase : `${frase}.`
}

/* Pasos en orden, cada uno con su estado: 'ok' | 'falta' (obligatorio pendiente) |
   'opcional' (no obligatorio y pendiente). Un item que el backend no mandó queda como
   obligatorio pendiente si el paso lo exige, para no dar por listo algo que no se vio. */
export function construirPasos(items = []) {
  const porClave = Object.fromEntries((items || []).map((i) => [i.clave, i]))
  return PASOS.map((p, idx) => {
    const item = p.sinItem ? null : porClave[p.clave]
    const ok = p.sinItem ? true : !!item?.ok
    const obligatorio = p.sinItem ? false : item ? !!item.obligatorio : true
    const detalle = p.sinItem ? RESUMEN_REGLAS : (item?.detalle || '')
    return {
      n: idx + 1,
      clave: p.clave,
      titulo: p.titulo,
      ok,
      obligatorio,
      opcional: !obligatorio,
      estado: ok ? 'ok' : obligatorio ? 'falta' : 'opcional',
      detalle,
      accion: ok ? '' : instruccion(item?.accion),
      item,
    }
  })
}

export function conteo(pasos) {
  return { listos: pasos.filter((p) => p.ok).length, total: pasos.length }
}

// El primer paso obligatorio pendiente; null si ya no queda ninguno.
export function siguientePaso(pasos) {
  return pasos.find((p) => p.obligatorio && !p.ok) || null
}

export function listoParaActivar(pasos) {
  return pasos.length > 0 && siguientePaso(pasos) === null
}

/* Qué paso se abre al entrar: el siguiente obligatorio; si no queda ninguno, el primer
   opcional pendiente; si todo está listo, ninguno (null). */
export function pasoInicial(pasos) {
  const p = siguientePaso(pasos) || pasos.find((x) => !x.ok)
  return p ? p.clave : null
}

// Una línea para el paso colapsado: «Catálogo: 42 productos con precio».
export function resumenPaso(paso) {
  return paso.detalle ? `${paso.titulo}: ${paso.detalle}` : paso.titulo
}

/* Reparte las reglas que manda /api/onboarding/reglas entre las esenciales (en el orden de
   REGLAS_ESENCIALES) y el resto (en el orden del backend). */
export function separarReglas(reglas = []) {
  const lista = reglas || []
  const esenciales = REGLAS_ESENCIALES.map((n) => lista.find((r) => r.nombre === n)).filter(Boolean)
  const mas = lista.filter((r) => !REGLAS_ESENCIALES.includes(r.nombre))
  return { esenciales, mas }
}
