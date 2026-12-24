import { forwardRef } from 'react'
import { cn } from '../../lib/utils'

/* Clase base compartida por Input, Select nativo y textarea: hueco
   hundido del pack neu (como su Input), foco con outline. */
export const controlClass =
  'neu-pressed neu-field neu-control w-full px-3 py-2 text-sm text-zinc-900 placeholder:text-zinc-400 disabled:opacity-50 disabled:cursor-not-allowed'

/* Lo que abre un menú (selects) es una tecla elevada que se queda hundida mientras está abierto. */
export const triggerClass =
  'neu neu-field neu-control neu-active-sink neu-state-sink w-full px-3 py-2 text-sm text-zinc-900 disabled:opacity-50 disabled:cursor-not-allowed'

export const Input = forwardRef(function Input({ className, type = 'text', ...props }, ref) {
  return <input ref={ref} type={type} className={cn(controlClass, className)} {...props} />
})
