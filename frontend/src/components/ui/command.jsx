import { forwardRef } from 'react'
import { Search } from 'lucide-react'
import { cn } from '../../lib/utils'
import { Dialog, DialogContent, DialogTitle, DialogDescription } from './dialog'

/* Paleta de comandos con la forma de shadcn/ui, SIN la dependencia cmdk (no
   autorizada): estas piezas solo dibujan. El filtrado, la búsqueda y la tecla
   activa los decide quien las usa (CommandPalette.jsx), que ya tenía esa lógica
   probada — `active` marca el ítem resaltado y `onKeyDown` va en CommandInput. */
export function CommandDialog({ open, onOpenChange, title = 'Buscar', description = 'Ir a una página, cambiar de cliente o buscar un lead', children, className }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent hideClose
        className={cn('top-[12vh] translate-y-0 max-w-lg gap-0 overflow-hidden p-0', className)}>
        <DialogTitle className="sr-only">{title}</DialogTitle>
        <DialogDescription className="sr-only">{description}</DialogDescription>
        {children}
      </DialogContent>
    </Dialog>
  )
}

export function Command({ className, ...props }) {
  return <div className={cn('flex h-full w-full flex-col overflow-hidden text-zinc-900', className)} {...props} />
}

export const CommandInput = forwardRef(function CommandInput({ className, trailing, ...props }, ref) {
  return (
    <div className="flex items-center gap-2.5 border-b border-zinc-900/[0.08] px-4 dark:border-white/[0.08]">
      <Search size={16} className="shrink-0 text-zinc-400" />
      <input ref={ref} role="combobox" aria-expanded="true" aria-autocomplete="list"
        className={cn('flex-1 bg-transparent py-3.5 text-sm outline-none placeholder:text-zinc-400', className)}
        {...props} />
      {trailing}
    </div>
  )
})

export function CommandList({ className, ...props }) {
  return <div role="listbox" className={cn('max-h-80 overflow-y-auto overscroll-contain p-2', className)} {...props} />
}

export function CommandEmpty({ className, ...props }) {
  return <div className={cn('py-8 text-center text-sm text-zinc-400', className)} {...props} />
}

export function CommandGroup({ heading, className, children, ...props }) {
  return (
    <div role="group" className={cn('py-1', className)} {...props}>
      {heading && <div className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-[0.13em] text-pewter">{heading}</div>}
      {children}
    </div>
  )
}

export const CommandItem = forwardRef(function CommandItem({ active = false, className, ...props }, ref) {
  return (
    <button ref={ref} type="button" role="option" aria-selected={active} data-selected={active || undefined}
      className={cn(
        'flex w-full items-center gap-3 rounded-control px-3 py-2.5 text-left text-sm transition-colors duration-150 outline-none',
        active ? 'bg-accent/20 text-brand' : 'text-zinc-600 hover:bg-zinc-900/[0.04] dark:hover:bg-white/[0.05]',
        className,
      )}
      {...props} />
  )
})

export function CommandSeparator({ className, ...props }) {
  return <div className={cn('-mx-2 my-1 h-px bg-zinc-900/[0.08] dark:bg-white/[0.08]', className)} {...props} />
}

export function CommandShortcut({ className, ...props }) {
  return <kbd className={cn('ml-auto shrink-0 rounded border border-zinc-900/10 px-1.5 py-0.5 text-[10px] text-zinc-400 dark:border-white/10', className)} {...props} />
}
