import { forwardRef } from 'react'
import * as TooltipPrimitive from '@radix-ui/react-tooltip'
import { cn } from '../../lib/utils'

/* Cada Tooltip trae su Provider: se puede usar suelto, sin envolver la app. */
export const TooltipProvider = TooltipPrimitive.Provider
export function Tooltip({ delayDuration = 250, ...props }) {
  return (
    <TooltipPrimitive.Provider delayDuration={delayDuration}>
      <TooltipPrimitive.Root {...props} />
    </TooltipPrimitive.Provider>
  )
}
export const TooltipTrigger = TooltipPrimitive.Trigger

export const TooltipContent = forwardRef(function TooltipContent({ className, sideOffset = 6, ...props }, ref) {
  return (
    <TooltipPrimitive.Portal>
      <TooltipPrimitive.Content ref={ref} sideOffset={sideOffset}
        className={cn('z-50 max-w-xs rounded-control bg-brand-ink px-2.5 py-1.5 text-xs font-medium text-white shadow-md data-[state=delayed-open]:animate-fade-in data-[state=instant-open]:animate-fade-in data-[state=closed]:animate-fade-out dark:bg-zinc-800 dark:text-[#0B0B0C]', className)}
        {...props} />
    </TooltipPrimitive.Portal>
  )
})
