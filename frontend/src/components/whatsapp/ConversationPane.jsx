import { Fragment, useLayoutEffect, useRef, useState } from 'react'
import { ArrowDown, File, Hand, Image, MessageCircle, Mic, RotateCcw, Video } from 'lucide-react'
import { chatLabel, chatStatus, statusLabels } from './presentation'

const dayFormat = new Intl.DateTimeFormat('es-CL', { dateStyle: 'long' })
const timeFormat = new Intl.DateTimeFormat('es-CL', { hour: '2-digit', minute: '2-digit' })
const receipts = { '-1': 'Error de envío', 0: 'Pendiente', 1: 'Enviado', 2: 'Entregado', 3: 'Leído', 4: 'Reproducido' }
const mediaTypes = {
  image: [Image, 'Imagen'], video: [Video, 'Video'], ptt: [Mic, 'Mensaje de voz'],
  audio: [Mic, 'Audio'], document: [File, 'Documento'], sticker: [Image, 'Sticker'],
}
const senderLabels = { client: 'Cliente', agent: 'Agente', team: 'Equipo', outgoing: 'Saliente' }
const bubbleColors = {
  client: 'rounded-tl-sm bg-[var(--glass-bg-strong)]',
  agent: 'rounded-tr-sm bg-[color-mix(in_srgb,var(--accent)_17%,var(--glass-bg-strong))]',
  team: 'rounded-tr-sm bg-[color-mix(in_srgb,var(--text)_9%,var(--glass-bg-strong))]',
  outgoing: 'rounded-tr-sm bg-[var(--glass-bg)]',
}

function messageDate(seconds) {
  if (!seconds) return null
  const date = new Date(seconds * 1000)
  return Number.isNaN(date.valueOf()) ? null : date
}

function MessageBubble({ message, sender, date }) {
  const outgoing = Boolean(message.fromMe)
  const role = outgoing ? (sender === 'agent' || sender === 'team' ? sender : 'outgoing') : 'client'
  const type = message.type
  const isAttachment = type && type !== 'chat'
  const [Icon, label] = mediaTypes[type] || [File, type === 'archivo' ? 'Archivo' : type]
  const showBody = message.body && (!isAttachment || message.body !== `[${type}]`)
  const receipt = outgoing ? receipts[message.ack] : null
  const author = !outgoing && message.author ? chatLabel({ id: message.author }) : senderLabels[role]

  return (
    <div className={'flex ' + (outgoing ? 'justify-end' : 'justify-start')}>
      <div className={'max-w-[84%] rounded-2xl border border-[var(--glass-border)] px-3.5 py-2.5 ' + bubbleColors[role]}>
        <p className="mb-1 text-[11px] font-bold text-[var(--text-muted)]">{author}</p>
        {isAttachment && <div className="inline-flex items-center gap-2 rounded-[var(--radius-control)] border border-[var(--glass-border)] px-3 py-2 text-sm">
          <Icon size={17} aria-hidden="true" /> {label}
        </div>}
        {showBody && <p className="whitespace-pre-wrap text-sm leading-relaxed [overflow-wrap:anywhere]">{message.body}</p>}
        {!isAttachment && !showBody && <p className="text-sm text-[var(--text-muted)]">Sin texto disponible</p>}
        {(date || receipt) && <div className="mt-1.5 flex justify-end gap-1.5 text-[11px] tabular-nums text-[var(--text-muted)]">
          {date && <time dateTime={date.toISOString()}>{timeFormat.format(date)}</time>}
          {receipt && <span>{receipt}</span>}
        </div>}
      </div>
    </div>
  )
}

