// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Popover as PopoverPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
function PopoverImpl({
  ...props
}) {
  return <PopoverPrimitive.Root data-slot="popover" {...props} />;
}
function PopoverTriggerImpl({
  ...props
}) {
  return <PopoverPrimitive.Trigger data-slot="popover-trigger" {...props} />;
}
function PopoverContentImpl({
  className,
  align = "center",
  sideOffset = 4,
  ...props
}) {
  return <PopoverPrimitive.Portal>
      <PopoverPrimitive.Content
    data-slot="popover-content"
    align={align}
    sideOffset={sideOffset}
    className={cn(
      "neu-ground neu-overlay neu-overlay-motion z-50 flex w-72 flex-col gap-4 origin-(--radix-popover-content-transform-origin) rounded-[calc(var(--neu-radius)*0.75)] p-4 outline-hidden",
      className
    )}
    {...props}
  />
    </PopoverPrimitive.Portal>;
}
function PopoverAnchorImpl({
  ...props
}) {
  return <PopoverPrimitive.Anchor data-slot="popover-anchor" {...props} />;
}
function PopoverHeaderImpl({ className, ...props }) {
  return <div
    data-slot="popover-header"
    className={cn("flex flex-col gap-1 text-sm", className)}
    {...props}
  />;
}
function PopoverTitleImpl({ className, ...props }) {
  return <div
    data-slot="popover-title"
    className={cn("font-medium", className)}
    {...props}
  />;
}
function PopoverDescriptionImpl({
  className,
  ...props
}) {
  return <p
    data-slot="popover-description"
    className={cn("text-(--neu-text-muted)", className)}
    {...props}
  />;
}
export {
  Popover,
  PopoverAnchor,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Popover = React.forwardRef(function Popover(props, ref) {
  return PopoverImpl(ref ? { ...props, ref } : props)
})
const PopoverTrigger = React.forwardRef(function PopoverTrigger(props, ref) {
  return PopoverTriggerImpl(ref ? { ...props, ref } : props)
})
const PopoverContent = React.forwardRef(function PopoverContent(props, ref) {
  return PopoverContentImpl(ref ? { ...props, ref } : props)
})
const PopoverAnchor = React.forwardRef(function PopoverAnchor(props, ref) {
  return PopoverAnchorImpl(ref ? { ...props, ref } : props)
})
const PopoverHeader = React.forwardRef(function PopoverHeader(props, ref) {
  return PopoverHeaderImpl(ref ? { ...props, ref } : props)
})
const PopoverTitle = React.forwardRef(function PopoverTitle(props, ref) {
  return PopoverTitleImpl(ref ? { ...props, ref } : props)
})
const PopoverDescription = React.forwardRef(function PopoverDescription(props, ref) {
  return PopoverDescriptionImpl(ref ? { ...props, ref } : props)
})
