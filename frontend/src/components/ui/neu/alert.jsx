// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
import { cva } from "class-variance-authority";
import { cn } from "@/lib/utils";
const alertVariants = cva(
  "neu relative grid w-full grid-cols-[0_1fr] items-start gap-y-0.5 px-4 py-3 text-sm has-data-[slot=alert-action]:pe-18 has-[>svg]:grid-cols-[calc(var(--spacing)*4)_1fr] has-[>svg]:gap-x-3 [&>svg]:size-4 [&>svg]:translate-y-0.5 [&>svg]:text-current",
  {
    variants: {
      variant: {
        default: "",
        destructive: "text-destructive *:data-[slot=alert-description]:text-destructive [&>svg]:text-current"
      }
    },
    defaultVariants: {
      variant: "default"
    }
  }
);
function AlertImpl({
  className,
  variant,
  ...props
}) {
  return <div
    data-slot="alert"
    role="alert"
    className={cn(alertVariants({ variant }), className)}
    {...props}
  />;
}
function AlertTitleImpl({ className, ...props }) {
  return <div
    data-slot="alert-title"
    className={cn(
      "col-start-2 line-clamp-1 min-h-4 font-medium tracking-tight [&_a]:underline [&_a]:underline-offset-3 [&_a]:hover:text-(--neu-text)",
      className
    )}
    {...props}
  />;
}
function AlertDescriptionImpl({
  className,
  ...props
}) {
  return <div
    data-slot="alert-description"
    className={cn(
      "col-start-2 grid justify-items-start gap-1 text-sm text-(--neu-text-muted) [&_a]:underline [&_a]:underline-offset-3 [&_a]:hover:text-(--neu-text) [&_p]:leading-relaxed",
      className
    )}
    {...props}
  />;
}
function AlertActionImpl({ className, ...props }) {
  return <div
    data-slot="alert-action"
    className={cn("absolute end-3 top-2.5", className)}
    {...props}
  />;
}
export {
  Alert,
  AlertAction,
  AlertDescription,
  AlertTitle
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Alert = React.forwardRef(function Alert(props, ref) {
  return AlertImpl(ref ? { ...props, ref } : props)
})
const AlertTitle = React.forwardRef(function AlertTitle(props, ref) {
  return AlertTitleImpl(ref ? { ...props, ref } : props)
})
const AlertDescription = React.forwardRef(function AlertDescription(props, ref) {
  return AlertDescriptionImpl(ref ? { ...props, ref } : props)
})
const AlertAction = React.forwardRef(function AlertAction(props, ref) {
  return AlertActionImpl(ref ? { ...props, ref } : props)
})
