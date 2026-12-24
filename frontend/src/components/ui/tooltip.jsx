import { Tooltip as NeuTooltip } from './neu/tooltip'

/* Tooltip del pack neu (cada Tooltip trae su Provider: se usa suelto). Retardo de
   250 ms como antes: sin él, aparecen al solo pasar el mouse. */
export function Tooltip({ delayDuration = 250, ...props }) {
  return <NeuTooltip delayDuration={delayDuration} {...props} />
}
export { TooltipProvider, TooltipTrigger, TooltipContent } from './neu/tooltip'
