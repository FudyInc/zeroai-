import { useState } from 'react'
import { Check, ChevronDown } from 'lucide-react'
import { readinessChips, readinessMissing } from './tabs'

/* Estado de preparación en una fila: un chip por requisito, y en los que faltan
   la acción que lo resuelve. Si ficha, reglas y número están listos, la fila se
   pliega a una línea (precios es opcional y no la abre). */
export default function ReadinessStrip({ readinessQ, onAction }) {
  const [expanded, setExpanded] = useState(false)
  if (readinessQ.isError) {
    return (
      <div className="wa-ready-strip is-error" role="status">
        No se pudo consultar la preparación. <button type="button" className="underline" onClick={() => readinessQ.refetch()}>Reintentar</button>
      </div>
    )
  }
  if (readinessQ.isLoading || !readinessQ.data) return null
  const chips = readinessChips(readinessQ.data)
  const missing = readinessMissing(readinessQ.data)
  const open = missing || expanded
  return (
    <div className={'wa-ready-strip' + (missing ? '' : ' is-ready')} role="group" aria-label="Estado de preparación">
      {missing ? (
        <span className="wa-ready-title"><span className="wa-status-dot" />Falta preparar</span>
      ) : (
        <button type="button" className="wa-ready-title" aria-expanded={expanded} onClick={() => setExpanded((v) => !v)}>
          <span className="wa-status-dot is-ready" />
          Preparación completa
          <ChevronDown size={14} className={'wa-advanced-chevron' + (expanded ? ' is-open' : '')} />
        </button>
      )}
      {open && (
        <ul className="wa-ready-chips">
          {chips.map((c) => (
            <li key={c.key} className={'wa-ready-chip' + (c.done ? ' is-done' : '')}>
              {c.done ? <Check size={13} /> : <span className="wa-ready-mark" aria-hidden="true" />}
              <span>{c.label}{!c.required && !c.done ? ' (opcional)' : ''}</span>
              {!c.done && (
                <button type="button" className="wa-ready-action" onClick={() => onAction(c.key)}>{c.action}</button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
