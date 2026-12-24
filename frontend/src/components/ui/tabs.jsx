import { forwardRef } from 'react'
import * as TabsPrimitive from '@radix-ui/react-tabs'
import { cn } from '../../lib/utils'

/* Pestañas editoriales: riel hundido y la activa como tecla elevada (neu-state-cap). */
export const Tabs = TabsPrimitive.Root

export const TabsList = forwardRef(function TabsList({ className, ...props }, ref) {
  return (
    <TabsPrimitive.List ref={ref}
      className={cn('neu-pressed neu-control inline-flex h-10 items-center gap-1 p-1', className)}
      {...props} />
  )
})

export const TabsTrigger = forwardRef(function TabsTrigger({ className, ...props }, ref) {
  return (
    <TabsPrimitive.Trigger ref={ref}
      className={cn(
        'focus-ring neu-state-cap inline-flex h-full items-center justify-center gap-1.5 whitespace-nowrap rounded-[8px] px-3 text-sm font-medium text-zinc-500 hover:text-zinc-800 disabled:pointer-events-none disabled:opacity-50',
        'data-[state=active]:text-zinc-900',
        className,
      )}
      {...props} />
  )
})

export const TabsContent = forwardRef(function TabsContent({ className, ...props }, ref) {
  return <TabsPrimitive.Content ref={ref} className={cn('focus-ring mt-4 rounded-control', className)} {...props} />
})
