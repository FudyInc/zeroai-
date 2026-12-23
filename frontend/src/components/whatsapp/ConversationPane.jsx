import { Fragment, useLayoutEffect, useRef, useState } from 'react'
import { AlertCircle, ArrowDown, Check, CheckCheck, Clock3, File, Hand, Image, MessageCircle, Mic, RotateCcw, Video } from 'lucide-react'
import { chatLabel, chatStatus, statusLabels } from './presentation'
import { Avatar } from './ChatList'
import ChatPhoto from './ChatPhoto'
import { photoLabel } from './chat-photo'
import { chatPhone, dayLabel, receipt, startsGroup } from './web-style'

const timeFormat = new Intl.DateTimeFormat('es-CL', { hour: '2-digit', minute: '2-digit', hour12: false })
const mediaTypes = {
  image: [Image, 'Foto'], video: [Video, 'Video'], ptt: [Mic, 'Mensaje de voz'],
  audio: [Mic, 'Audio'], document: [File, 'Documento'], sticker: [Image, 'Sticker'],
}
// Quién envió un saliente solo se sabe si el dato llega (senderById). El puente
// hoy no lo manda: sin dato no se etiqueta, en vez de adivinar.
const senderLabels = { agent: 'Agente', team: 'Tú' }
const receiptIcons = { error: AlertCircle, pending: Clock3, sent: Check, delivered: CheckCheck, read: CheckCheck }

// Estado del agente en el encabezado, con su color.
const STATUS_STYLE = {
  agent: 'bg-[color-mix(in_srgb,var(--wa-green)_18%,transparent)] text-(--wa-green-text)',
  paused: 'bg-amber-100 text-amber-900 dark:bg-amber-500/20 dark:text-amber-900',
  attention: 'bg-rose-100 text-rose-800 dark:bg-rose-500/20 dark:text-rose-700',
  manual: 'bg-(--wa-active) text-(--text-muted)',
  unknown: 'bg-(--wa-active) text-(--text-muted)',
}
const STATUS_TEXT = { ...statusLabels, paused: 'Derivado al equipo · agente en pausa' }

function messageDate(seconds) {
  if (!seconds) return null
  const date = new Date(seconds * 1000)
  return Number.isNaN(date.valueOf()) ? null : date
}

// Colita de la burbuja (forma de WhatsApp Web), del mismo color que la burbuja.
function Tail({ outgoing }) {
  return <svg aria-hidden="true" viewBox="0 0 8 13" width="8" height="13"
    className={'absolute top-0 ' + (outgoing ? '-right-2 text-(--wa-bubble-out)' : '-left-2 -scale-x-100 text-(--wa-bubble-in)')}>
    <path fill="currentColor" d="M5.188 1H0v11.193l6.467-8.625C7.526 2.156 6.958 1 5.188 1z" />
  </svg>
}

function MessageBubble({ message, sender, date, first, loadPhoto }) {
  const outgoing = Boolean(message.fromMe)
  const type = message.type
  const isAttachment = type && type !== 'chat'
  const [Icon, label] = mediaTypes[type] || [File, type === 'archivo' ? 'Archivo' : type === 'revoked' ? 'Se eliminó este mensaje' : type]
  const showBody = message.body && (!isAttachment || message.body !== `[${type}]`)
  const status = outgoing ? receipt(message.ack) : null
  const StatusIcon = status && receiptIcons[status.kind]
  // Nombre arriba solo al inicio de un grupo: autor en chats grupales, o quién
  // envió el saliente si el dato existe.
  const name = !first ? null : outgoing ? senderLabels[sender] : message.author ? chatLabel({ id: message.author }) : null

  return (
    <div className={'flex ' + (outgoing ? 'justify-end' : 'justify-start') + (first ? ' mt-2' : '')}>
      <div className={'relative max-w-[65%] rounded-lg px-2.5 pt-1.5 pb-2 text-(--wa-bubble-text) shadow-(--wa-shadow) ' +
        (outgoing ? 'bg-(--wa-bubble-out) ' : 'bg-(--wa-bubble-in) ') +
        (first ? (outgoing ? 'rounded-tr-none' : 'rounded-tl-none') : '')}>
        {first && <Tail outgoing={outgoing} />}
        {name && <p className={'mb-0.5 text-[12.5px] font-medium ' + (outgoing ? 'text-(--wa-meta-out)' : 'text-(--wa-meta)')}>{name}</p>}
        {type === 'image' && loadPhoto
          ? <ChatPhoto messageId={message.id} load={loadPhoto} label={photoLabel(outgoing, date && timeFormat.format(date))} />
          : isAttachment && <div className="mb-1 inline-flex items-center gap-2 text-sm text-(--wa-meta)">
              <Icon size={17} aria-hidden="true" /> {label}
            </div>}
        {(showBody || !isAttachment) && <p className="whitespace-pre-wrap text-[14.2px] leading-[19px] [overflow-wrap:anywhere]">
          {showBody ? message.body : <span className="text-(--wa-meta) italic">Sin texto disponible</span>}
          {/* Hueco para que la hora no pise la última línea, como en WhatsApp. */}
          {(date || status) && <span aria-hidden="true" className={'inline-block ' + (outgoing ? 'w-[68px]' : 'w-[46px]')} />}
        </p>}
        {isAttachment && !showBody && (date || status) && <span aria-hidden="true" className="block h-3" />}
        {(date || status) && <span className={'absolute right-2 bottom-1 flex items-center gap-1 text-[11px] leading-none tabular-nums ' + (outgoing ? 'text-(--wa-meta-out)' : 'text-(--wa-meta)')}>
          {date && <time dateTime={date.toISOString()}>{timeFormat.format(date)}</time>}
          {status && <span title={status.label} className={status.kind === 'read' ? 'text-(--wa-tick-read)' : status.kind === 'error' ? 'text-rose-600' : ''}>
            <StatusIcon size={15} aria-hidden="true" /><span className="sr-only">{status.label}</span>
          </span>}
        </span>}
      </div>
    </div>
  )
}

