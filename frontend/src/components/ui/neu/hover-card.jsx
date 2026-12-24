// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { HoverCard as HoverCardPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
function HoverCardImpl({
  ...props
}) {
  return <HoverCardPrimitive.Root data-slot="hover-card" {...props} />;
}
function HoverCardTriggerImpl({
  ...props
}) {
  return <HoverCardPrimitive.Trigger data-slot="hover-card-trigger" {...props} />;
}
function HoverCardContentImpl({
  className,
  align = "center",
  sideOffset = 4,
  ...props
}) {
  return <HoverCardPrimitive.Portal data-slot="hover-card-portal">
      <HoverCardPrimitive.Content
    data-slot="hover-card-content"
    align={align}
    sideOffset={sideOffset}
    className={cn(
      "neu-ground neu-overlay neu-overlay-motion z-50 w-64 origin-(--radix-hover-card-content-transform-origin) rounded-[calc(var(--neu-radius)*0.75)] p-4 outline-hidden",
      className
    )}
    {...props}
  />
    </HoverCardPrimitive.Portal>;
}
export {
  HoverCard,
  HoverCardContent,
  HoverCardTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const HoverCard = React.forwardRef(function HoverCard(props, ref) {
  return HoverCardImpl(ref ? { ...props, ref } : props)
})
const HoverCardTrigger = React.forwardRef(function HoverCardTrigger(props, ref) {
  return HoverCardTriggerImpl(ref ? { ...props, ref } : props)
})
const HoverCardContent = React.forwardRef(function HoverCardContent(props, ref) {
  return HoverCardContentImpl(ref ? { ...props, ref } : props)
})