function History({ messages, senderById, emptyReason }) {
  const scroller = useRef(null)
  const content = useRef(null)
  const following = useRef(true)
  const [away, setAway] = useState(false)

  useLayoutEffect(() => {
    // Ajustar antes del evento de scroll evita perder el seguimiento entre envíos consecutivos.
    if (following.current) scroller.current.scrollTop = scroller.current.scrollHeight
  }, [messages])

  useLayoutEffect(() => {
    const viewport = scroller.current
    const stickToEnd = () => {
      if (following.current) viewport.scrollTop = viewport.scrollHeight
    }
    stickToEnd()
    const resize = new ResizeObserver(stickToEnd)
    resize.observe(content.current)
    resize.observe(viewport)
    return () => resize.disconnect()
  }, [])

  function followLast() {
    following.current = true
    scroller.current.scrollTop = scroller.current.scrollHeight
    setAway(false)
  }

  let lastDay = ''
  return (
    <div className="relative min-h-0 flex-1">
      <div ref={scroller} tabIndex={0} role="region" aria-label="Historial de mensajes"
        className="focus-ring focus-visible:outline-offset-[-2px] h-full overflow-auto overscroll-contain px-4 xl:px-6"
        onScroll={(event) => {
          const viewport = event.currentTarget
          following.current = viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop < 44
          setAway(!following.current)
        }}>
        <div ref={content} role="log" aria-label="Mensajes" aria-relevant="additions" className="flex min-h-full flex-col gap-3 py-5">
          {messages.length === 0 && <p role="status" className="m-auto text-center text-sm text-[var(--text-muted)]">{emptyReason || 'Este chat todavía no tiene mensajes.'}</p>}
          {messages.map((message) => {
            const date = messageDate(message.timestamp)
            const day = date ? dayFormat.format(date) : ''
            const startsDay = day && day !== lastDay
            lastDay = day
            return <Fragment key={message.id}>
              {startsDay && <div className="my-1 flex items-center gap-3 text-xs font-medium text-[var(--text-muted)]">
                <span className="h-px flex-1 bg-[var(--glass-border)]" />
                <span>{day}</span>
                <span className="h-px flex-1 bg-[var(--glass-border)]" />
              </div>}
              <MessageBubble message={message} sender={senderById?.[message.id]} date={date} />
            </Fragment>
          })}
        </div>
      </div>
      {away && <button type="button" onClick={followLast}
        className="focus-ring glass-strong absolute bottom-3 left-1/2 flex -translate-x-1/2 items-center gap-2 whitespace-nowrap rounded-full px-3 py-2 text-xs font-bold">
        <ArrowDown size={14} aria-hidden="true" /> Ir al último
      </button>}
    </div>
  )
}

export default function ConversationPane({ chat, messages = [], handoff = chat?.handoff, responseMode, attention,
  senderById, onTake, onRelease, actionDisabledReason, emptyReason, children }) {
  if (!chat) return (
    <section aria-label="Conversación" className="flex h-full min-h-0 flex-col items-center justify-center gap-3 p-6 text-center text-[var(--text)]">
      <MessageCircle aria-hidden="true" size={26} strokeWidth={1.5} />
      <h2 className="text-lg font-bold">Elige una conversación</h2>
      <p className="text-sm text-[var(--text-muted)]">{emptyReason || 'Selecciona un chat de la bandeja para ver sus mensajes.'}</p>
    </section>
  )
  const action = handoff ? onRelease : onTake
  const ActionIcon = handoff ? RotateCcw : Hand
  const status = chatStatus({ ...chat, handoff }, responseMode, attention)
  return (
    <section aria-label="Conversación" className="flex h-full min-h-0 min-w-0 flex-col text-[var(--text)]">
      <header className="glass mx-4 mt-3 flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-[var(--radius-panel)] px-4 py-3 xl:mx-6">
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-lg font-bold tracking-tight">{chatLabel(chat)}</h2>
          <p className="text-xs text-[var(--text-muted)]">{statusLabels[status]}</p>
        </div>
        {action && <button type="button" onClick={() => action(chat.id)} disabled={Boolean(actionDisabledReason)}
          className="focus-ring inline-flex shrink-0 items-center gap-2 rounded-[var(--radius-control)] border border-[var(--glass-border)] bg-[var(--glass-bg-strong)] px-3 py-2 text-xs font-bold disabled:text-[var(--text-muted)]">
          <ActionIcon size={14} aria-hidden="true" /> {handoff ? 'Soltar chat' : 'Tomar chat'}
        </button>}
        {actionDisabledReason && <p className="w-full text-xs text-[var(--text-muted)]">{actionDisabledReason}</p>}
      </header>
      <History key={chat.id} messages={messages} senderById={senderById} emptyReason={emptyReason} />
      {children}
    </section>
  )
}
