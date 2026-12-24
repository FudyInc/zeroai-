// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Dialog as SheetPrimitive } from "radix-ui";
import { XIcon } from "lucide-react";
import { cn } from "@/lib/utils";
function SheetImpl({ ...props }) {
  return <SheetPrimitive.Root data-slot="sheet" {...props} />;
}
function SheetTriggerImpl({
  ...props
}) {
  return <SheetPrimitive.Trigger data-slot="sheet-trigger" {...props} />;
}
function SheetCloseImpl({
  ...props
}) {
  return <SheetPrimitive.Close data-slot="sheet-close" {...props} />;
}
function SheetPortal({
  ...props
}) {
  return <SheetPrimitive.Portal data-slot="sheet-portal" {...props} />;
}
function SheetOverlay({
  className,
  ...props
}) {
  return <SheetPrimitive.Overlay
    data-slot="sheet-overlay"
    className={cn(
      "fixed inset-0 z-50 bg-[oklch(from_var(--neu-surface)_0.15_c_h/0.55)] data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 motion-reduce:data-[state=closed]:animate-none motion-reduce:data-[state=open]:animate-none",
      className
    )}
    {...props}
  />;
}
function SheetContentImpl({
  className,
  children,
  side = "right",
  showCloseButton = true,
  ...props
}) {
  return <SheetPortal>
      <SheetOverlay />
      <SheetPrimitive.Content
    data-slot="sheet-content"
    data-side={side}
    className={cn(
      "neu-ground neu-overlay-scrim fixed z-50 flex flex-col gap-4 data-[state=closed]:animate-out data-[state=closed]:duration-300 data-[state=open]:animate-in data-[state=open]:duration-500 motion-reduce:data-[state=closed]:animate-none motion-reduce:data-[state=open]:animate-none",
      // tw-animate's start and end slides use :dir(), which Lightning CSS rewrites to a :lang() list, so the sign comes from --neu-dir.
      side === "right" && "inset-y-0 end-0 h-full w-3/4 data-[state=closed]:slide-out-to-right-[calc(100%*var(--neu-dir))] data-[state=open]:slide-in-from-right-[calc(100%*var(--neu-dir))] sm:max-w-sm",
      side === "left" && "inset-y-0 start-0 h-full w-3/4 data-[state=closed]:slide-out-to-left-[calc(100%*var(--neu-dir))] data-[state=open]:slide-in-from-left-[calc(100%*var(--neu-dir))] sm:max-w-sm",
      side === "top" && "inset-x-0 top-0 h-auto data-[state=closed]:slide-out-to-top data-[state=open]:slide-in-from-top",
      side === "bottom" && "inset-x-0 bottom-0 h-auto data-[state=closed]:slide-out-to-bottom data-[state=open]:slide-in-from-bottom",
      className
    )}
    {...props}
  >
        {children}
        {showCloseButton && <SheetPrimitive.Close
    data-slot="sheet-close"
    className="absolute end-4 top-4 rounded-full opacity-70 transition-opacity after:absolute after:-inset-2 hover:opacity-100 focus-visible:outline-solid focus-visible:outline-(length:--neu-ring-width) focus-visible:outline-offset-(--neu-ring-offset) focus-visible:outline-(--neu-ring) disabled:pointer-events-none"
  >
            <XIcon className="size-4" />
            <span className="sr-only">Cerrar</span>
          </SheetPrimitive.Close>}
      </SheetPrimitive.Content>
    </SheetPortal>;
}
function SheetHeaderImpl({ className, ...props }) {
  return <div
    data-slot="sheet-header"
    className={cn("flex flex-col gap-1.5 p-4", className)}
    {...props}
  />;
}
function SheetFooterImpl({ className, ...props }) {
  return <div
    data-slot="sheet-footer"
    className={cn("mt-auto flex flex-col gap-2 p-4", className)}
    {...props}
  />;
}
function SheetTitleImpl({
  className,
  ...props
}) {
  return <SheetPrimitive.Title
    data-slot="sheet-title"
    className={cn("font-semibold", className)}
    {...props}
  />;
}
function SheetDescriptionImpl({
  className,
  ...props
}) {
  return <SheetPrimitive.Description
    data-slot="sheet-description"
    className={cn("text-sm text-(--neu-text-muted)", className)}
    {...props}
  />;
}
export {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
  SheetTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Sheet = React.forwardRef(function Sheet(props, ref) {
  return SheetImpl(ref ? { ...props, ref } : props)
})
const SheetTrigger = React.forwardRef(function SheetTrigger(props, ref) {
  return SheetTriggerImpl(ref ? { ...props, ref } : props)
})
const SheetClose = React.forwardRef(function SheetClose(props, ref) {
  return SheetCloseImpl(ref ? { ...props, ref } : props)
})
const SheetContent = React.forwardRef(function SheetContent(props, ref) {
  return SheetContentImpl(ref ? { ...props, ref } : props)
})
const SheetHeader = React.forwardRef(function SheetHeader(props, ref) {
  return SheetHeaderImpl(ref ? { ...props, ref } : props)
})
const SheetFooter = React.forwardRef(function SheetFooter(props, ref) {
  return SheetFooterImpl(ref ? { ...props, ref } : props)
})
const SheetTitle = React.forwardRef(function SheetTitle(props, ref) {
  return SheetTitleImpl(ref ? { ...props, ref } : props)
})
const SheetDescription = React.forwardRef(function SheetDescription(props, ref) {
  return SheetDescriptionImpl(ref ? { ...props, ref } : props)
})
