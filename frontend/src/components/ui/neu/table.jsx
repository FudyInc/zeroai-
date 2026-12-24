// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { cn } from "@/lib/utils";
function TableImpl({ className, ...props }) {
  return <div
    data-slot="table-container"
    className="relative w-full overflow-x-auto"
  >
      <table
    data-slot="table"
    className={cn("w-full caption-bottom text-sm", className)}
    {...props}
  />
    </div>;
}
function TableHeaderImpl({ className, ...props }) {
  return <thead
    data-slot="table-header"
    className={cn("text-(--neu-text-muted)", className)}
    {...props}
  />;
}
function TableBodyImpl({ className, ...props }) {
  return <tbody
    data-slot="table-body"
    className={cn("[&_tr:last-child]:[background-image:none]", className)}
    {...props}
  />;
}
function TableFooterImpl({ className, ...props }) {
  return <tfoot
    data-slot="table-footer"
    className={cn(
      "neu-line-t bg-[color-mix(in_oklab,var(--neu-text)_4%,transparent)] font-medium [&>tr]:last:[background-image:none]",
      className
    )}
    {...props}
  />;
}
function TableRowImpl({ className, ...props }) {
  return <tr
    data-slot="table-row"
    className={cn(
      "neu-line-b transition-colors hover:bg-[color-mix(in_oklab,var(--neu-text)_6%,transparent)] has-aria-expanded:bg-[color-mix(in_oklab,var(--neu-text)_6%,transparent)] data-[state=selected]:bg-[color-mix(in_oklab,var(--neu-text)_10%,transparent)] motion-reduce:transition-none",
      className
    )}
    {...props}
  />;
}
function TableHeadImpl({ className, ...props }) {
  return <th
    data-slot="table-head"
    className={cn(
      "h-10 px-2 text-start align-middle font-medium whitespace-nowrap [&:has([role=checkbox])]:pe-0 [&>[role=checkbox]]:translate-y-[2px]",
      className
    )}
    {...props}
  />;
}
function TableCellImpl({ className, ...props }) {
  return <td
    data-slot="table-cell"
    className={cn(
      "p-2 align-middle whitespace-nowrap [&:has([role=checkbox])]:pe-0 [&>[role=checkbox]]:translate-y-[2px]",
      className
    )}
    {...props}
  />;
}
function TableCaptionImpl({
  className,
  ...props
}) {
  return <caption
    data-slot="table-caption"
    className={cn("mt-4 text-sm text-(--neu-text-muted)", className)}
    {...props}
  />;
}
export {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Table = React.forwardRef(function Table(props, ref) {
  return TableImpl(ref ? { ...props, ref } : props)
})
const TableHeader = React.forwardRef(function TableHeader(props, ref) {
  return TableHeaderImpl(ref ? { ...props, ref } : props)
})
const TableBody = React.forwardRef(function TableBody(props, ref) {
  return TableBodyImpl(ref ? { ...props, ref } : props)
})
const TableFooter = React.forwardRef(function TableFooter(props, ref) {
  return TableFooterImpl(ref ? { ...props, ref } : props)
})
const TableRow = React.forwardRef(function TableRow(props, ref) {
  return TableRowImpl(ref ? { ...props, ref } : props)
})
const TableHead = React.forwardRef(function TableHead(props, ref) {
  return TableHeadImpl(ref ? { ...props, ref } : props)
})
const TableCell = React.forwardRef(function TableCell(props, ref) {
  return TableCellImpl(ref ? { ...props, ref } : props)
})
const TableCaption = React.forwardRef(function TableCaption(props, ref) {
  return TableCaptionImpl(ref ? { ...props, ref } : props)
})
