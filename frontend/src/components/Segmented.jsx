import { ToggleGroup, ToggleGroupItem } from './ui/neu/toggle-group'
import { cn } from '../lib/util'

/* Control segmentado del pack neu (la tecla activa se desliza sola).
   Úsalo donde haya 2–4 opciones excluyentes.

   <Segmented options={[{value,label}]} value={v} onChange={setV} variant="light|dark" />
*/
const VARIANTS = {
  light: '',
  dark: '[--neu-surface:var(--color-brand-surface)]',
}

export function Segmented({ options, value, onChange, variant = 'light', className = '', label }) {
  return (
    <ToggleGroup
      type="single"
      value={value}
      // Pulsar la opción ya activa entrega '': se ignora, siempre hay una elegida.
      onValueChange={(v) => { if (v) onChange(options.find((o) => String(o.value) === v).value) }}
      aria-label={label}
      className={cn('max-w-full flex-wrap [--neu-radius:999px]', VARIANTS[variant] ?? VARIANTS.light, className)}
    >
      {options.map((o) => (
        <ToggleGroupItem key={o.value} value={String(o.value)}
          className="h-auto px-2 py-2 text-xs font-semibold sm:px-4 sm:py-1.5 sm:text-sm">
          {o.label}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}
