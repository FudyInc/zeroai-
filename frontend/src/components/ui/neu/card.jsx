// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
import { cva } from "class-variance-authority";
import { cn } from "@/lib/utils";
const cardVariants = cva(
  "group/card flex flex-col gap-(--card-spacing) py-(--card-spacing) [--card-spacing:--spacing(6)] has-[>img:first-child]:pt-0 data-[size=sm]:[--card-spacing:--spacing(4)] *:[img:first-child]:rounded-t-(--neu-radius) *:[img:last-child]:rounded-b-(--neu-radius)",
  {
    variants: {
      surface: {
        raised: "neu",
        well: "neu-ground relative rounded-(--neu-radius)"
      }
    },
    defaultVariants: {
      surface: "raised"
    }
  }
);
function CardImpl({
  className,
  surface = "raised",
  size = "default",
  children,
  ...props
}) {
  return <div
    data-slot="card"
    data-surface={surface}
    data-size={size}
    className={cn(cardVariants({ surface, className }))}
    {...props}
  >
      {children}
      {surface === "well" && /* inset shade must paint over children (cover images included), so
     the well is a transparent positioned overlay, not a root shadow */
  <div
    aria-hidden
    data-slot="card-well"
    className="neu-pressed pointer-events-none absolute inset-0 rounded-[inherit] bg-transparent"
  />}
    </div>;
}
function CardHeaderImpl({ className, ...props }) {
  return <div
    data-slot="card-header"
    className={cn(
      "@container/card-header grid auto-rows-min items-start gap-2 px-(--card-spacing) has-data-[slot=card-action]:grid-cols-[1fr_auto] has-data-[slot=card-description]:grid-rows-[auto_auto] [.border-b]:pb-(--card-spacing)",
      className
    )}
    {...props}
  />;
}
function CardTitleImpl({ className, ...props }) {
  return <div
    data-slot="card-title"
    className={cn(
      "leading-none font-semibold group-data-[size=sm]/card:text-sm",
      className
    )}
    {...props}
  />;
}
function CardDescriptionImpl({ className, ...props }) {
  return <div
    data-slot="card-description"
    className={cn("text-sm text-(--neu-text-muted)", className)}
    {...props}
  />;
}
function CardActionImpl({ className, ...props }) {
  return <div
    data-slot="card-action"
    className={cn(
      "col-start-2 row-span-2 row-start-1 self-start justify-self-end",
      className
    )}
    {...props}
  />;
}
function CardContentImpl({ className, ...props }) {
  return <div
    data-slot="card-content"
    className={cn("px-(--card-spacing)", className)}
    {...props}
  />;
}
function CardFooterImpl({ className, ...props }) {
  return <div
    data-slot="card-footer"
    className={cn(
      "flex items-center px-(--card-spacing) [.border-t]:pt-(--card-spacing)",
      className
    )}
    {...props}
  />;
}
export {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  cardVariants
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Card = React.forwardRef(function Card(props, ref) {
  return CardImpl(ref ? { ...props, ref } : props)
})
const CardHeader = React.forwardRef(function CardHeader(props, ref) {
  return CardHeaderImpl(ref ? { ...props, ref } : props)
})
const CardTitle = React.forwardRef(function CardTitle(props, ref) {
  return CardTitleImpl(ref ? { ...props, ref } : props)
})
const CardDescription = React.forwardRef(function CardDescription(props, ref) {
  return CardDescriptionImpl(ref ? { ...props, ref } : props)
})
const CardAction = React.forwardRef(function CardAction(props, ref) {
  return CardActionImpl(ref ? { ...props, ref } : props)
})
const CardContent = React.forwardRef(function CardContent(props, ref) {
  return CardContentImpl(ref ? { ...props, ref } : props)
})
const CardFooter = React.forwardRef(function CardFooter(props, ref) {
  return CardFooterImpl(ref ? { ...props, ref } : props)
})
