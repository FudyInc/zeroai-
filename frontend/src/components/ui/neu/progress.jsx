// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Progress as ProgressPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
function ProgressImpl({
  className,
  value,
  ...props
}) {
  return <ProgressPrimitive.Root
    data-slot="progress"
    value={value}
    className={cn(
      "neu-pressed neu-concave relative h-3.5 w-full rounded-full [--neu-depth:0.25] [--neu-radius:999px]",
      className
    )}
    {...props}
  >
      <ProgressPrimitive.Indicator
    data-slot="progress-indicator"
    className="neu h-full rounded-full bg-(--neu-ring) [--neu-depth:0.125] [--neu-radius:999px] [transition:width_var(--neu-ease-release)] motion-reduce:[transition:none]"
    style={{ width: `${Math.min(100, Math.max(0, value || 0))}%` }}
  />
    </ProgressPrimitive.Root>;
}
export {
  Progress
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Progress = React.forwardRef(function Progress(props, ref) {
  return ProgressImpl(ref ? { ...props, ref } : props)
})
