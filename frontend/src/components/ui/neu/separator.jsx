// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Separator as SeparatorPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
function SeparatorImpl({
  className,
  orientation = "horizontal",
  decorative = true,
  ...props
}) {
  return <SeparatorPrimitive.Root
    data-slot="separator"
    decorative={decorative}
    orientation={orientation}
    className={cn(
      "neu-line shrink-0 data-[orientation=horizontal]:w-full data-[orientation=vertical]:h-full",
      className
    )}
    {...props}
  />;
}
export {
  Separator
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Separator = React.forwardRef(function Separator(props, ref) {
  return SeparatorImpl(ref ? { ...props, ref } : props)
})