function History({ messages, senderById, emptyReason, loadPhoto }) {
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
    <div className="relative min-h-0 flex-1 bg-(--wa-wallpaper)">
      <div ref={scroller} tabIndex={0} role="region" aria-label="Historial de mensajes"
        className="focus-ring focus-visible:outline-offset-[-2px] h-full overflow-auto overscroll-contain px-[6%]"
        onScroll={(event) => {
          const viewport = event.currentTarget
          following.current = viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop < 44
          setAway(!following.current)
        }}>
        <div ref={content} role="log" aria-label="Mensajes" aria-relevant="additions" className="flex min-h-full flex-col gap-0.5 py-4">
          {messages.length === 0 && <p role="status" className="m-auto rounded-lg bg-(--wa-day) px-4 py-2 text-center text-sm text-(--wa-meta) shadow-(--wa-shadow)">{emptyReason || 'Este chat todavía no tiene mensajes.'}</p>}
          {messages.map((message, index) => {
            const date = messageDate(message.timestamp)
            const day = date ? dayLabel(date) : ''
            const startsDay = day && day !== lastDay
            if (day) lastDay = day   // un mensaje sin fecha no reinicia el separador
            return <Fragment key={message.id}>
              {startsDay && <div className="my-2 flex justify-center">
                <span className="rounded-lg bg-(--wa-day) px-3 py-1.5 text-xs text-(--wa-meta) shadow-(--wa-shadow)">{day}</span>
              </div>}
              <MessageBubble message={message} sender={senderById?.[message.id]} date={date} loadPhoto={loadPhoto}
                first={startsDay || startsGroup(message, messages[index - 1])} />
            </Fragment>
          })}
        </div>
      </div>
      {away && <button type="button" onClick={followLast} aria-label="Ir al último mensaje"
        className="focus-ring absolute right-5 bottom-4 grid size-10 place-items-center rounded-full bg-(--wa-day) text-(--wa-meta) shadow-(--glass-shadow)">
        <ArrowDown size={18} aria-hidden="true" />
      </button>}
    </div>
  )
}

export default function ConversationPane({ chat, messages = [], handoff = chat?.handoff, responseMode, attention,
  senderById, loadPhoto, onTake, onRelease, actionDisabledReason, emptyReason, children }) {
  if (!chat) return (
    <section aria-label="Conversación" className="flex h-full min-h-0 flex-col items-center justify-center gap-3 border-b-[6px] border-(--wa-send) bg-(--wa-bar) p-6 text-center text-[var(--text)]">
      <MessageCircle aria-hidden="true" size={40} strokeWidth={1.3} className="text-(--wa-meta)" />
      <h2 className="text-2xl font-light">Elige una conversación</h2>
      <p className="max-w-sm text-sm text-(--wa-meta)">{emptyReason || 'Selecciona un chat de la lista para ver sus mensajes y responder.'}</p>
    </section>
  )
  const action = handoff ? onRelease : onTake
  const ActionIcon = handoff ? RotateCcw : Hand
  const status = chatStatus({ ...chat, handoff }, responseMode, attention)
  const name = chatLabel(chat)
  const phone = chatPhone(chat.id)
  return (
    <section aria-label="Conversación" className="flex h-full min-h-0 min-w-0 flex-col text-[var(--text)]">
      <header className="flex min-h-[60px] shrink-0 flex-wrap items-center gap-x-3 gap-y-1 bg-(--wa-bar) px-4 py-2">
        <Avatar label={name} group={chat.isGroup || String(chat.id).endsWith('@g.us')} size={40} />
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-base leading-tight">{name}</h2>
          <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px] text-(--wa-meta)">
            {phone && phone !== name && <span className="tabular-nums">{phone}</span>}
            <span className={'inline-flex rounded-full px-2 py-px text-[11.5px] font-medium ' + STATUS_STYLE[status]}>{STATUS_TEXT[status]}</span>
          </p>
        </div>
        {action && <button type="button" onClick={() => action(chat.id)} disabled={Boolean(actionDisabledReason)}
          className="focus-ring inline-flex shrink-0 items-center gap-2 rounded-full border border-(--wa-divider) bg-(--wa-panel) px-3.5 py-1.5 text-[13px] font-medium hover:bg-(--wa-hover) disabled:text-(--wa-meta)">
          <ActionIcon size={14} aria-hidden="true" /> {!handoff ? 'Tomar chat' : responseMode === 'manual' ? 'Cerrar derivación' : 'Devolver al agente'}
        </button>}
        {actionDisabledReason && <p className="w-full text-xs text-(--wa-meta)">{actionDisabledReason}</p>}
      </header>
      <History key={chat.id} messages={messages} senderById={senderById} loadPhoto={loadPhoto} emptyReason={emptyReason} />
      {children}
    </section>
  )
}
