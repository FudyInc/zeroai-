// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
import { cn } from "@/lib/utils";
function InputImpl({ className, type, ...props }) {
  return <input
    type={type}
    data-slot="input"
    className={cn(
      "neu-pressed neu-field neu-concave h-9 w-full min-w-0 px-3.5 py-1 text-base [--neu-depth:0.33] selection:bg-(--neu-ring) selection:text-(--neu-surface) file:inline-flex file:h-7 file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-current placeholder:text-(--neu-text-muted) disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-2 aria-invalid:border-destructive md:text-sm",
      className
    )}
    {...props}
  />;
}
export {
  Input
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Input = React.forwardRef(function Input(props, ref) {
  return InputImpl(ref ? { ...props, ref } : props)
})
