// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Collapsible as CollapsiblePrimitive } from "radix-ui";
function CollapsibleImpl({
  ...props
}) {
  return <CollapsiblePrimitive.Root data-slot="collapsible" {...props} />;
}
function CollapsibleTriggerImpl({
  ...props
}) {
  return <CollapsiblePrimitive.CollapsibleTrigger
    data-slot="collapsible-trigger"
    {...props}
  />;
}
function CollapsibleContentImpl({
  ...props
}) {
  return <CollapsiblePrimitive.CollapsibleContent
    data-slot="collapsible-content"
    {...props}
  />;
}
export {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Collapsible = React.forwardRef(function Collapsible(props, ref) {
  return CollapsibleImpl(ref ? { ...props, ref } : props)
})
const CollapsibleTrigger = React.forwardRef(function CollapsibleTrigger(props, ref) {
  return CollapsibleTriggerImpl(ref ? { ...props, ref } : props)
})
const CollapsibleContent = React.forwardRef(function CollapsibleContent(props, ref) {
  return CollapsibleContentImpl(ref ? { ...props, ref } : props)
})
