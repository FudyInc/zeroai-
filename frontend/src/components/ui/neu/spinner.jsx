// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
import { Loader2Icon } from "lucide-react";
import { cn } from "@/lib/utils";
function SpinnerImpl({
  className,
  "aria-label": label = "Cargando",
  ...props
}) {
  return <span
    data-slot="spinner"
    role="status"
    aria-label={label}
    className="inline-flex shrink-0 animate-spin motion-reduce:[animation-duration:3s]"
  >
      <Loader2Icon
    aria-hidden
    className={cn("size-4 text-(--neu-text-muted)", className)}
    {...props}
  />
    </span>;
}
export {
  Spinner
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Spinner = React.forwardRef(function Spinner(props, ref) {
  return SpinnerImpl(ref ? { ...props, ref } : props)
})
