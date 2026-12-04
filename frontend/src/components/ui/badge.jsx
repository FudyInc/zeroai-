import { cva } from 'class-variance-authority'
import { cn } from '../../lib/utils'

/* Insignia por variante semántica. Para un color arbitrario por dato (etapas del
   CRM) sigue existiendo <Badge color=…> en components/ui.jsx. */
export const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold whitespace-nowrap',
  {
    variants: {
      variant: {
        neutral: 'bg-zinc-900/[0.06] text-zinc-700 dark:bg-white/[0.08] dark:text-zinc-700',
        accent: 'bg-accent/20 text-gold-deep',
        outline: 'hairline text-zinc-600',
        success: 'bg-emerald-50 text-emerald-800',
        warning: 'bg-amber-50 text-amber-800',
        danger: 'bg-rose-50 text-rose-700',
      },
    },
    defaultVariants: { variant: 'neutral' },
  },
)

export function Badge({ className, variant, ...props }) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />
}
