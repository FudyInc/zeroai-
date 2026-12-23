'use strict'

// Un mismo contacto tiene dos ids en WhatsApp Web: su teléfono (@c.us) y uno
// interno (@lid). Se puede enviar a uno y que el mensaje quede registrado en el
// otro: comparar solo contra el id pedido da por fallido un envío que sí llegó.
// `lookup` es client.getContactLidAndPhone. Si falla o tarda, queda el id pedido:
// resolver el alias nunca puede impedir el envío.
const DIRECT = /^\d{8,20}@(c\.us|lid)$/

async function chatAliases(chatId, lookup, timeoutMs = 3000) {
  const ids = new Set([chatId])
  if (!DIRECT.test(chatId)) return ids
  let timer
  try {
    const matches = await Promise.race([
      lookup(chatId),
      new Promise(resolve => { timer = setTimeout(() => resolve(null), timeoutMs) }),
    ])
    for (const id of [matches?.[0]?.lid, matches?.[0]?.pn]) {
      if (typeof id === 'string' && DIRECT.test(id)) ids.add(id)
    }
  } catch (_) { /* queda el id pedido */ } finally { clearTimeout(timer) }
  return ids
}

module.exports = { chatAliases }
