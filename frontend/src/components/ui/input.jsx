import { forwardRef } from 'react'
import { cn } from '../../lib/utils'

/* Clase base compartida por Input, Select nativo y textarea: fondo casi opaco
   (el texto nunca queda sobre blur), borde fino, foco con --ring. */
export const controlClass =
  'w-full rounded-control border border-zinc-900/[0.12] bg-white/85 px-3 py-2 text-sm text-zinc-900 outline-none transition-[border-color,box-shadow] duration-150 placeholder:text-zinc-400 hover:border-zinc-900/20 focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/25 disabled:opacity-50 disabled:cursor-not-allowed dark:border-white/10 dark:bg-zinc-50/80 dark:placeholder:text-zinc-400 dark:hover:border-white/20'

export const Input = forwardRef(function Input({ className, type = 'text', ...props }, ref) {
  return <input ref={ref} type={type} className={cn(controlClass, className)} {...props} />
})
