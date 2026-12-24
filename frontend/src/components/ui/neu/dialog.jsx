// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Dialog as DialogPrimitive } from "radix-ui";
import { XIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/neu/button";
function DialogImpl({
  ...props
}) {
  return <DialogPrimitive.Root data-slot="dialog" {...props} />;
}
function DialogTriggerImpl({
  ...props
}) {
  return <DialogPrimitive.Trigger data-slot="dialog-trigger" {...props} />;
}
function DialogPortalImpl({
  ...props
}) {
  return <DialogPrimitive.Portal data-slot="dialog-portal" {...props} />;
}
function DialogCloseImpl({
  ...props
}) {
  return <DialogPrimitive.Close data-slot="dialog-close" {...props} />;
}
function DialogOverlayImpl({
  className,
  ...props
}) {
  return <DialogPrimitive.Overlay
    data-slot="dialog-overlay"
    className={cn(
      "fixed inset-0 z-50 bg-[oklch(from_var(--neu-surface)_0.15_c_h/0.55)] data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 motion-reduce:data-[state=closed]:animate-none motion-reduce:data-[state=open]:animate-none",
      className
    )}
    {...props}
  />;
}
function DialogContentImpl({
  className,
  children,
  showCloseButton = true,
  ...props
}) {
  return <DialogPortal data-slot="dialog-portal">
      <DialogOverlay />
      <DialogPrimitive.Content
    data-slot="dialog-content"
    className={cn(
      "neu neu-overlay-scrim neu-overlay-motion fixed top-[50%] left-[50%] z-50 grid w-full max-w-[calc(100%-2rem)] translate-x-[-50%] translate-y-[-50%] gap-4 p-6 sm:max-w-lg",
      className
    )}
    {...props}
  >
        {children}
        {showCloseButton && <DialogPrimitive.Close
    data-slot="dialog-close"
    className="absolute end-4 top-4 rounded-full opacity-70 transition-opacity after:absolute after:-inset-2 hover:opacity-100 focus-visible:outline-solid focus-visible:outline-(length:--neu-ring-width) focus-visible:outline-offset-(--neu-ring-offset) focus-visible:outline-(--neu-ring) disabled:pointer-events-none [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4"
  >
            <XIcon />
            <span className="sr-only">Cerrar</span>
          </DialogPrimitive.Close>}
      </DialogPrimitive.Content>
    </DialogPortal>;
}
function DialogHeaderImpl({ className, ...props }) {
  return <div
    data-slot="dialog-header"
    className={cn("flex flex-col gap-2 text-center sm:text-start", className)}
    {...props}
  />;
}
function DialogFooterImpl({
  className,
  showCloseButton = false,
  children,
  ...props
}) {
  return <div
    data-slot="dialog-footer"
    className={cn(
      "flex flex-col-reverse gap-2 sm:flex-row sm:justify-end",
      className
    )}
    {...props}
  >
      {children}
      {showCloseButton && <DialogPrimitive.Close asChild>
          <Button variant="outline">Cerrar</Button>
        </DialogPrimitive.Close>}
    </div>;
}
function DialogTitleImpl({
  className,
  ...props
}) {
  return <DialogPrimitive.Title
    data-slot="dialog-title"
    className={cn("text-lg leading-none font-semibold", className)}
    {...props}
  />;
}
function DialogDescriptionImpl({
  className,
  ...props
}) {
  return <DialogPrimitive.Description
    data-slot="dialog-description"
    className={cn("text-sm text-(--neu-text-muted)", className)}
    {...props}
  />;
}
export {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogOverlay,
  DialogPortal,
  DialogTitle,
  DialogTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Dialog = React.forwardRef(function Dialog(props, ref) {
  return DialogImpl(ref ? { ...props, ref } : props)
})
const DialogTrigger = React.forwardRef(function DialogTrigger(props, ref) {
  return DialogTriggerImpl(ref ? { ...props, ref } : props)
})
const DialogPortal = React.forwardRef(function DialogPortal(props, ref) {
  return DialogPortalImpl(ref ? { ...props, ref } : props)
})
const DialogClose = React.forwardRef(function DialogClose(props, ref) {
  return DialogCloseImpl(ref ? { ...props, ref } : props)
})
const DialogOverlay = React.forwardRef(function DialogOverlay(props, ref) {
  return DialogOverlayImpl(ref ? { ...props, ref } : props)
})
const DialogContent = React.forwardRef(function DialogContent(props, ref) {
  return DialogContentImpl(ref ? { ...props, ref } : props)
})
const DialogHeader = React.forwardRef(function DialogHeader(props, ref) {
  return DialogHeaderImpl(ref ? { ...props, ref } : props)
})
const DialogFooter = React.forwardRef(function DialogFooter(props, ref) {
  return DialogFooterImpl(ref ? { ...props, ref } : props)
})
const DialogTitle = React.forwardRef(function DialogTitle(props, ref) {
  return DialogTitleImpl(ref ? { ...props, ref } : props)
})
const DialogDescription = React.forwardRef(function DialogDescription(props, ref) {
  return DialogDescriptionImpl(ref ? { ...props, ref } : props)
})
