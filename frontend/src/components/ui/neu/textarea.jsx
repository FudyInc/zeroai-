// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
import { cn } from "@/lib/utils";
function TextareaImpl({ className, ...props }) {
  return <textarea
    data-slot="textarea"
    className={cn(
      "neu-pressed neu-field neu-concave field-sizing-content flex min-h-16 w-full px-3.5 py-2 text-base [--neu-depth:0.33] selection:bg-(--neu-ring) selection:text-(--neu-surface) placeholder:text-(--neu-text-muted) disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-2 aria-invalid:border-destructive md:text-sm",
      className
    )}
    {...props}
  />;
}
export {
  Textarea
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Textarea = React.forwardRef(function Textarea(props, ref) {
  return TextareaImpl(ref ? { ...props, ref } : props)
})
