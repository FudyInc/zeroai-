// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  MoreHorizontalIcon
} from "lucide-react";
import { cn } from "@/lib/utils";
import { buttonVariants } from "@/components/ui/neu/button";
function PaginationImpl({ className, ...props }) {
  return <nav
    role="navigation"
    aria-label="pagination"
    data-slot="pagination"
    className={cn("mx-auto flex w-full justify-center", className)}
    {...props}
  />;
}
function PaginationContentImpl({
  className,
  ...props
}) {
  return <ul
    data-slot="pagination-content"
    className={cn("flex flex-row items-center gap-1.5", className)}
    {...props}
  />;
}
function PaginationItemImpl({ ...props }) {
  return <li data-slot="pagination-item" {...props} />;
}
function PaginationLinkImpl({
  className,
  isActive,
  size = "icon",
  variant = "ghost",
  ...props
}) {
  return <a
    aria-current={isActive ? "page" : void 0}
    data-slot="pagination-link"
    data-active={isActive}
    className={cn(
      buttonVariants({ variant, size }),
      "neu-state-sink tabular-nums aria-disabled:pointer-events-none aria-disabled:text-(--neu-text-muted) aria-disabled:opacity-50 aria-disabled:[--neu-alpha:0] aria-[current=page]:text-(--neu-knob-ink) aria-[current=page]:[--neu-alpha:inherit]",
      className
    )}
    {...props}
  />;
}
function PaginationPreviousImpl({
  className,
  text = "Anterior",
  ...props
}) {
  return <PaginationLink
    aria-label="Ir a la página anterior"
    size="default"
    variant="default"
    className={cn("gap-1", className)}
    {...props}
  >
      <ChevronLeftIcon className="scale-x-(--neu-dir)" />
      <span className="hidden sm:block">{text}</span>
    </PaginationLink>;
}
function PaginationNextImpl({
  className,
  text = "Siguiente",
  ...props
}) {
  return <PaginationLink
    aria-label="Ir a la página siguiente"
    size="default"
    variant="default"
    className={cn("gap-1", className)}
    {...props}
  >
      <span className="hidden sm:block">{text}</span>
      <ChevronRightIcon className="scale-x-(--neu-dir)" />
    </PaginationLink>;
}
function PaginationEllipsisImpl({
  className,
  ...props
}) {
  return <span
    data-slot="pagination-ellipsis"
    className={cn(
      "flex size-9 items-center justify-center text-(--neu-text-muted)",
      className
    )}
    {...props}
  >
      <MoreHorizontalIcon aria-hidden className="size-4" />
      <span className="sr-only">Más páginas</span>
    </span>;
}
export {
  Pagination,
  PaginationContent,
  PaginationEllipsis,
  PaginationItem,
  PaginationLink,
  PaginationNext,
  PaginationPrevious
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Pagination = React.forwardRef(function Pagination(props, ref) {
  return PaginationImpl(ref ? { ...props, ref } : props)
})
const PaginationContent = React.forwardRef(function PaginationContent(props, ref) {
  return PaginationContentImpl(ref ? { ...props, ref } : props)
})
const PaginationItem = React.forwardRef(function PaginationItem(props, ref) {
  return PaginationItemImpl(ref ? { ...props, ref } : props)
})
const PaginationLink = React.forwardRef(function PaginationLink(props, ref) {
  return PaginationLinkImpl(ref ? { ...props, ref } : props)
})
const PaginationPrevious = React.forwardRef(function PaginationPrevious(props, ref) {
  return PaginationPreviousImpl(ref ? { ...props, ref } : props)
})
const PaginationNext = React.forwardRef(function PaginationNext(props, ref) {
  return PaginationNextImpl(ref ? { ...props, ref } : props)
})
const PaginationEllipsis = React.forwardRef(function PaginationEllipsis(props, ref) {
  return PaginationEllipsisImpl(ref ? { ...props, ref } : props)
})
