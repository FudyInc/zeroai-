// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { ScrollArea as ScrollAreaPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
function ScrollAreaImpl({
  className,
  children,
  ...props
}) {
  return <ScrollAreaPrimitive.Root
    data-slot="scroll-area"
    className={cn("relative", className)}
    {...props}
  >
      <ScrollAreaPrimitive.Viewport
    data-slot="scroll-area-viewport"
    tabIndex={0}
    className="size-full rounded-[inherit] focus-visible:outline-solid focus-visible:outline-(length:--neu-ring-width) focus-visible:outline-offset-(--neu-ring-offset) focus-visible:outline-[color:var(--neu-ring,currentColor)]"
  >
        {children}
      </ScrollAreaPrimitive.Viewport>
      <ScrollBar />
      <ScrollAreaPrimitive.Corner />
    </ScrollAreaPrimitive.Root>;
}
function ScrollBarImpl({
  className,
  orientation = "vertical",
  ...props
}) {
  return <ScrollAreaPrimitive.ScrollAreaScrollbar
    data-slot="scroll-area-scrollbar"
    orientation={orientation}
    className={cn(
      "flex touch-none p-px transition-colors select-none",
      orientation === "vertical" && "h-full w-2.5 border-s border-s-transparent",
      orientation === "horizontal" && "h-2.5 flex-col border-t border-t-transparent",
      className
    )}
    {...props}
  >
      <ScrollAreaPrimitive.ScrollAreaThumb
    data-slot="scroll-area-thumb"
    className="relative flex-1 rounded-full bg-[color-mix(in_oklab,var(--neu-text)_20%,transparent)]"
  />
    </ScrollAreaPrimitive.ScrollAreaScrollbar>;
}
export {
  ScrollArea,
  ScrollBar
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const ScrollArea = React.forwardRef(function ScrollArea(props, ref) {
  return ScrollAreaImpl(ref ? { ...props, ref } : props)
})
const ScrollBar = React.forwardRef(function ScrollBar(props, ref) {
  return ScrollBarImpl(ref ? { ...props, ref } : props)
})
