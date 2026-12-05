import { forwardRef } from 'react'
import { Slot } from '@radix-ui/react-slot'
import { cva } from 'class-variance-authority'
import { cn } from '../../lib/utils'

/* Botón base. Variantes del dashboard (primary/accent/soft/ghost) + las de shadcn
   (outline/destructive/link). `accent` es el único acento: champagne. */
export const buttonVariants = cva(
  'focus-ring inline-flex items-center justify-center gap-2 whitespace-nowrap text-sm font-medium select-none transition-[background-color,color,box-shadow,filter,scale,border-color] duration-150 ease-[cubic-bezier(.2,.8,.2,1)] motion-safe:active:scale-[.97] disabled:opacity-50 disabled:pointer-events-none [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'bg-brand-surface text-white hover:bg-brand-ink shadow-sm',
        accent: 'bg-accent text-accent-fg hover:brightness-[1.04] shadow-sm',
        soft: 'bg-zinc-900/[0.05] text-zinc-700 hover:bg-zinc-900/[0.09] dark:bg-white/[0.07] dark:text-zinc-700 dark:hover:bg-white/[0.11]',
        ghost: 'text-zinc-600 hover:bg-zinc-900/[0.05] hover:text-zinc-900 dark:hover:bg-white/[0.06]',
        outline: 'hairline bg-transparent text-zinc-700 hover:bg-zinc-900/[0.04] dark:hover:bg-white/[0.05]',
        destructive: 'bg-rose-600 text-white hover:bg-rose-700 dark:bg-rose-500/90 dark:text-[#1a0b0e]',
        link: 'text-gold-deep underline-offset-4 hover:underline px-0',
      },
      size: {
        default: 'h-9 px-4',
        /* Alto por padding, no fijo: el Button de components/ui.jsx de siempre. Las
           páginas le pasan py-3, w-full, textos de dos líneas… y con h-9 se cortarían. */
        auto: 'px-4 py-2',
        sm: 'h-8 px-3 text-xs',
        lg: 'h-11 px-6',
        icon: 'h-9 w-9 p-0',
      },
      shape: {
        control: 'rounded-control',
        pill: 'rounded-full',
      },
    },
    defaultVariants: { variant: 'primary', size: 'default', shape: 'control' },
  },
)

export const Button = forwardRef(function Button({ className, variant, size, shape, asChild = false, ...props }, ref) {
  const Comp = asChild ? Slot : 'button'
  return <Comp ref={ref} className={cn(buttonVariants({ variant, size, shape }), className)} {...props} />
})
