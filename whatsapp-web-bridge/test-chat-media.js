'use strict'
const assert = require('node:assert/strict')
const { readChatPhoto, servePhoto } = require('./chat-media')

const A = '100000001@lid'
const B = '100000002@lid'
const JPEG = Uint8Array.from([0xff, 0xd8, 0xff, 1, 2, 3])
const limits = { maxBytes: 100, timeoutMs: 1000 }

async function main() {
  let downloads = 0
  let deliver = async () => JPEG.buffer
  const photo = (chatId, key, extra = {}) => ({
    id: { _serialized: `false_${chatId}_${key}`, remote: { _serialized: chatId }, fromMe: false },
    type: 'image', size: 6, directPath: '/ruta', mediaKey: 'llave', mediaData: { mediaStage: 'RESOLVED' }, ...extra,
  })
  const inChat = { [A]: [photo(A, 'AAA')], [B]: [photo(B, 'BBB')] }
  const stored = [] // en la base de WhatsApp, pero no cargados en el chat
  let byId = async ids => ({ messages: stored.filter(m => ids.includes(m.id._serialized)) })
  global.window = {
    WWebJS: { arrayBufferToBase64Async: async bytes => Buffer.from(bytes).toString('base64') },
    require(name) {
      if (name === 'WAWebCollections') return {
        Chat: { getModelsArray: () => Object.keys(inChat).map(id => ({
          id: { _serialized: id }, msgs: { getModelsArray: () => inChat[id] } })) },
        Msg: { getMessagesById: ids => byId(ids) },
      }
      if (name === 'WAWebDownloadManager') return { downloadManager: {
        downloadAndMaybeDecrypt: opts => { downloads += 1; return deliver(opts) } } }
      throw Error(name)
    },
  }
  const page = { evaluate: (fn, arg) => fn(arg) }
  const read = (chat, key, opts = limits) => readChatPhoto(page, chat, key, opts)
  const status = async (...args) => (await read(...args)).status

  const ok = await read(A, `false_${A}_AAA`)
  assert.equal(ok.status, 200)
  assert.deepEqual([...ok.data], [...JPEG])

  // Aislamiento: el id de otro chat no sirve, esté o no cargado.
  downloads = 0
  assert.equal(await status(A, `false_${B}_BBB`), 404)
  stored.push(photo(B, 'OLDB'), photo(A, 'OLDA'))
  assert.equal(await status(A, `false_${B}_OLDB`), 404)
  // WhatsApp respondiendo con otro mensaje tampoco se acepta.
  const normal = byId
  byId = async () => ({ messages: [photo(B, 'BBB'), photo(A, 'OTRO')] })
  assert.equal(await status(A, `false_${B}_BBB`), 404)
  assert.equal(await status(A, `false_${A}_NOESTA`), 404)
  byId = normal
  assert.equal(await status('100000009@lid', `false_${A}_AAA`), 404)
  assert.equal(downloads, 0)
  assert.equal(await status(A, `false_${A}_OLDA`), 200)

  // Un mensaje cuyo id es texto o viene sin _serialized también se encuentra.
  inChat[A].push(photo(A, 'x', { id: `true_${A}_TXT` }))
  inChat[A].push(photo(A, 'x', { id: { fromMe: true, remote: { user: '100000001', server: 'lid' }, id: 'RAW' } }))
  assert.equal(await status(A, `true_${A}_TXT`), 200)
  assert.equal(await status(A, `true_${A}_RAW`), 200)

  // Solo fotos, y el tope se aplica antes de descargar cuando se conoce el tamaño.
  downloads = 0
  for (const type of ['video', 'document', 'sticker', 'ptt', 'chat']) {
    inChat[A] = [photo(A, 'T', { type })]
    assert.equal(await status(A, `false_${A}_T`), 415, type)
  }
  inChat[A] = [photo(A, 'BIG', { size: 101 })]
  assert.equal(await status(A, `false_${A}_BIG`), 413)
  assert.equal(downloads, 0)
  inChat[A] = [photo(A, 'NOSIZE', { size: undefined })]
  assert.equal(await status(A, `false_${A}_NOSIZE`, { ...limits, maxBytes: 5 }), 413)

  // Borrada para todos, o sin los datos para descargarla: no está, no es "otro tipo".
  inChat[A] = [photo(A, 'REV', { type: 'revoked' }), photo(A, 'SIN', { mediaKey: undefined })]
  assert.equal(await status(A, `false_${A}_REV`), 404)
  assert.equal(await status(A, `false_${A}_SIN`), 404)

  // Foto que WhatsApp ya no entrega: 404 con texto claro.
  inChat[A] = [photo(A, 'OLD', { mediaData: { mediaStage: 'REUPLOADING' } })]
  const gone = await read(A, `false_${A}_OLD`)
  assert.equal(gone.status, 404)
  assert.match(gone.error, /ya no está disponible/)
  const failing = { mediaStage: 'INIT' }
  inChat[A] = [photo(A, 'OLD', { mediaData: failing, downloadMedia: async () => {
    failing.mediaStage = 'ERROR_MISSING'; throw Error('expirada') } })]
  assert.equal(await status(A, `false_${A}_OLD`), 404)
  inChat[A] = [photo(A, 'OLD')]
  deliver = async () => { throw Object.assign(Error('no está'), { status: 404 }) }
  assert.equal(await status(A, `false_${A}_OLD`), 404)
  deliver = async () => new ArrayBuffer(0)
  assert.equal(await status(A, `false_${A}_OLD`), 404)
  byId = async () => { throw Error('id desconocido') }
  assert.equal(await status(A, `false_${A}_RARO`), 404)
  // Una falla desconocida no se disfraza de foto borrada.
  deliver = async () => { throw Error('falla interna') }
  await assert.rejects(read(A, `false_${A}_OLD`), /falla interna/)

  // Descarga colgada: se corta y se aborta.
  let signal
  deliver = opts => { signal = opts.signal; return new Promise(() => {}) }
  assert.equal(await status(A, `false_${A}_OLD`, { ...limits, timeoutMs: 20 }), 504)
  assert.equal(signal.aborted, true)

  // Si la página ni responde, el puente corta igual.
  const frozen = { evaluate: () => new Promise(() => {}) }
  assert.equal((await readChatPhoto(frozen, A, `false_${A}_OLD`,
    { maxBytes: 10, timeoutMs: 10, graceMs: 10 })).status, 504)

  // Reintentar una descarga colgada no lanza otra en el navegador.
  let started = 0
  let finish
  const slow = { mediaStage: 'INIT' }
  inChat[A] = [photo(A, 'SLOW', { mediaData: slow, downloadMedia: () => {
    started += 1; return new Promise(resolve => { finish = resolve }) } })]
  deliver = async () => JPEG.buffer
  assert.equal(await status(A, `false_${A}_SLOW`, { ...limits, timeoutMs: 10 }), 504)
  const retry = status(A, `false_${A}_SLOW`)
  slow.mediaStage = 'RESOLVED'
  finish()
  assert.equal(await retry, 200)
  assert.equal(started, 1)
  assert.equal(window.__zeroPhotoDownloads.size, 0)

  // La ruta HTTP: nombres de los parámetros, chat codificado y cabeceras.
  const serve = async (target, query) => {
    const out = {}
    await servePhoto(target, encodeURIComponent(A), new URLSearchParams(query), {
      writeHead: (code, headers) => Object.assign(out, { code, headers }), end: data => { out.data = data } })
    return out
  }
  inChat[A] = [photo(A, 'AAA')]
  const query = { message_id: `false_${A}_AAA`, max_bytes: '100', timeout_ms: '1000' }
  const served = await serve(page, query)
  assert.equal(served.code, 200)
  assert.deepEqual([...served.data], [...JPEG])
  assert.equal(served.headers['Content-Length'], 6)
  assert.equal(served.headers['Content-Type'], 'application/octet-stream')
  assert.equal((await serve(page, { ...query, max_bytes: '3' })).code, 413)
  const missing = await serve(page, { ...query, message_id: `false_${B}_BBB` })
  assert.equal(missing.code, 404)
  assert.match(JSON.parse(missing.data).error, /ya no está disponible/)
  assert.equal((await serve(page, { message_id: query.message_id })).code, 400)
  const logged = console.error
  console.error = () => {}
  assert.equal((await serve({ evaluate: async () => { throw Error('caída') } }, query)).code, 502)
  console.error = logged

  for (const [chat, id] of [['../x', `false_${A}_AAA`], [A, ''], [A, 'x'], [A, null],
                            [A, `false_${A}_${'A'.repeat(300)}`]]) {
    assert.equal(await status(chat, id), 400)
  }
  assert.equal(await status(A, `false_${A}_AAA`, { maxBytes: NaN, timeoutMs: 10 }), 400)
  delete global.window
}
main().catch(error => { console.error(error); process.exitCode = 1 })
