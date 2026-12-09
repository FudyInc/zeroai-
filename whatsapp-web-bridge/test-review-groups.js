'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const { configuredReviewGroupIds } = require('./review-groups')

test('the list and all per-client groups are combined without duplicates', () => {
  const ids = configuredReviewGroupIds({
    WHATSAPP_WEB_REVIEW_GROUP_IDS: ' 10000001@g.us, ,10000002@g.us ',
    LOSETASCHILE_REVIEW_GROUP_ID: '10000003@g.us',
    ACME_REVIEW_GROUP_ID: ' 10000002@g.us ',
    OTRO_REVIEW_GROUP_ID: '10000004@g.us',
  })
  assert.deepEqual(ids, new Set(['10000001@g.us', '10000002@g.us', '10000003@g.us', '10000004@g.us']))
})

test('per-client groups work without the optional list', () => {
  assert.deepEqual(configuredReviewGroupIds({ ACME_REVIEW_GROUP_ID: '10000001@g.us' }), new Set(['10000001@g.us']))
})

test('empty values and unrelated variables add no groups', () => {
  assert.deepEqual(configuredReviewGroupIds({
    WHATSAPP_WEB_REVIEW_GROUP_IDS: ',  ,',
    ACME_REVIEW_GROUP_ID: ' ',
    ACME_REVIEW_GROUP_ID_OLD: '10000001@g.us',
  }), new Set())
})
