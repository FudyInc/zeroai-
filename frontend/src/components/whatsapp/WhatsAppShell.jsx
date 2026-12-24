import { useId, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { PanelRightClose, PanelRightOpen } from 'lucide-react'
import { Button } from '../ui'

export default function WhatsAppShell({ inbox, conversation, customer, defaultCustomerOpen = true }) {
  const [open, setOpen] = useState(defaultCustomerOpen)
  const id = useId()
  const reduced = useReducedMotion()
  const ToggleIcon = open ? PanelRightClose : PanelRightOpen

  return (
    // Un solo bloque con divisores, como WhatsApp Web: lista · conversación · ficha.
    <div data-whatsapp className="grid h-full min-h-0 flex-1 overflow-hidden rounded-(--radius-panel) border border-(--wa-divider) bg-(--wa-panel) text-[var(--text)] shadow-(--glass-shadow)"
      style={{ gridTemplateColumns: 'clamp(17rem, 24%, 24rem) minmax(0, 1fr)' + (customer ? open ? ' clamp(14rem, 21%, 21rem)' : ' 2.75rem' : '') }}>
      <div className="min-h-0 min-w-0 border-r border-(--wa-divider)">{inbox}</div>
      <div className="min-h-0 min-w-0">{conversation}</div>
      {customer && <aside aria-label="Ficha del cliente" className="flex min-h-0 min-w-0 flex-col border-l border-(--wa-divider) bg-(--wa-panel)">
        <div className={'flex shrink-0 items-center ' + (open ? 'h-[60px] justify-between gap-1 bg-(--wa-bar) px-4' : 'h-[60px] justify-center bg-(--wa-bar)')}>
          {open && <h2 className="text-base font-bold">Ficha del cliente</h2>}
          <Button type="button" variant="ghost" size="icon" className="text-[var(--text-muted)] hover:text-[var(--text)] [--neu-surface:var(--wa-bar)]"
            aria-expanded={open} aria-controls={id} aria-label={open ? 'Ocultar ficha' : 'Mostrar ficha'}
            title={open ? 'Ocultar ficha' : 'Mostrar ficha'} onClick={() => setOpen(!open)}>
            <ToggleIcon size={18} />
          </Button>
        </div>
        <div id={id} hidden={!open} className="min-h-0 overflow-y-auto">
          {open && <motion.div initial={{ opacity: reduced ? 1 : 0 }} animate={{ opacity: 1 }}
            transition={{ duration: reduced ? 0 : 0.18 }}>{customer}</motion.div>}
        </div>
      </aside>}
    </div>
  )
}
