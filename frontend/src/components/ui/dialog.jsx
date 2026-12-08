import { forwardRef } from 'react'
import * as DialogPrimitive from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { cn } from '../../lib/utils'

/* Modal: Radix (foco atrapado, Esc, aria) + glass-strong. El velo difumina poco
   a propósito: el contenido del modal ya es casi opaco y legible. */
export const Dialog = DialogPrimitive.Root
export const DialogTrigger = DialogPrimitive.Trigger
export const DialogPortal = DialogPrimitive.Portal
export const DialogClose = DialogPrimitive.Close

export const DialogOverlay = forwardRef(function DialogOverlay({ className, ...props }, ref) {
  return (
    <DialogPrimitive.Overlay ref={ref}
      className={cn('fixed inset-0 z-50 bg-black/30 backdrop-blur-[3px] data-[state=open]:animate-fade-in data-[state=closed]:animate-fade-out', className)}
      {...props} />
  )
})

export const DialogContent = forwardRef(function DialogContent({ className, children, hideClose = false, overlayClassName, ...props }, ref) {
  return (
    <DialogPortal>
      <DialogOverlay className={overlayClassName} />
      <DialogPrimitive.Content ref={ref}
        className={cn(
          'glass-strong panel fixed left-1/2 top-1/2 z-50 grid w-full max-w-lg -translate-x-1/2 -translate-y-1/2 gap-4 p-6 text-zinc-900 outline-none max-h-[90dvh] overflow-y-auto',
          'data-[state=open]:animate-pop-in data-[state=closed]:animate-pop-out',
          className,
        )}
        {...props}>
        {children}
        {!hideClose && (
          <DialogPrimitive.Close className="focus-ring absolute right-4 top-4 rounded-control p-1.5 text-zinc-500 transition-colors hover:bg-zinc-900/[0.05] hover:text-zinc-900 dark:hover:bg-white/[0.06]">
            <X size={16} />
            <span className="sr-only">Cerrar</span>
          </DialogPrimitive.Close>
        )}
      </DialogPrimitive.Content>
    </DialogPortal>
  )
})

export function DialogHeader({ className, ...props }) {
  return <div className={cn('flex flex-col gap-1.5 pr-8', className)} {...props} />
}
export function DialogFooter({ className, ...props }) {
  return <div className={cn('flex flex-col-reverse gap-2 sm:flex-row sm:justify-end', className)} {...props} />
}
export const DialogTitle = forwardRef(function DialogTitle({ className, ...props }, ref) {
  return <DialogPrimitive.Title ref={ref} className={cn('font-display text-lg font-bold tracking-tight text-brand', className)} {...props} />
})
export const DialogDescription = forwardRef(function DialogDescription({ className, ...props }, ref) {
  return <DialogPrimitive.Description ref={ref} className={cn('text-sm text-fg-muted', className)} {...props} />
})
