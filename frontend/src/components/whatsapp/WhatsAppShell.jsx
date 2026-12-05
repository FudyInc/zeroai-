import { useId, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { PanelRightClose, PanelRightOpen } from 'lucide-react'
import './_tokens-provisorios.css'

export default function WhatsAppShell({ inbox, conversation, customer, defaultCustomerOpen = true }) {
  const [open, setOpen] = useState(defaultCustomerOpen)
  const id = useId()
  const reduced = useReducedMotion()
  const ToggleIcon = open ? PanelRightClose : PanelRightOpen

  return (
    <div data-whatsapp className="grid h-full min-h-0 flex-1 gap-2 overflow-hidden text-[var(--text)] [background:var(--surface)]"
      style={{ gridTemplateColumns: 'clamp(17rem, 24%, 24rem) minmax(0, 1fr)' + (customer ? open ? ' clamp(14rem, 21%, 21rem)' : ' 2.75rem' : '') }}>
      <div className="min-h-0 min-w-0">{inbox}</div>
      <div className="min-h-0 min-w-0">{conversation}</div>
      {customer && <aside aria-label="Ficha del cliente" className="glass flex min-h-0 min-w-0 flex-col rounded-[var(--radius-panel)]">
        <div className={'flex shrink-0 items-center ' + (open ? 'justify-between gap-1 px-4 pt-4' : 'justify-center pt-3')}>
          {open && <h2 className="text-base font-bold">Ficha del cliente</h2>}
          <button type="button" className="focus-ring rounded-[var(--radius-control)] p-2 text-[var(--text-muted)] hover:text-[var(--text)]"
            aria-expanded={open} aria-controls={id} aria-label={open ? 'Ocultar ficha' : 'Mostrar ficha'}
            title={open ? 'Ocultar ficha' : 'Mostrar ficha'} onClick={() => setOpen(!open)}>
            <ToggleIcon size={18} />
          </button>
        </div>
        <div id={id} hidden={!open} className="min-h-0 overflow-y-auto">
          {open && <motion.div initial={{ opacity: reduced ? 1 : 0 }} animate={{ opacity: 1 }}
            transition={{ duration: reduced ? 0 : 0.18 }}>{customer}</motion.div>}
        </div>
      </aside>}
    </div>
  )
}
