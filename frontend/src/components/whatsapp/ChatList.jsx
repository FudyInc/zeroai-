import { useCallback, useId, useMemo, useRef, useState } from 'react'
import { defaultRangeExtractor, useVirtualizer } from '@tanstack/react-virtual'
import { CircleAlert, CircleHelp, Hand, Search, UserRound, UsersRound } from 'lucide-react'
import { openAttentionCases } from '../../lib/whatsapp-attention'
import { chatLabel, chatStatus, statusLabels } from './presentation'
import { initials, listTime, previewText } from './web-style'

const FILTERS = [['all', 'Todos'], ['agent', 'Agente'], ['paused', 'En pausa'], ['attention', 'Atención']]
/* Marca del chat en la fila. El agente activo es el caso normal y no lleva marca,
   como un chat cualquiera en WhatsApp; lo que pide a una persona sí se ve. */
const MARKS = {
  attention: { label: 'Atención', title: 'Requiere atención de una persona', icon: CircleAlert, className: 'bg-rose-100 text-rose-800 dark:bg-rose-500/20 dark:text-rose-200' },
  paused: { label: 'Derivado', title: 'Derivado al equipo: el agente está en pausa en este chat', icon: Hand, className: 'bg-amber-100 text-amber-900 dark:bg-amber-500/20 dark:text-amber-100' },
  unknown: { label: 'Sin confirmar', title: 'Estado del agente sin confirmar', icon: CircleHelp, className: 'bg-(--wa-active) text-(--text-muted)' },
  manual: { label: 'Manual', title: 'Atención manual: el agente no responde', icon: Hand, className: 'bg-(--wa-active) text-(--text-muted)' },
}
const ROW_HEIGHT = 72
const EMPTY = []

function searchable(text) {
  return String(text || '').normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('es-CL')
}

function ChatTime({ seconds, unread }) {
  const date = new Date(seconds * 1000)
  if (!seconds || !Number.isFinite(date.getTime())) return null
  return <time dateTime={date.toISOString()} title={date.toLocaleString('es-CL')}
    className={'shrink-0 text-xs tabular-nums ' + (unread ? 'font-medium text-(--wa-green-text)' : 'text-(--wa-meta)')}>{listTime(date)}</time>
}

export function Avatar({ label, group, size = 49 }) {
  const text = initials(label)
  const Icon = group ? UsersRound : UserRound
  return <span aria-hidden="true" style={{ width: size, height: size }}
    className="grid shrink-0 place-items-center rounded-full bg-(--wa-avatar) text-(--wa-avatar-fg)">
    {text ? <span className="text-base font-semibold">{text}</span> : <Icon size={Math.round(size * 0.55)} strokeWidth={1.6} />}
  </span>
}

