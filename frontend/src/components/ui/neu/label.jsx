// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Label as LabelPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
function LabelImpl({
  className,
  ...props
}) {
  return <LabelPrimitive.Root
    data-slot="label"
    className={cn(
      "flex items-center gap-2 text-sm leading-none font-medium select-none group-data-[disabled=true]:pointer-events-none group-data-[disabled=true]:opacity-50 peer-disabled:cursor-not-allowed peer-disabled:opacity-50",
      className
    )}
    {...props}
  />;
}
export {
  Label
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Label = React.forwardRef(function Label(props, ref) {
  return LabelImpl(ref ? { ...props, ref } : props)
})
