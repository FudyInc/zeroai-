import { useCallback, useId, useMemo, useRef, useState } from 'react'
import { defaultRangeExtractor, useVirtualizer } from '@tanstack/react-virtual'
import { CircleAlert, CircleDot, Pause, Search } from 'lucide-react'
import { openAttentionCases, timeAgo } from '../../lib/whatsapp-attention'
import { chatLabel, chatStatus } from './presentation'

const FILTERS = [['all', 'Todos'], ['agent', 'Agente'], ['paused', 'En pausa'], ['attention', 'Atención']]
const STATES = {
  manual: { label: 'Modo manual', icon: Pause },
  unknown: { label: 'Estado sin confirmar', icon: CircleDot },
  agent: { label: 'Agente activo', icon: CircleDot },
  paused: { label: 'Pausado por el equipo', icon: Pause },
  attention: { label: 'Requiere atención', icon: CircleAlert },
}
const ROW_HEIGHT = 92
const EMPTY = []

function searchable(text) {
  return String(text || '').normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('es-CL')
}

function ChatTime({ seconds }) {
  const date = new Date(seconds * 1000)
  if (!seconds || !Number.isFinite(date.getTime())) return null
  const iso = date.toISOString()
  return <time dateTime={iso} title={date.toLocaleString('es-CL')} className="shrink-0 text-[11px] text-(--text-muted) tabular-nums">{timeAgo(iso).replace('hace un momento', 'ahora')}</time>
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
    <section aria-label="Bandeja de conversaciones" className="glass flex h-full min-h-0 min-w-0 flex-col overflow-hidden rounded-(--radius-panel) text-(--text)">
      <header className="space-y-4 px-4 pt-5 pb-4">
        <div className="flex items-baseline justify-between gap-2">
          <h2 className="text-xl font-semibold tracking-tight">Bandeja</h2>
          <span className="text-xs text-(--text-muted) tabular-nums">{chats.length} {chats.length === 1 ? 'chat' : 'chats'}</span>
        </div>
        <label className="relative block">
          <Search aria-hidden="true" size={15} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-(--text-muted)" />
          <input type="search" aria-label="Buscar conversaciones" placeholder="Buscar conversación" value={query}
            onChange={event => { setQuery(event.target.value); resetNavigation() }}
            className="focus-ring h-9 w-full rounded-(--radius-control) border border-(--glass-border) bg-(--glass-bg-strong) pr-3 pl-9 text-sm placeholder:text-(--text-muted)" />
        </label>
        <div role="group" aria-label="Filtrar conversaciones por estado" className="flex rounded-(--radius-control) bg-(--glass-border) p-0.5">
          {FILTERS.map(([value, label]) => (
            <button key={value} type="button" aria-pressed={filter === value}
              onClick={() => { setFilter(value); resetNavigation() }}
              className={'focus-ring min-w-0 flex-auto cursor-pointer rounded-[calc(var(--radius-control)-2px)] px-1 py-1.5 text-[11px] font-semibold whitespace-nowrap ' +
                (filter === value ? 'bg-(--glass-bg-strong) text-(--text)' : 'text-(--text-muted) hover:text-(--text)')}>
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
            const { label, icon: Icon } = STATES[state]
            return (
              <div key={key} role="option" id={listId + '-' + index} aria-selected={selected}
                aria-posinset={index + 1} aria-setsize={rows.length}
                style={{ height: ROW_HEIGHT, transform: 'translateY(' + start + 'px)' }}
                onClick={() => { setCursorId(chat.id); onSelect(chat.id); list.current?.focus({ preventScroll: true }) }}
                className={'absolute inset-x-0 top-0 flex cursor-pointer flex-col justify-center gap-1 border-t border-(--glass-border) px-4 ' +
                  (selected ? 'bg-(--glass-border) before:absolute before:inset-y-3 before:left-0 before:w-0.5 before:rounded-full before:bg-(--accent) ' : 'hover:bg-(--glass-bg-strong) ') +
                  (index === activeIndex ? 'group-focus-visible/list:outline-2 group-focus-visible/list:-outline-offset-2 group-focus-visible/list:outline-(--ring)' : '')}>
                <div className="flex items-baseline justify-between gap-2">
                  <span className="truncate text-sm font-semibold">{name}</span>
                  <ChatTime seconds={chat.timestamp} />
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-xs text-(--text-muted)">{chat.lastMessage || 'Sin mensaje disponible'}</span>
                  {chat.unreadCount > 0 && <span aria-label={chat.unreadCount + ' sin leer'} className="min-w-4 shrink-0 rounded-full bg-(--text) px-1 text-center text-[10px] leading-4 font-semibold text-(--glass-bg-strong) tabular-nums">{chat.unreadCount}</span>}
                </div>
                <span className="flex items-center gap-1.5 text-[11px] text-(--text-muted)"><Icon size={12} aria-hidden="true" />{label}</span>
              </div>
            )
          })}
        </div>
      </div>
    </section>
  )
}
