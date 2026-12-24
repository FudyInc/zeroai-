import { Sun, Moon } from 'lucide-react'
import { cn } from '../lib/util'
import { useIsDark, setTheme } from '../lib/theme'

/* Flip rápido claro↔oscuro desde el header (alcanzable en cualquier
   pantalla). Elige explícito light/dark — "Sistema" queda para el selector
   de 3 opciones en Preferencias, no acá. */
export default function ThemeToggle({ className }) {
  const dark = useIsDark()
  return (
    <button onClick={() => setTheme(dark ? 'light' : 'dark')} title={dark ? 'Modo claro' : 'Modo oscuro'} aria-label="Cambiar tema"
      className={cn('neu neu-control neu-active-sink p-2 text-zinc-500 hover:text-zinc-700 shrink-0', className)}>
      {dark ? <Sun size={18} /> : <Moon size={18} />}
    </button>
  )
}
