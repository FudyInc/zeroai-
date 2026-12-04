import { forwardRef } from 'react'
import * as TabsPrimitive from '@radix-ui/react-tabs'
import { cn } from '../../lib/utils'

/* Pestañas editoriales: lista en glass discreto, la activa en superficie opaca. */
export const Tabs = TabsPrimitive.Root

export const TabsList = forwardRef(function TabsList({ className, ...props }, ref) {
  return (
    <TabsPrimitive.List ref={ref}
      className={cn('hairline inline-flex h-10 items-center gap-1 rounded-control bg-zinc-900/[0.03] p-1 dark:bg-white/[0.03]', className)}
      {...props} />
  )
})

export const TabsTrigger = forwardRef(function TabsTrigger({ className, ...props }, ref) {
  return (
    <TabsPrimitive.Trigger ref={ref}
      className={cn(
        'focus-ring inline-flex h-full items-center justify-center gap-1.5 whitespace-nowrap rounded-[8px] px-3 text-sm font-medium text-zinc-500 transition-[background-color,color,box-shadow] duration-150 hover:text-zinc-800 disabled:pointer-events-none disabled:opacity-50',
        'data-[state=active]:bg-white data-[state=active]:text-zinc-900 data-[state=active]:shadow-[0_1px_2px_rgba(0,0,0,0.06)] dark:data-[state=active]:bg-zinc-100',
        className,
      )}
      {...props} />
  )
})

export const TabsContent = forwardRef(function TabsContent({ className, ...props }, ref) {
  return <TabsPrimitive.Content ref={ref} className={cn('focus-ring mt-4 rounded-control', className)} {...props} />
})
