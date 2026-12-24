// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { RadioGroup as RadioGroupPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
import { capFaceClasses, capLiftSmClasses } from "@/components/ui/neu/knob";
function RadioGroupImpl({
  className,
  ...props
}) {
  return <RadioGroupPrimitive.Root
    data-slot="radio-group"
    className={cn("grid gap-3", className)}
    {...props}
  />;
}
function RadioGroupItemImpl({
  className,
  ...props
}) {
  return <RadioGroupPrimitive.Item
    data-slot="radio-group-item"
    className={cn(
      "neu-pressed neu-field neu-concave peer relative grid aspect-square size-6.5 shrink-0 cursor-pointer place-content-center rounded-full [--neu-depth:0.25] [--neu-radius:999px] after:absolute after:-inset-x-3 after:-inset-y-2 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-2 aria-invalid:border-destructive",
      className
    )}
    {...props}
  >
      <RadioGroupPrimitive.Indicator
    data-slot="radio-group-indicator"
    forceMount
    className={cn(
      capFaceClasses,
      capLiftSmClasses,
      "neu-rise block size-4 [--neu-knob:var(--neu-ring)]"
    )}
  />
    </RadioGroupPrimitive.Item>;
}
export {
  RadioGroup,
  RadioGroupItem
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const RadioGroup = React.forwardRef(function RadioGroup(props, ref) {
  return RadioGroupImpl(ref ? { ...props, ref } : props)
})
const RadioGroupItem = React.forwardRef(function RadioGroupItem(props, ref) {
  return RadioGroupItemImpl(ref ? { ...props, ref } : props)
})
