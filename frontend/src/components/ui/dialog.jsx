import { forwardRef } from 'react'
import { cn } from '../../lib/utils'
import {
  Dialog, DialogTrigger, DialogPortal, DialogClose, DialogOverlay,
  DialogContent as NeuDialogContent, DialogHeader as NeuDialogHeader, DialogFooter,
  DialogTitle as NeuDialogTitle, DialogDescription,
} from './neu/dialog'

/* Modal del pack neu con la API y el tono de siempre: `hideClose` (en el pack,
   showCloseButton={false}), alto máximo con scroll, y título con la tipografía de marca. */
export const DialogContent = forwardRef(function DialogContent({ hideClose = false, className, ...props }, ref) {
  return <NeuDialogContent ref={ref} showCloseButton={!hideClose}
    className={cn('max-h-[90dvh] overflow-y-auto text-zinc-900', className)} {...props} />
})

export function DialogHeader({ className, ...props }) {
  return <NeuDialogHeader className={cn('pr-8', className)} {...props} />
}

export const DialogTitle = forwardRef(function DialogTitle({ className, ...props }, ref) {
  return <NeuDialogTitle ref={ref} className={cn('font-display text-lg font-bold tracking-tight text-brand', className)} {...props} />
})

export { Dialog, DialogTrigger, DialogPortal, DialogClose, DialogOverlay, DialogFooter, DialogDescription }
