/* Qué motor contesta WhatsApp, según `whatsapp_engine` de GET /api/config. Sigue la misma
   cadena que arma el servidor (api.py::_agents_whatsapp). Los nombres de modelo salen
   siempre de la API; aquí solo se dice dónde corre cada uno. */

const WHERE = { anthropic: 'API de pago', cloud: 'en la nube', local: 'en este servidor' }

// El agente a medida de este negocio tiene su propio motor y la API no lo informa.
const hasOwnEngine = (client) => client === 'losetaschile'

export function whatsappEngine(engine, client) {
  if (hasOwnEngine(client)) return { own: true }
  const modelOf = { anthropic: engine?.anthropic?.model, cloud: engine?.cloud?.model, local: engine?.model }
  const model = modelOf[engine?.primary]
  if (!model) return null
  const { primary, cloud = {} } = engine
  const backups = []
  if (primary !== 'cloud' && cloud.active) backups.push(cloud.model)
  if (primary !== 'local' && cloud.active) backups.push(cloud.backup_model)
  // Con la API de pago adelante, no vuelve a aparecer como respaldo.
  if (primary !== 'anthropic' && engine.fallback_ready) backups.push('la API de pago')
  if (primary !== 'local' && cloud.active && engine.local_backup) backups.push(engine.model)
  return { model, where: WHERE[primary], backups: backups.filter(Boolean) }
}

export function backupText({ backups }) {
  return backups.length ? 'Si no responde, contesta el respaldo: ' + backups.join(', luego ') + '.'
    : 'Sin respaldo: si el motor falla, nadie contesta.'
}