export default function ChatList({ chats = EMPTY, selectedId, onSelect, attentionItems = EMPTY, emptyReason, responseMode }) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [cursorId, setCursorId] = useState(null)
  const list = useRef(null)
  const listId = useId()

  const attentionIds = useMemo(() => new Set(openAttentionCases(attentionItems).map(item => item.chat_id)), [attentionItems])
  const rows = useMemo(() => {
    const term = searchable(query.trim())
    return chats.flatMap(chat => {
      const name = chatLabel(chat)
      const state = chatStatus(chat, responseMode, attentionIds.has(chat.id))
      if (filter !== 'all' && state !== filter) return []
      if (term && !searchable(name + ' ' + (chat.lastMessage || '') + ' ' + String(chat.id || '').split('@')[0]).includes(term)) return []
      return [{ chat, name, state }]
    })
  }, [chats, query, filter, attentionIds, responseMode])

  const cursorIndex = rows.findIndex(({ chat }) => chat.id === (cursorId ?? selectedId))
  const activeIndex = Math.max(0, cursorIndex)
  // El lector de pantalla necesita que la opción activa siga montada al desplazar la lista.
  const rangeExtractor = useCallback(range => {
    const visible = defaultRangeExtractor(range)
    if (!visible.includes(activeIndex)) visible.push(activeIndex)
    return visible.sort((a, b) => a - b)
  }, [activeIndex])
  const getItemKey = useCallback(index => rows[index].chat.id, [rows])
  const virtual = useVirtualizer({
    count: rows.length,
    getScrollElement: () => list.current,
    estimateSize: () => ROW_HEIGHT,
    getItemKey,
    overscan: 4,
    rangeExtractor,
  })

  function resetNavigation() {
    setCursorId(null)
    list.current?.scrollTo({ top: 0 })
  }

  function navigate(event) {
    if (!rows.length) return
    let next = activeIndex
    switch (event.key) {
      case 'ArrowDown': next = Math.min(activeIndex + 1, rows.length - 1); break
      case 'ArrowUp': next = Math.max(activeIndex - 1, 0); break
      case 'Home': next = 0; break
      case 'End': next = rows.length - 1; break
      case 'Enter':
      case ' ':
        event.preventDefault()
        onSelect(rows[activeIndex].chat.id)
        return
      default: return
    }
    event.preventDefault()
    setCursorId(rows[next].chat.id)
    virtual.scrollToIndex(next, { align: 'auto' })
  }

  return (
    <section aria-label="Bandeja de conversaciones" className="flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-(--wa-panel) text-(--text)">
      <header className="space-y-3 px-3 pt-3 pb-2">
        <div className="flex h-9 items-center justify-between gap-2 px-1">
          <h2 className="text-[22px] font-bold tracking-tight">Chats</h2>
          <span className="text-xs text-(--wa-meta) tabular-nums">{chats.length} {chats.length === 1 ? 'chat' : 'chats'}</span>
        </div>
        <label className="relative block">
          <Search aria-hidden="true" size={16} className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-(--wa-meta)" />
          <input type="search" aria-label="Buscar conversaciones" placeholder="Buscar conversación" value={query}
            onChange={event => { setQuery(event.target.value); resetNavigation() }}
            className="focus-ring h-9 w-full rounded-lg bg-(--wa-bar) pr-3 pl-11 text-sm placeholder:text-(--wa-meta)" />
        </label>
        <div role="group" aria-label="Filtrar conversaciones por estado" className="flex gap-1.5">
          {FILTERS.map(([value, label]) => (
            <button key={value} type="button" aria-pressed={filter === value}
              onClick={() => { setFilter(value); resetNavigation() }}
              className={'focus-ring cursor-pointer rounded-full px-2.5 py-1 text-[12.5px] whitespace-nowrap ' +
                (filter === value ? 'bg-[color-mix(in_srgb,var(--wa-green)_22%,transparent)] font-medium text-(--wa-green-text)' : 'bg-(--wa-bar) text-(--wa-meta) hover:text-(--text)')}>
              {label}
            </button>
          ))}
        </div>
      </header>
      {rows.length === 0 && <p role="status" className="px-4 py-6 text-sm text-(--text-muted)">{chats.length ? 'Ninguna conversación coincide con la búsqueda y el filtro.' : emptyReason || 'Todavía no hay conversaciones.'}</p>}
      <div ref={list} role="listbox" aria-label="Conversaciones" tabIndex={rows.length ? 0 : -1}
        aria-activedescendant={rows.length ? listId + '-' + activeIndex : undefined}
        onKeyDown={navigate} onFocus={event => {
          if (rows.length && event.currentTarget.matches(':focus-visible')) virtual.scrollToIndex(activeIndex, { align: 'auto' })
        }}
        className="group/list focus-ring focus-visible:outline-offset-[-2px] min-h-0 flex-1 overflow-y-auto overscroll-contain">
        <div className="relative w-full" style={{ height: virtual.getTotalSize() }}>
          {virtual.getVirtualItems().map(({ key, index, start }) => {
            const { chat, name, state } = rows[index]
            const selected = selectedId === chat.id
            const mark = MARKS[state]
            const unread = chat.unreadCount > 0
            const preview = previewText(chat.lastMessage)
            return (
              <div key={key} role="option" id={listId + '-' + index} aria-selected={selected}
                aria-posinset={index + 1} aria-setsize={rows.length}
                style={{ height: ROW_HEIGHT, transform: 'translateY(' + start + 'px)' }}
                onClick={() => { setCursorId(chat.id); onSelect(chat.id); list.current?.focus({ preventScroll: true }) }}
                className={'absolute inset-x-0 top-0 flex cursor-pointer items-center gap-3 pl-3 ' +
                  (selected ? 'bg-(--wa-active) ' : 'hover:bg-(--wa-hover) ') +
                  (index === activeIndex ? 'group-focus-visible/list:outline-2 group-focus-visible/list:-outline-offset-2 group-focus-visible/list:outline-(--ring)' : '')}>
                <Avatar label={name} group={chat.isGroup || String(chat.id).endsWith('@g.us')} />
                <div className="flex h-full min-w-0 flex-1 flex-col justify-center gap-0.5 border-t border-(--wa-divider) pr-3">
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="truncate text-[15px] text-(--text)">{name}</span>
                    <ChatTime seconds={chat.timestamp} unread={unread} />
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className={'truncate text-[13px] ' + (unread ? 'text-(--text)' : 'text-(--wa-meta)')}>{preview || 'Sin mensaje disponible'}</span>
                    <span className="flex shrink-0 items-center gap-1.5">
                      {mark && <span title={mark.title} className={'inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[11px] font-medium ' + mark.className}>
                        <mark.icon size={11} aria-hidden="true" />{mark.label}<span className="sr-only">: {mark.title}</span>
                      </span>}
                      {!mark && <span className="sr-only">{statusLabels[state]}</span>}
                      {unread && <span aria-label={chat.unreadCount + ' sin leer'} className="min-w-5 rounded-full bg-(--wa-green) px-1.5 text-center text-xs leading-5 font-semibold text-(--wa-green-fg) tabular-nums">{chat.unreadCount}</span>}
                    </span>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </section>
  )
}
