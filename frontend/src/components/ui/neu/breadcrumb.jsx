// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
import { Slot as SlotPrimitive } from "radix-ui";
import { ChevronRight, MoreHorizontal } from "lucide-react";
import { cn } from "@/lib/utils";
function BreadcrumbImpl({ ...props }) {
  return <nav aria-label="breadcrumb" data-slot="breadcrumb" {...props} />;
}
function BreadcrumbListImpl({ className, ...props }) {
  return <ol
    data-slot="breadcrumb-list"
    className={cn(
      "flex flex-wrap items-center gap-1.5 text-sm break-words text-(--neu-text-muted) sm:gap-2.5",
      className
    )}
    {...props}
  />;
}
function BreadcrumbItemImpl({ className, ...props }) {
  return <li
    data-slot="breadcrumb-item"
    className={cn("inline-flex items-center gap-1.5", className)}
    {...props}
  />;
}
function BreadcrumbLinkImpl({
  asChild,
  className,
  ...props
}) {
  const Comp = asChild ? SlotPrimitive.Slot : "a";
  return <Comp
    data-slot="breadcrumb-link"
    className={cn(
      "rounded-xs transition-colors hover:text-(--neu-text) focus-visible:outline-solid focus-visible:outline-(length:--neu-ring-width) focus-visible:outline-offset-(--neu-ring-offset) focus-visible:outline-[color:var(--neu-ring,currentColor)] motion-reduce:transition-none",
      className
    )}
    {...props}
  />;
}
function BreadcrumbPageImpl({ className, ...props }) {
  return <span
    data-slot="breadcrumb-page"
    role="link"
    aria-disabled="true"
    aria-current="page"
    className={cn("font-normal text-(--neu-text)", className)}
    {...props}
  />;
}
function BreadcrumbSeparatorImpl({
  children,
  className,
  ...props
}) {
  return <li
    data-slot="breadcrumb-separator"
    role="presentation"
    aria-hidden="true"
    className={cn("[&>svg]:size-3.5", className)}
    {...props}
  >
      {children ?? <ChevronRight className="scale-x-(--neu-dir)" />}
    </li>;
}
function BreadcrumbEllipsisImpl({
  className,
  ...props
}) {
  return <span
    data-slot="breadcrumb-ellipsis"
    role="presentation"
    className={cn("flex size-9 items-center justify-center", className)}
    {...props}
  >
      <MoreHorizontal aria-hidden className="size-4" />
      <span className="sr-only">Más</span>
    </span>;
}
export {
  Breadcrumb,
  BreadcrumbEllipsis,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Breadcrumb = React.forwardRef(function Breadcrumb(props, ref) {
  return BreadcrumbImpl(ref ? { ...props, ref } : props)
})
const BreadcrumbList = React.forwardRef(function BreadcrumbList(props, ref) {
  return BreadcrumbListImpl(ref ? { ...props, ref } : props)
})
const BreadcrumbItem = React.forwardRef(function BreadcrumbItem(props, ref) {
  return BreadcrumbItemImpl(ref ? { ...props, ref } : props)
})
const BreadcrumbLink = React.forwardRef(function BreadcrumbLink(props, ref) {
  return BreadcrumbLinkImpl(ref ? { ...props, ref } : props)
})
const BreadcrumbPage = React.forwardRef(function BreadcrumbPage(props, ref) {
  return BreadcrumbPageImpl(ref ? { ...props, ref } : props)
})
const BreadcrumbSeparator = React.forwardRef(function BreadcrumbSeparator(props, ref) {
  return BreadcrumbSeparatorImpl(ref ? { ...props, ref } : props)
})
const BreadcrumbEllipsis = React.forwardRef(function BreadcrumbEllipsis(props, ref) {
  return BreadcrumbEllipsisImpl(ref ? { ...props, ref } : props)
})
