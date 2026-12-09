'use strict'

function configuredReviewGroupIds(env) {
  const ids = new Set()
  for (const [name, value] of Object.entries(env)) {
    if (name !== 'WHATSAPP_WEB_REVIEW_GROUP_IDS' && !name.endsWith('_REVIEW_GROUP_ID')) continue
    for (const item of value.split(',')) {
      const id = item.trim()
      if (id) ids.add(id)
    }
  }
  return ids
}

module.exports = { configuredReviewGroupIds }
