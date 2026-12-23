import { useEffect, useId, useLayoutEffect, useRef } from 'react'
import { SendHorizontal } from 'lucide-react'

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

  const hint = reason || (disabled ? 'Respuesta no disponible.' : 'Enter envía · Shift + Enter para un salto de línea')
  return (
    <form className="shrink-0 bg-(--wa-bar) px-4 py-2.5" onSubmit={submit}>
      <div className="flex items-end gap-2">
        <textarea ref={input} rows={1} maxLength={4096} value={value}
          aria-label="Respuesta del equipo" aria-describedby={hintId}
          disabled={disabled} placeholder="Escribe un mensaje"
          className="focus-ring block max-h-36 min-h-[42px] flex-1 resize-none rounded-lg bg-(--wa-field) px-3 py-[10px] text-[15px] leading-[22px] text-[var(--text)] placeholder:text-(--wa-meta) disabled:opacity-70"
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
              event.preventDefault()
              if (!event.repeat) event.currentTarget.form.requestSubmit()
            }
          }} />
        <button type="submit" disabled={disabled || !value.trim()} aria-label="Enviar" title="Enviar"
          className="focus-ring grid size-[42px] shrink-0 place-items-center rounded-full bg-(--wa-send) text-white transition-opacity disabled:opacity-40">
          <SendHorizontal size={19} aria-hidden="true" />
        </button>
      </div>
      {/* Visible solo si algo bloquea el envío; si no, queda para lector de pantalla. */}
      <p id={hintId} className={reason || disabled ? 'mt-1.5 px-1 text-xs text-(--wa-meta)' : 'sr-only'}>{hint}</p>
    </form>
  )
}
