// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Accordion as AccordionPrimitive } from "radix-ui";
import { ChevronDownIcon } from "lucide-react";
import { cn } from "@/lib/utils";
function AccordionImpl({
  ...props
}) {
  return <AccordionPrimitive.Root data-slot="accordion" {...props} />;
}
function AccordionItemImpl({
  className,
  ...props
}) {
  return <AccordionPrimitive.Item
    data-slot="accordion-item"
    className={cn("neu-line-b last:[background-image:none]", className)}
    {...props}
  />;
}
function AccordionTriggerImpl({
  className,
  children,
  ...props
}) {
  return <AccordionPrimitive.Header className="flex">
      <AccordionPrimitive.Trigger
    data-slot="accordion-trigger"
    className={cn(
      "flex flex-1 items-start justify-between gap-4 rounded-[calc(var(--neu-radius)*0.5)] px-2 py-4 text-start text-sm font-medium transition-colors hover:bg-[color-mix(in_oklab,var(--neu-text)_6%,transparent)] focus-visible:outline-solid focus-visible:outline-(length:--neu-ring-width) focus-visible:outline-offset-(--neu-ring-offset) focus-visible:outline-[color:var(--neu-ring)] disabled:pointer-events-none disabled:opacity-50 motion-reduce:transition-none [&[data-state=open]>svg]:rotate-180",
      className
    )}
    {...props}
  >
        {children}
        <ChevronDownIcon
    data-slot="accordion-trigger-icon"
    className="pointer-events-none size-4 shrink-0 translate-y-0.5 text-(--neu-text-muted) transition-transform duration-200 motion-reduce:transition-none"
  />
      </AccordionPrimitive.Trigger>
    </AccordionPrimitive.Header>;
}
function AccordionContentImpl({
  className,
  children,
  ...props
}) {
  return <AccordionPrimitive.Content
    data-slot="accordion-content"
    className="overflow-hidden text-sm data-[state=closed]:animate-accordion-up data-[state=open]:animate-accordion-down motion-reduce:data-[state=closed]:animate-none motion-reduce:data-[state=open]:animate-none"
    {...props}
  >
      <div
    className={cn(
      "px-2 pt-0 pb-4 [&_a]:underline [&_a]:underline-offset-3 [&_a]:hover:text-(--neu-text) [&_p:not(:last-child)]:mb-4",
      className
    )}
  >
        {children}
      </div>
    </AccordionPrimitive.Content>;
}
export {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Accordion = React.forwardRef(function Accordion(props, ref) {
  return AccordionImpl(ref ? { ...props, ref } : props)
})
const AccordionItem = React.forwardRef(function AccordionItem(props, ref) {
  return AccordionItemImpl(ref ? { ...props, ref } : props)
})
const AccordionTrigger = React.forwardRef(function AccordionTrigger(props, ref) {
  return AccordionTriggerImpl(ref ? { ...props, ref } : props)
})
const AccordionContent = React.forwardRef(function AccordionContent(props, ref) {
  return AccordionContentImpl(ref ? { ...props, ref } : props)
})
