import { ArrowRight, Ban, Maximize2, MessageCircle } from 'lucide-react'
import { Tooltip, TooltipContent, TooltipTrigger } from './ui/tooltip'
import { STAGES } from '../lib/util'
import { chatDeLead, etapaDescarte, siguienteEtapa } from '../lib/pipeline-vista'

/* Acciones rápidas de una tarjeta del Pipeline: actuar sin entrar al detalle.
 *
 * Va superpuesta en la esquina de la tarjeta (no ocupa espacio en el flujo: aparecer
 * no mueve nada) y se ve con hover o cuando el foco del teclado está dentro de la
 * tarjeta (`group-focus-within`). Los clics se cortan aquí para que no abran el
 * detalle; arrastrar partiendo de un botón sigue arrastrando la tarjeta, como desde
 * cualquier otro punto de ella.
 *
 * Qué se ofrece lo decide lib/pipeline-vista.js; esto solo dibuja y avisa.
 */
export default function PipelineCardActions({ lead, nombre, ocupado, onChat, onMover, onDetalle }) {
  const chat = chatDeLead(lead)
  const siguiente = siguienteEtapa(lead.stage)
  const descarte = etapaDescarte(lead.stage)

  const acciones = [
    chat && { key: 'chat', icon: MessageCircle, label: 'Abrir chat', run: () => onChat(chat) },
    siguiente && {
      key: 'avanzar', icon: ArrowRight, label: `Avanzar a ${STAGES[siguiente].l}`,
      run: () => onMover(siguiente), mueve: true,
    },
    descarte && {
      key: 'descartar', icon: Ban, label: `Descartar (a ${STAGES[descarte].l})`,
      run: () => onMover(descarte), mueve: true, peligro: true,
    },
    { key: 'detalle', icon: Maximize2, label: 'Ver detalle', run: onDetalle },
  ].filter(Boolean)

  const cortar = (e) => e.stopPropagation()

  return (
    <div
      role="toolbar"
      aria-label={`Acciones de ${nombre}`}
      onClick={cortar}
      className="glass-strong absolute right-2 top-2 z-10 flex items-center gap-0.5 rounded-full border border-champagne/60 p-0.5 shadow-[0_8px_22px_-12px_rgba(44,53,41,0.35)] opacity-0 pointer-events-none translate-y-0.5 transition-[opacity,transform] duration-150 group-hover:opacity-100 group-hover:pointer-events-auto group-hover:translate-y-0 group-focus-within:opacity-100 group-focus-within:pointer-events-auto group-focus-within:translate-y-0"
    >
      {acciones.map(({ key, icon: Icon, label, run, mueve, peligro }) => (
        <Tooltip key={key}>
          <TooltipTrigger asChild>
            <button
              type="button"
              onPointerDown={cortar}
              onClick={(e) => { e.stopPropagation(); run() }}
              disabled={mueve && ocupado}
              aria-label={`${label}: ${nombre}`}
              className={
                'focus-ring grid h-7 w-7 place-items-center rounded-full text-zinc-500 transition-colors disabled:opacity-40 disabled:cursor-wait ' +
                (peligro ? 'hover:bg-rose-500/10 hover:text-rose-600' : 'hover:bg-zinc-900/5 hover:text-zinc-900 dark:hover:bg-white/10 dark:hover:text-zinc-900')
              }
            >
              <Icon size={14} aria-hidden="true" />
            </button>
          </TooltipTrigger>
          <TooltipContent side="top">{label}</TooltipContent>
        </Tooltip>
      ))}
    </div>
  )
}
