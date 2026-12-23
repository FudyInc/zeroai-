/* Pestañas de la página WhatsApp: cuáles existen y cuál se abre. Lógica pura,
   sin React, para poder probarla con node --test. */

export const WA_TABS = ['bandeja', 'atencion', 'agente', 'probar']

// Atención solo existe para los clientes con cola de atención; el resto de las
// pestañas siempre está (la bandeja explica por qué está vacía si no hay canal).
export function availableTabs({ showQueue }) {
  return WA_TABS.filter((t) => t !== 'atencion' || showQueue)
}

// ?tab= manda si es válida para este cliente; si no, Bandeja con el canal web
// conectado y Agente en cualquier otro caso.
export function resolveTab(param, { showQueue, inboxReady }) {
  if (param && availableTabs({ showQueue }).includes(param)) return param
  return inboxReady ? 'bandeja' : 'agente'
}

// Ficha, reglas y número son obligatorios; precios es opcional y no cuenta para
// decidir si la franja de preparación se muestra abierta.
export function readinessChips(data) {
  return [
    { key: 'knowledge', label: 'Ficha', done: !!data?.knowledge, required: true, action: 'Escribir ficha' },
    { key: 'rules', label: 'Reglas', done: !!data?.response_rules, required: true, action: 'Definir reglas' },
    { key: 'number', label: 'Número', done: !!data?.number_bound, required: true, action: 'Vincular número' },
    { key: 'pricing', label: 'Precios', done: (data?.pricing_items || 0) > 0, required: false, action: 'Cargar precios' },
  ]
}

export function readinessMissing(data) {
  return readinessChips(data).some((c) => c.required && !c.done)
}

// Casos abiertos de la cola de atención —los mismos que lista AttentionCard—,
// o null si aún no hay dato.
export function openAttentionCount(data) {
  if (!data) return null
  if (Array.isArray(data.items)) return data.items.filter((i) => i.estado === 'abierta').length
  return typeof data.open === 'number' ? data.open : null
}

// Sin modo guardado, el servidor responde en automático (zero/orchestrator.py). Aquí se
// muestra y se guarda igual: el POST, si no recibe modo, lo dejaría en manual.
export const effectiveResponseMode = (profile) => profile?.response_mode || 'automatic'
