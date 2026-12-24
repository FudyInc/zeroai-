import { forwardRef, useEffect, useRef, useState } from 'react'
import { cn, STAGES, ORDER } from '../lib/util'
import { useIsDark } from '../lib/theme'
import { Button as UIButton } from './ui/button'
import { controlClass, triggerClass } from './ui/input'
import { Spinner as NeuSpinner } from './ui/neu/spinner'
import { Skeleton as NeuSkeleton } from './ui/neu/skeleton'
import { Textarea as NeuTextarea } from './ui/neu/textarea'

/* Superficie base: `neu panel` del contrato (elevada, radio 18px, padding estándar).
   Toda clase que pase la página gana (p-6, bg-amber-50/60, border-champagne…):
   `neu`/`panel` viven en @layer components justo para eso. El borde transparente deja
   que un border-amber-200 se vea. `interactive` agrega un lift sutil al hover. */
export function Card({ className, interactive, ...p }) {
  return (
    <div
      className={cn(
        'neu panel border border-transparent text-zinc-900',
        interactive && '[transition:translate_.2s_ease,box-shadow_.2s_ease] motion-safe:hover:-translate-y-0.5 hover:[--neu-depth:1.35]',
        className,
      )}
      {...p}
    />
  )
}

/* Botones: forma píldora (la API de siempre). Por dentro es el Button del
   pack neu vía components/ui/button, con las mismas variantes
   primary/accent/soft/ghost — más outline/destructive/link y size/asChild. */
export const Button = forwardRef(function Button({ shape = 'pill', size = 'auto', ...p }, ref) {
  return <UIButton ref={ref} shape={shape} size={size} {...p} />
})

/* El color viene por prop (hex arbitrario, ej. por etapa) — no es un token
   Tailwind, así que no hereda .dark solo. El fondo es ese color a ~10% alpha
   ('1a'); sobre fondo oscuro casi no se nota, así que en dark subimos a
   ~20% ('33') para que la píldora siga leyéndose como píldora. */
export function Badge({ color = '#71717a', children, className }) {
  const dark = useIsDark()
  return (
    /* Insignia del pack neu (hueco hundido, neu-pressed) teñida con el color del dato. */
    <span className={cn('neu-pressed inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold [--neu-depth:0.25]', className)}
      style={{ background: color + (dark ? '33' : '1a'),
        // Los hex de estado son tonos para fondo claro: en oscuro, como texto, varios
        // quedaban bajo 3:1 (el violeta, el verde de "aprobada"). Se aclaran mezclando
        // con blanco (en claro, con negro: el suelo ya no es blanco); el fondo conserva el tono original para que el estado se reconozca.
        color: dark ? `color-mix(in srgb, ${color} 55%, white)` : `color-mix(in srgb, ${color} 62%, black)` }}>
      {children}
    </span>
  )
}

/* Etiqueta "eyebrow" editorial (uppercase, tracking ancho, pewter) — el rótulo
   pequeño que encabeza secciones y métricas en todo el dashboard. */
export function Eyebrow({ children, className }) {
  return (
    <div className={cn('text-[11px] font-semibold uppercase tracking-[0.13em] text-pewter', className)}>
      {children}
    </div>
  )
}

/* Título de sección: Montserrat display, tracking apretado, slate. Se usa junto
   a <Eyebrow> para el patrón de cabecera consistente en cada página. */
export function SectionTitle({ children, className }) {
  return (
    <h2 className={cn('font-display font-bold text-lg tracking-tight text-brand', className)}>
      {children}
    </h2>
  )
}

export const Input = forwardRef(function Input({ className, ...p }, ref) {
  return <input ref={ref} className={cn(controlClass, className)} {...p} />
})

/* <select> NATIVO (value/onChange): teclado, lector de pantalla y popup del sistema
   gratis. El compuesto de Radix está en components/ui/select. */
export const Select = forwardRef(function Select({ className, ...p }, ref) {
  return (
    <select
      ref={ref}
      className={cn(triggerClass, 'select-chevron appearance-none cursor-pointer w-auto pl-3 pr-9', className)}
      {...p}
    />
  )
})

/* Selector de etapa del CRM. Sigue siendo un <select> nativo a propósito: dentro
   de tablas y columnas con overflow un menú propio se recorta, y el nativo trae
   teclado y lector de pantalla gratis. Se viste como píldora con el color
   semántico de la etapa (lib/util.js STAGES) — el mismo que usa el kanban. */
