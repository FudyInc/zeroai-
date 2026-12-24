// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
import { cn } from "@/lib/utils";
/* ZEROAI: el keyframe neu-skeleton-wave vive en index.css (React 18 no iza <style precedence>). */
function SkeletonImpl({ className, ...props }) {
  return <div
    data-slot="skeleton"
    className={cn(
      "neu-pressed relative overflow-hidden rounded-[calc(var(--neu-radius)/2)] [--neu-depth:0.25]",
      className
    )}
    {...props}
  >
      <div
    aria-hidden
    className="neu pointer-events-none absolute inset-y-0 start-0 w-2/5 rounded-full [--neu-depth:0.17] [animation:neu-skeleton-wave_2s_ease-in-out_infinite] motion-reduce:hidden"
  />
    </div>;
}
export {
  Skeleton
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Skeleton = React.forwardRef(function Skeleton(props, ref) {
  return SkeletonImpl(ref ? { ...props, ref } : props)
})
