import * as SeparatorPrimitive from '@radix-ui/react-separator'
import { cn } from '../../lib/utils'

export function Separator({ className, orientation = 'horizontal', decorative = true, ...props }) {
  return (
    <SeparatorPrimitive.Root decorative={decorative} orientation={orientation}
      className={cn('shrink-0 bg-zinc-900/[0.08] dark:bg-white/[0.08]',
        orientation === 'horizontal' ? 'h-px w-full' : 'h-full w-px', className)}
      {...props} />
  )
}
