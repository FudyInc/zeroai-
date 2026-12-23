import { useState } from 'react'
import ThemeToggle from '../ThemeToggle'
import WhatsAppShell from './WhatsAppShell'
import ChatList from './ChatList'
import ConversationPane from './ConversationPane'
import CustomerPanel from './CustomerPanel'
import Composer from './Composer'

// Datos sintéticos exclusivos de preview.html. Todas las acciones viven en memoria.
const now = Math.floor(Date.now() / 1000)
const lastTexts = [
  'Perfecto, muchas gracias por la ayuda.',
  '¿Podrían revisar el detalle del pedido?',
  'Les comparto las medidas por aquí.',
  'Quisiera consultar por el despacho.',
  '¿Tienen el presupuesto actualizado?',
]
const initialChats = Array.from({ length: 360 }, (_, i) => ({
  id: i % 3 === 2 ? String(10000000 + i) + '@lid' : '5690000' + String(1000 + i).padStart(4, '0') + '@c.us',
  name: i % 7 === 3 ? '' : 'Cliente de prueba ' + (i + 1),
  timestamp: now - 60 - i * 420, lastMessage: lastTexts[i % lastTexts.length],
  isGroup: false, lastFromMe: false, unreadCount: i % 4 === 1 ? 2 : 0,
  handoff: i % 5 === 0 ? { reason: 'El equipo tomó el chat', at: new Date(now * 1000).toISOString() } : null,
}))
const first = initialChats[0]
const cases = [{ chat_id: initialChats[1].id, estado: 'abierta', pregunta: lastTexts[1], tipo: 'pedido', clave: 'pedido-prueba' }]
const firstMessages = [
  [false, 'chat', 'Hola, ¿me pueden preparar un presupuesto con las medidas que envié?', -86400],
  [true, 'chat', 'Sí. ¿Me compartes también una imagen de referencia?', -86100],
  [false, 'image', '[image]', -3600],
  [true, 'image', 'Así quedaría con ese color.', -3000],
  [false, 'image', '[image]', -2400],
  [true, 'chat', 'Ya revisamos la imagen. Te dejé el detalle de los productos en el presupuesto.', -1800],
  [true, 'chat', 'Quedo atento a cualquier duda.', -1700],
  [false, 'chat', '¿El despacho llega mañana?', -120],
  [false, 'chat', lastTexts[0], -60],
].map(([fromMe, type, body, offset], i) => ({
  id: 'prueba-' + i, fromMe, type, body, timestamp: now + offset, author: null, ack: fromMe ? (offset > -2000 ? 2 : 3) : null,
}))
// Fotos simuladas: dibujadas en un canvas, sin red. La última falla una vez y
// carga al reintentar, para revisar también el estado de error.
let failures = 0
async function loadPhoto(messageId) {
  await new Promise(resolve => setTimeout(resolve, 600))
  if (messageId === 'prueba-4' && failures++ < 1) throw Object.assign(new Error('WhatsApp está sin conexión.'), { status: 503 })
  const canvas = Object.assign(document.createElement('canvas'), messageId === 'prueba-3' ? { width: 700, height: 1000 } : { width: 1200, height: 800 })
  const paint = canvas.getContext('2d')
  for (let x = 0; x < canvas.width; x += 100) for (let y = 0; y < canvas.height; y += 100) {
    paint.fillStyle = (x + y) % 200 ? '#8fb8a8' : '#d8cdb0'
    paint.fillRect(x, y, 100, 100)
  }
  return new Promise(resolve => canvas.toBlob(resolve, 'image/png'))
}
const demoQuote = { currency: 'CLP', lines: [{ id: 'muestra', name: 'Muestra de prueba', qty: 2, subtotal: 16000 }],
  subtotal: 16000, iva: 3040, total: 19040, shipping_pending: false }
const basicHistory = chat => [{ id: 'inicio-' + chat.id, fromMe: false, type: 'chat', body: chat.lastMessage, timestamp: chat.timestamp, author: null, ack: null }]

export default function Preview() {
  const [chats, setChats] = useState(initialChats)
  const [selected, setSelected] = useState(first.id)
  const [histories, setHistories] = useState({ [first.id]: firstMessages })
  const [senders, setSenders] = useState({ 'prueba-1': 'agent', 'prueba-3': 'team', 'prueba-5': 'team' })
  const [draft, setDraft] = useState('')
  const chat = chats.find(row => row.id === selected)
  const messages = histories[selected] || basicHistory(chat)
  const order = cases.find(item => item.chat_id === selected)
  function updateChat(id, patch) {
    setChats(rows => rows.map(row => row.id === id ? { ...row, ...patch } : row))
  }
  function select(id) {
    setSelected(id)
    setDraft('')
    updateChat(id, { unreadCount: 0 })
  }
  function send(body) {
    const id = crypto.randomUUID()
    const timestamp = Math.floor(Date.now() / 1000)
    setHistories({ ...histories, [selected]: [...messages, { id, fromMe: true, type: 'chat', body, timestamp, ack: 1, author: null }] })
    setSenders({ ...senders, [id]: 'team' })
    updateChat(selected, { lastMessage: body, timestamp, lastFromMe: true,
      handoff: { reason: 'El equipo respondió', at: new Date().toISOString() } })
    setDraft('')
  }

  return <main data-whatsapp className="flex h-dvh min-h-0 flex-col gap-4 p-5 text-[var(--text)] [background:var(--surface)]">
    <header className="flex items-center justify-between px-1">
      <h1 className="text-2xl font-bold tracking-tight">WhatsApp <span className="ml-2 text-sm font-medium tracking-normal text-[var(--text-muted)]">Vista de desarrollo</span></h1>
      <ThemeToggle className="focus-ring" />
    </header>
    <WhatsAppShell inbox={<ChatList chats={chats} selectedId={selected} onSelect={select} responseMode="automatic" attentionItems={cases} />}
      conversation={<ConversationPane chat={chat} messages={messages} senderById={senders} loadPhoto={loadPhoto} attention={Boolean(order)} responseMode="automatic"
        onTake={id => updateChat(id, { handoff: { reason: 'El equipo tomó el chat', at: new Date().toISOString() } })}
        onRelease={id => updateChat(id, { handoff: null })}>
        <Composer value={draft} onChange={setDraft} onSend={send} />
      </ConversationPane>}
      customer={<CustomerPanel chat={chat} order={order} lead={selected === first.id ? { company: 'Empresa de prueba', stage: 'replied' } : null}
        quote={selected === first.id ? demoQuote : null} notes={selected === first.id ? 'La imagen de referencia está en la conversación.' : ''} />} />
  </main>
}
