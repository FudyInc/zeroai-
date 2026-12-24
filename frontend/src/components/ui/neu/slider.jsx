// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
"use client";
import * as React from "react";
import { Slider as SliderPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
import { knobFaceClasses, knobLiftSmClasses } from "@/components/ui/neu/knob";
function SliderImpl({
  className,
  defaultValue,
  value,
  min = 0,
  max = 100,
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledBy,
  thumbLabels,
  ...props
}) {
  const _values = React.useMemo(
    () => Array.isArray(value) ? value : Array.isArray(defaultValue) ? defaultValue : [min, max],
    [value, defaultValue, min, max]
  );
  return <SliderPrimitive.Root
    data-slot="slider"
    defaultValue={defaultValue}
    value={value}
    min={min}
    max={max}
    className={cn(
      "relative flex w-full touch-none items-center select-none data-[disabled]:opacity-50 data-[orientation=vertical]:h-full data-[orientation=vertical]:min-h-44 data-[orientation=vertical]:w-auto data-[orientation=vertical]:flex-col",
      className
    )}
    {...props}
  >
      <SliderPrimitive.Track
    data-slot="slider-track"
    className="neu-pressed neu-concave relative grow rounded-full [--neu-depth:0.25] [--neu-radius:999px] data-[orientation=horizontal]:h-3.5 data-[orientation=horizontal]:w-full data-[orientation=vertical]:h-full data-[orientation=vertical]:w-3.5"
  >
        <SliderPrimitive.Range
    data-slot="slider-range"
    className="absolute rounded-full bg-(--neu-ring) data-[orientation=horizontal]:h-full data-[orientation=vertical]:w-full"
  />
      </SliderPrimitive.Track>
      {Array.from({ length: _values.length }, (_, index) => <SliderPrimitive.Thumb
    data-slot="slider-thumb"
    key={index}
    aria-label={thumbLabels?.[index] ?? thumbLabel(ariaLabel, index, _values.length)}
    aria-labelledby={thumbLabels?.[index] ? void 0 : ariaLabelledBy}
    className={cn(
      knobFaceClasses,
      knobLiftSmClasses,
      "relative block size-4.5 before:absolute before:top-1/2 before:left-1/2 before:size-1.5 before:-translate-1/2 before:rounded-full before:bg-(--neu-ring) after:absolute after:-inset-[5px] after:rounded-full after:content-[''] data-[disabled]:pointer-events-none"
    )}
  />)}
    </SliderPrimitive.Root>;
}
function thumbLabel(label, index, count) {
  if (!label || count === 1) return label;
  if (count === 2) return `${label}, ${index === 0 ? "minimum" : "maximum"}`;
  return `${label}, ${index + 1} of ${count}`;
}
export {
  Slider
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Slider = React.forwardRef(function Slider(props, ref) {
  return SliderImpl(ref ? { ...props, ref } : props)
})
