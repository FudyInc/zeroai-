import { forwardRef } from 'react'
import * as SelectPrimitive from '@radix-ui/react-select'
import { Check, ChevronDown, ChevronUp } from 'lucide-react'
import { cn } from '../../lib/utils'
import { triggerClass } from './input'
import { menuSurface, menuItem } from './dropdown-menu'

/* Select de Radix (menú propio, relieve neu). Ojo: el <Select> de components/ui.jsx es el
   <select> NATIVO con otra API (value/onChange); este es el compuesto de shadcn.
   Dentro de tablas con overflow, preferir el nativo (ver StageSelect). */
export const Select = SelectPrimitive.Root
export const SelectGroup = SelectPrimitive.Group
export const SelectValue = SelectPrimitive.Value

export const SelectTrigger = forwardRef(function SelectTrigger({ className, children, ...props }, ref) {
  return (
    <SelectPrimitive.Trigger ref={ref}
      className={cn(triggerClass, 'flex h-9 items-center justify-between gap-2 text-left data-[placeholder]:text-zinc-400 [&>span]:truncate', className)}
      {...props}>
      {children}
      <SelectPrimitive.Icon asChild><ChevronDown size={14} className="shrink-0 text-pewter" /></SelectPrimitive.Icon>
    </SelectPrimitive.Trigger>
  )
})

export const SelectContent = forwardRef(function SelectContent({ className, children, position = 'popper', ...props }, ref) {
  return (
    <SelectPrimitive.Portal>
      <SelectPrimitive.Content ref={ref} position={position}
        className={cn(menuSurface, 'relative max-h-[min(22rem,var(--radix-select-content-available-height))]',
          position === 'popper' && 'w-[var(--radix-select-trigger-width)] translate-y-1', className)}
        {...props}>
        <SelectPrimitive.ScrollUpButton className="flex justify-center py-1 text-zinc-400"><ChevronUp size={14} /></SelectPrimitive.ScrollUpButton>
        <SelectPrimitive.Viewport>{children}</SelectPrimitive.Viewport>
        <SelectPrimitive.ScrollDownButton className="flex justify-center py-1 text-zinc-400"><ChevronDown size={14} /></SelectPrimitive.ScrollDownButton>
      </SelectPrimitive.Content>
    </SelectPrimitive.Portal>
  )
})

export const SelectLabel = forwardRef(function SelectLabel({ className, ...props }, ref) {
  return <SelectPrimitive.Label ref={ref} className={cn('px-2.5 py-1.5 text-[11px] font-semibold uppercase tracking-[0.13em] text-pewter', className)} {...props} />
})

export const SelectItem = forwardRef(function SelectItem({ className, children, ...props }, ref) {
  return (
    <SelectPrimitive.Item ref={ref} className={cn(menuItem, 'pr-8', className)} {...props}>
      <SelectPrimitive.ItemText>{children}</SelectPrimitive.ItemText>
      <span className="absolute right-2.5 flex size-4 items-center justify-center">
        <SelectPrimitive.ItemIndicator><Check className="text-gold-deep" /></SelectPrimitive.ItemIndicator>
      </span>
    </SelectPrimitive.Item>
  )
})

export const SelectSeparator = forwardRef(function SelectSeparator({ className, ...props }, ref) {
  return <SelectPrimitive.Separator ref={ref} className={cn('-mx-1.5 my-1.5 h-px bg-zinc-900/[0.08] dark:bg-white/[0.08]', className)} {...props} />
})