export function StageSelect({ value, onChange, className, ...p }) {
  const dark = useIsDark()
  const color = STAGES[value]?.c || '#71717a'
  return (
    <select
      value={value}
      onChange={onChange}
      className={cn(
        'select-chevron appearance-none cursor-pointer rounded-full border pl-3 pr-8 py-1 text-xs font-semibold outline-none',
        'focus-ring hover:brightness-95 dark:hover:brightness-125',
        className,
      )}
      style={{ backgroundColor: color + (dark ? '26' : '14'), borderColor: color + (dark ? '55' : '40'), color }}
      {...p}
    >
      {/* El popup nativo hereda color/fondo del <select> (tinte al 8–15%): las
          opciones van en neutro del tema para que se lean en claro y oscuro. */}
      {ORDER.map((s) => <option key={s} value={s} className="bg-white text-zinc-800 dark:bg-zinc-50 dark:text-zinc-900">{STAGES[s].l}</option>)}
    </select>
  )
}

/* Carga y esqueleto: los del pack neu (rueda y pozo con barra que recorre). */
export function Spinner({ className, ...p }) {
  return <NeuSpinner aria-label="Cargando" className={cn('text-current', className)} {...p} />
}

export function Skeleton({ className }) {
  return <NeuSkeleton className={className} />
}

/* Área de texto del pack neu (hueco cóncavo). */
export const Textarea = forwardRef(function Textarea({ className, ...p }, ref) {
  return <NeuTextarea ref={ref} className={cn('text-zinc-900', className)} {...p} />
})

/* Número que sube suavemente (easeOutCubic). */
export function CountUp({ value, prefix = '', duration = 850 }) {
  const target = Number(value) || 0
  const [n, setN] = useState(target)
  const raf = useRef()
  useEffect(() => {
    const start = performance.now()
    const from = 0
    cancelAnimationFrame(raf.current)
    const tick = (t) => {
      const p = Math.min(1, (t - start) / duration)
      const eased = 1 - Math.pow(1 - p, 3)
      setN(from + (target - from) * eased)
      if (p < 1) raf.current = requestAnimationFrame(tick)
      else setN(target)
    }
    raf.current = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf.current)
  }, [target, duration])
  return <span>{prefix}{Math.round(n).toLocaleString('es-CL')}</span>
}

/* Estado de carga/error/vacío unificado. Devuelve el elemento del estado, o null si
   los datos están listos. Úsalo como compuerta con early-return (seguro, no crashea):
     const gate = pageState({ isLoading, error, isEmpty, onRetry, skeleton, emptyText })
     if (gate) return gate
*/
export function pageState({ isLoading, error, isEmpty, skeleton, onRetry, emptyText = 'Sin datos.' }) {
  if (isLoading) return skeleton || <div className="py-16 grid place-items-center text-zinc-400"><Spinner /></div>
  if (error) return (
    <div className="py-16 text-center">
      <p className="text-rose-600 font-medium">No se pudo cargar.</p>
      <p className="text-xs text-zinc-400 mt-1 mb-3">{error.message}</p>
      {onRetry && <Button variant="soft" onClick={onRetry}>Reintentar</Button>}
    </div>
  )
  if (isEmpty) return <div className="py-16 text-center text-zinc-400">{emptyText}</div>
  return null
}

/* Dropdown elegante: reemplaza <select> HTML básico. Mantiene el mismo contrato
   (value/onChange) pero con diseño consistente. Úsalo en cards inline. */
export function DropdownSelect({ value, onChange, options, className, 'aria-label': label, ...p }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)
  const selected = options.find((o) => o.value === value)

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false)
    }
    if (open) document.addEventListener('click', handleClickOutside)
    return () => document.removeEventListener('click', handleClickOutside)
  }, [open])

  return (
    <div ref={ref} className={cn('relative inline-block w-full', className)}>
      <button
        onClick={() => setOpen(!open)}
        aria-label={label}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        data-state={open ? 'open' : 'closed'}
        className={cn(triggerClass, 'text-xs px-2.5 py-1.5 text-zinc-700 font-medium flex items-center justify-between gap-2')}
      >
        <span className="truncate">{selected?.label || 'Seleccionar'}</span>
        <svg className={cn('w-4 h-4 shrink-0 transition-transform', open && 'rotate-180')} fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 14l-7 7m0 0l-7-7m7 7V3" />
        </svg>
      </button>

      {open && (
        <div role="listbox" className="neu-ground neu-overlay absolute top-full left-0 right-0 mt-1 rounded-control p-1 z-10 overflow-hidden">
          {options.map((o) => (
            <button
              key={o.value}
              type="button"
              role="option"
              aria-selected={value === o.value}
              onClick={() => {
                onChange({ target: { value: o.value } })
                setOpen(false)
              }}
              className={cn(
                'focus-ring block w-full text-left rounded-[8px] px-3 py-2 text-xs transition-colors',
                value === o.value
                  ? 'bg-accent/15 text-brand font-semibold'
                  : 'hover:bg-zinc-900/[0.05] dark:hover:bg-white/[0.06] text-zinc-700'
              )}
            >
              {o.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
