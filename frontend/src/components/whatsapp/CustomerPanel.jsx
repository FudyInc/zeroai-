import { ContactRound } from 'lucide-react'
import { STAGES } from '../../lib/util'
import { chatLabel } from './presentation'

function Section({ title, children }) {
  return <section className="border-t border-(--glass-border) py-4">
    <h3 className="mb-2 text-sm font-bold">{title}</h3>
    {children}
  </section>
}

export default function CustomerPanel({ chat, lead, order, quote, notes, emptyReason }) {
  if (!chat && !lead) return <p className="p-4 text-sm text-[var(--text-muted)]">{emptyReason || 'Selecciona un chat para ver su ficha.'}</p>
  const fields = [
    ['Empresa', lead?.company],
    ['Teléfono', lead?.phone && chatLabel({ name: lead.phone })],
    ['Correo', lead?.email],
    ['Etapa', STAGES[lead?.stage]?.l || lead?.stage],
    ['Puntuación', lead?.score],
  ].filter(([, value]) => value != null && value !== '')
  const amount = value => typeof value === 'number' ? value.toLocaleString('es-CL') : null

  return <div className="px-4 text-sm [overflow-wrap:anywhere]">
    <div className="flex flex-col items-start gap-3 py-5">
      <div className="hairline rounded-full p-3 text-[var(--text-muted)]"><ContactRound size={24} strokeWidth={1.4} /></div>
      <p className="text-lg font-bold leading-tight">{chatLabel({ ...chat, name: lead?.name || chat?.name })}</p>
    </div>
    {fields.length > 0 && <Section title="Contacto">
      <dl className="space-y-2">{fields.map(([label, value]) => <div key={label}>
        <dt className="text-xs text-[var(--text-muted)]">{label}</dt><dd>{value}</dd>
      </div>)}</dl>
    </Section>}
    {order && <Section title="Pedido"><p>{order.pregunta}</p>
      {order.reason && <p className="mt-1 text-[var(--text-muted)]">{order.reason}</p>}
    </Section>}
    {quote && <Section title="Presupuesto">
      {quote.lines?.map(line => <div key={line.id} className="mb-2 flex justify-between gap-2">
        <span>{line.qty != null && line.qty + ' × '}{line.name}</span>
        <span className="shrink-0 tabular-nums">{amount(line.subtotal)}</span>
      </div>)}
      {!quote.shipping_pending && quote.iva != null && <p className="mb-2 flex justify-between text-[var(--text-muted)]"><span>IVA</span><span className="tabular-nums">{amount(quote.iva)}</span></p>}
      {quote.total != null && <p className="flex justify-between gap-2 font-bold"><span>{quote.shipping_pending ? 'Subtotal productos' : 'Total'}</span>
        <span className="tabular-nums">{amount(quote.total)} {quote.currency}</span></p>}
      {quote.shipping_pending && <p className="mt-1 text-xs text-[var(--text-muted)]">Despacho por cotizar</p>}
    </Section>}
    <Section title="Notas"><p className="whitespace-pre-wrap text-[var(--text-muted)]">{notes || 'Sin notas disponibles para este chat.'}</p></Section>
  </div>
}
