import { forwardRef } from 'react'
import * as SheetPrimitive from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { cn } from '../../lib/utils'

/* Panel lateral (detalle de lead, filtros): mismo Radix Dialog, anclado a un borde. */
export const Sheet = SheetPrimitive.Root
export const SheetTrigger = SheetPrimitive.Trigger
export const SheetClose = SheetPrimitive.Close
export const SheetPortal = SheetPrimitive.Portal

const SIDES = {
  right: 'inset-y-0 right-0 h-full w-full max-w-md border-y-0 border-r-0 rounded-l-panel data-[state=open]:animate-sheet-in-right data-[state=closed]:animate-sheet-out-right',
  left: 'inset-y-0 left-0 h-full w-full max-w-md border-y-0 border-l-0 rounded-r-panel data-[state=open]:animate-sheet-in-left data-[state=closed]:animate-sheet-out-left',
}

export const SheetContent = forwardRef(function SheetContent({ side = 'right', className, children, ...props }, ref) {
  return (
    <SheetPortal>
      <SheetPrimitive.Overlay className="fixed inset-0 z-50 bg-black/25 backdrop-blur-[2px] data-[state=open]:animate-fade-in data-[state=closed]:animate-fade-out" />
      <SheetPrimitive.Content ref={ref}
        className={cn('neu-ground neu-overlay fixed z-50 flex flex-col gap-4 overflow-y-auto p-6 text-zinc-900 outline-none', SIDES[side], className)}
        {...props}>
        {children}
        <SheetPrimitive.Close className="focus-ring absolute right-4 top-4 rounded-control p-1.5 text-zinc-500 transition-colors hover:bg-zinc-900/[0.05] hover:text-zinc-900 dark:hover:bg-white/[0.06]">
          <X size={16} />
          <span className="sr-only">Cerrar</span>
        </SheetPrimitive.Close>
      </SheetPrimitive.Content>
    </SheetPortal>
  )
})

export function SheetHeader({ className, ...props }) {
  return <div className={cn('flex flex-col gap-1.5 pr-8', className)} {...props} />
}
export function SheetFooter({ className, ...props }) {
  return <div className={cn('mt-auto flex flex-col-reverse gap-2 sm:flex-row sm:justify-end', className)} {...props} />
}
export const SheetTitle = forwardRef(function SheetTitle({ className, ...props }, ref) {
  return <SheetPrimitive.Title ref={ref} className={cn('font-display text-lg font-bold tracking-tight text-brand', className)} {...props} />
})
export const SheetDescription = forwardRef(function SheetDescription({ className, ...props }, ref) {
  return <SheetPrimitive.Description ref={ref} className={cn('text-sm text-fg-muted', className)} {...props} />
})
