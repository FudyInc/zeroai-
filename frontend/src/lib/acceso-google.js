// Reglas del acceso con Google, sin React ni red (se prueban con node --test).

export const GOOGLE_CAIDO = 'El acceso con Google no está disponible en este momento. Entra con tu usuario y contraseña.'

export const GOOGLE_SIN_VINCULO = 'Esta cuenta de Google todavía no tiene acceso. Entra con tu usuario y contraseña, o pide que la vinculen.'

// Camino de siempre (OAuth vía Supabase), pero sin redirigir a un servicio caído.
export async function entrarConSupabase(disponible, redirigir) {
  if (!(await disponible())) throw new Error(GOOGLE_CAIDO)
  const { error } = (await redirigir()) || {}
  if (error) throw error
}

// Google directo primero. 403 = cuenta real sin vínculo local: puede ser alguien del
// equipo con su rol en Supabase, así que sigue por el camino de siempre.
export async function entrarConGoogle(credential, { directo, supabase }) {
  try {
    await directo(credential)
    return 'directo'
  } catch (e) {
    if (e.status !== 403) throw e
    try { await supabase() } catch { throw new Error(GOOGLE_SIN_VINCULO) }
    return 'supabase'
  }
}
