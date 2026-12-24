import * as SeparatorPrimitive from '@radix-ui/react-separator'
import { cn } from '../../lib/utils'

export function Separator({ className, orientation = 'horizontal', decorative = true, ...props }) {
  return (
    <SeparatorPrimitive.Root decorative={decorative} orientation={orientation}
      className={cn('neu-line shrink-0',
        orientation === 'horizontal' ? 'w-full' : 'h-full', className)}
      {...props} />
  )
}
