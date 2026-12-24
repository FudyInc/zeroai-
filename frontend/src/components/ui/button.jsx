import { forwardRef } from 'react'
import { cva } from 'class-variance-authority'
import { cn } from '../../lib/utils'
import { Button as NeuButton } from './neu/button'

/* Botón base: el Button del pack neumórfico (relieve, hundido al pulsar, foco) con los
   nombres de variante, tamaños y formas de siempre, para que las páginas no cambien.
   El color se da por --neu-surface: el pack deriva de ahí la cara, la sombra y un texto
   legible. No agregar shadow-*, ring-* ni transition-*: borran el relieve. */
const NEU_VARIANT = {
  primary: 'default', accent: 'default', destructive: 'default',
  soft: 'default', ghost: 'ghost', outline: 'outline', link: 'link',
}

const buttonStyles = cva('neu-control shrink', {
  variants: {
    variant: {
      primary: 'neu-tint text-white [--neu-surface:var(--color-brand-surface)] hover:[--neu-surface:var(--color-brand-ink)]',
      accent: 'neu-tint text-accent-fg [--neu-surface:var(--accent)] hover:brightness-[1.04]',
      soft: 'text-zinc-700',
      ghost: 'text-zinc-600 hover:text-zinc-900',
      outline: 'text-zinc-700',
      destructive: 'neu-tint text-white [--neu-surface:#be123c]',
      link: 'focus-ring text-gold-deep px-0',
    },
    size: {
      default: 'h-9 px-4 py-0',
      /* Alto por padding, no fijo: las páginas le pasan py-3, w-full, textos de dos
         líneas… y con h-9 se cortarían. */
      auto: 'h-auto px-4 py-2',
      sm: 'h-8 px-3 py-0 text-xs',
      lg: 'h-11 px-6 py-0',
      icon: 'h-9 w-9 p-0',
    },
    shape: {
      control: '',
      pill: '[--neu-radius:999px]',
    },
  },
  defaultVariants: { variant: 'primary', size: 'default', shape: 'control' },
})

export const Button = forwardRef(function Button({ className, variant = 'primary', size, shape, ...props }, ref) {
  return (
    <NeuButton ref={ref} size="none" variant={NEU_VARIANT[variant]} surface={['primary', 'accent', 'destructive'].includes(variant) ? 'auto' : 'flat'}
      className={cn(buttonStyles({ variant, size, shape }), className)} {...props} />
  )
})
