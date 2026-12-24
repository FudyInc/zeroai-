// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Tooltip as TooltipPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
function TooltipProviderImpl({
  delayDuration = 0,
  ...props
}) {
  return <TooltipPrimitive.Provider
    data-slot="tooltip-provider"
    delayDuration={delayDuration}
    {...props}
  />;
}
function TooltipImpl({
  ...props
}) {
  return <TooltipProvider>
      <TooltipPrimitive.Root data-slot="tooltip" {...props} />
    </TooltipProvider>;
}
function TooltipTriggerImpl({
  ...props
}) {
  return <TooltipPrimitive.Trigger data-slot="tooltip-trigger" {...props} />;
}
function TooltipContentImpl({
  className,
  sideOffset = 6,
  children,
  ...props
}) {
  return <TooltipPrimitive.Portal>
      <TooltipPrimitive.Content
    data-slot="tooltip-content"
    sideOffset={sideOffset}
    className={cn(
      "neu-ground neu-overlay neu-overlay-motion z-50 w-fit max-w-xs origin-(--radix-tooltip-content-transform-origin) rounded-[calc(var(--neu-radius)*0.5)] px-3 py-1.5 text-xs text-balance",
      className
    )}
    {...props}
  >
        {children}
        <TooltipPrimitive.Arrow className="z-50 size-2.5 translate-y-[calc(-50%_-_2px)] rotate-45 rounded-[2px] bg-(--neu-surface) fill-(--neu-surface)" />
      </TooltipPrimitive.Content>
    </TooltipPrimitive.Portal>;
}
export {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const TooltipProvider = React.forwardRef(function TooltipProvider(props, ref) {
  return TooltipProviderImpl(ref ? { ...props, ref } : props)
})
const Tooltip = React.forwardRef(function Tooltip(props, ref) {
  return TooltipImpl(ref ? { ...props, ref } : props)
})
const TooltipTrigger = React.forwardRef(function TooltipTrigger(props, ref) {
  return TooltipTriggerImpl(ref ? { ...props, ref } : props)
})
const TooltipContent = React.forwardRef(function TooltipContent(props, ref) {
  return TooltipContentImpl(ref ? { ...props, ref } : props)
})
