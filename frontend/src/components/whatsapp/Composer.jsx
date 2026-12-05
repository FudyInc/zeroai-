import { useEffect, useId, useLayoutEffect, useRef } from 'react'
import { ArrowUp } from 'lucide-react'

export default function Composer({ value = '', onChange, onSend, disabledReason, sending = false }) {
  const input = useRef(null)
  const hintId = useId()
  const reason = disabledReason || (sending ? 'Enviando respuesta…' : '')
  const disabled = Boolean(reason || !onSend || !onChange)

  useLayoutEffect(() => {
    const field = input.current
    const resize = () => {
      field.style.height = 'auto'
      field.style.height = field.scrollHeight + 'px'
    }
    resize()
    let width = field.clientWidth
    const observer = new ResizeObserver(() => {
      if (width === field.clientWidth) return
      width = field.clientWidth
      resize()
    })
    observer.observe(field)
    return () => observer.disconnect()
  }, [value])

  // El textarea se deshabilita mientras se envía y pierde el foco: devolverlo al terminar.
  const wasSending = useRef(sending)
  useEffect(() => {
    if (wasSending.current && !sending && !disabled) input.current?.focus()
    wasSending.current = sending
  }, [sending, disabled])

  function submit(event) {
    event.preventDefault()
    if (!disabled && value.trim()) onSend(value.trim())
  }

  return (
    <form className="shrink-0 px-4 pb-4 pt-2 xl:px-6" onSubmit={submit}>
      <div className="rounded-[var(--radius-panel)] border border-[var(--glass-border)] bg-[var(--glass-bg-strong)] p-3">
        <textarea ref={input} rows={1} maxLength={4096} value={value}
          aria-label="Respuesta del equipo" aria-describedby={hintId}
          disabled={disabled} placeholder="Escribe una respuesta…"
          className="focus-ring focus-visible:outline-offset-[-2px] block max-h-36 min-h-9 w-full resize-none rounded-[var(--radius-control)] bg-transparent px-2 py-1.5 text-sm text-[var(--text)] placeholder:text-[var(--text-muted)]"
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
              event.preventDefault()
              if (!event.repeat) event.currentTarget.form.requestSubmit()
            }
          }} />
        <div className="mt-1 flex items-center justify-between gap-3 pl-2">
          <p id={hintId} className="text-xs text-[var(--text-muted)]">{reason || (disabled ? 'Respuesta no disponible.' : 'Shift + Enter para un salto de línea')}</p>
          <button type="submit" disabled={disabled || !value.trim()}
            className="focus-ring inline-flex shrink-0 items-center gap-1.5 rounded-[var(--radius-control)] bg-[var(--accent)] px-3 py-2 text-xs font-bold text-[var(--accent-fg)] disabled:bg-[var(--glass-bg)] disabled:text-[var(--text-muted)]">
            <ArrowUp size={15} aria-hidden="true" /> Enviar
          </button>
        </div>
      </div>
    </form>
  )
}
