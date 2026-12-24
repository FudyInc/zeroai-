// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { AlertDialog as AlertDialogPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/neu/button";
function AlertDialogImpl({
  ...props
}) {
  return <AlertDialogPrimitive.Root data-slot="alert-dialog" {...props} />;
}
function AlertDialogTriggerImpl({
  ...props
}) {
  return <AlertDialogPrimitive.Trigger data-slot="alert-dialog-trigger" {...props} />;
}
function AlertDialogPortalImpl({
  ...props
}) {
  return <AlertDialogPrimitive.Portal data-slot="alert-dialog-portal" {...props} />;
}
function AlertDialogOverlayImpl({
  className,
  ...props
}) {
  return <AlertDialogPrimitive.Overlay
    data-slot="alert-dialog-overlay"
    className={cn(
      "fixed inset-0 z-50 bg-[oklch(from_var(--neu-surface)_0.15_c_h/0.55)] data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 motion-reduce:data-[state=closed]:animate-none motion-reduce:data-[state=open]:animate-none",
      className
    )}
    {...props}
  />;
}
function AlertDialogContentImpl({
  className,
  size = "default",
  ...props
}) {
  return <AlertDialogPortal>
      <AlertDialogOverlay />
      <AlertDialogPrimitive.Content
    data-slot="alert-dialog-content"
    data-size={size}
    className={cn(
      "group/alert-dialog-content neu neu-overlay-scrim neu-overlay-motion fixed top-[50%] left-[50%] z-50 grid w-full max-w-[calc(100%-2rem)] translate-x-[-50%] translate-y-[-50%] gap-4 p-6 data-[size=sm]:max-w-xs data-[size=default]:sm:max-w-lg",
      className
    )}
    {...props}
  />
    </AlertDialogPortal>;
}
function AlertDialogHeaderImpl({
  className,
  ...props
}) {
  return <div
    data-slot="alert-dialog-header"
    className={cn(
      "grid grid-rows-[auto_1fr] place-items-center gap-1.5 text-center has-data-[slot=alert-dialog-media]:grid-rows-[auto_auto_1fr] has-data-[slot=alert-dialog-media]:gap-x-6 sm:group-data-[size=default]/alert-dialog-content:place-items-start sm:group-data-[size=default]/alert-dialog-content:text-start sm:group-data-[size=default]/alert-dialog-content:has-data-[slot=alert-dialog-media]:grid-rows-[auto_1fr]",
      className
    )}
    {...props}
  />;
}
function AlertDialogFooterImpl({
  className,
  ...props
}) {
  return <div
    data-slot="alert-dialog-footer"
    className={cn(
      "flex flex-col-reverse gap-2 group-data-[size=sm]/alert-dialog-content:grid group-data-[size=sm]/alert-dialog-content:grid-cols-2 sm:flex-row sm:justify-end",
      className
    )}
    {...props}
  />;
}
function AlertDialogTitleImpl({
  className,
  ...props
}) {
  return <AlertDialogPrimitive.Title
    data-slot="alert-dialog-title"
    className={cn(
      "text-lg font-semibold sm:group-data-[size=default]/alert-dialog-content:group-has-data-[slot=alert-dialog-media]/alert-dialog-content:col-start-2",
      className
    )}
    {...props}
  />;
}
function AlertDialogDescriptionImpl({
  className,
  ...props
}) {
  return <AlertDialogPrimitive.Description
    data-slot="alert-dialog-description"
    className={cn("text-sm text-(--neu-text-muted)", className)}
    {...props}
  />;
}
function AlertDialogMediaImpl({
  className,
  ...props
}) {
  return <div
    data-slot="alert-dialog-media"
    className={cn(
      "neu-pressed mb-2 inline-flex size-16 items-center justify-center [--neu-depth:0.33] sm:group-data-[size=default]/alert-dialog-content:row-span-2 *:[svg:not([class*='size-'])]:size-8",
      className
    )}
    {...props}
  />;
}
function AlertDialogActionImpl({
  className,
  variant = "default",
  size = "default",
  ...props
}) {
  return <Button variant={variant} size={size} asChild>
      <AlertDialogPrimitive.Action
    data-slot="alert-dialog-action"
    className={cn(className)}
    {...props}
  />
    </Button>;
}
function AlertDialogCancelImpl({
  className,
  variant = "outline",
  size = "default",
  ...props
}) {
  return <Button variant={variant} size={size} asChild>
      <AlertDialogPrimitive.Cancel
    data-slot="alert-dialog-cancel"
    className={cn(className)}
    {...props}
  />
    </Button>;
}
export {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogMedia,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogTitle,
  AlertDialogTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const AlertDialog = React.forwardRef(function AlertDialog(props, ref) {
  return AlertDialogImpl(ref ? { ...props, ref } : props)
})
const AlertDialogTrigger = React.forwardRef(function AlertDialogTrigger(props, ref) {
  return AlertDialogTriggerImpl(ref ? { ...props, ref } : props)
})
const AlertDialogPortal = React.forwardRef(function AlertDialogPortal(props, ref) {
  return AlertDialogPortalImpl(ref ? { ...props, ref } : props)
})
const AlertDialogOverlay = React.forwardRef(function AlertDialogOverlay(props, ref) {
  return AlertDialogOverlayImpl(ref ? { ...props, ref } : props)
})
const AlertDialogContent = React.forwardRef(function AlertDialogContent(props, ref) {
  return AlertDialogContentImpl(ref ? { ...props, ref } : props)
})
const AlertDialogHeader = React.forwardRef(function AlertDialogHeader(props, ref) {
  return AlertDialogHeaderImpl(ref ? { ...props, ref } : props)
})
const AlertDialogFooter = React.forwardRef(function AlertDialogFooter(props, ref) {
  return AlertDialogFooterImpl(ref ? { ...props, ref } : props)
})
const AlertDialogTitle = React.forwardRef(function AlertDialogTitle(props, ref) {
  return AlertDialogTitleImpl(ref ? { ...props, ref } : props)
})
const AlertDialogDescription = React.forwardRef(function AlertDialogDescription(props, ref) {
  return AlertDialogDescriptionImpl(ref ? { ...props, ref } : props)
})
const AlertDialogMedia = React.forwardRef(function AlertDialogMedia(props, ref) {
  return AlertDialogMediaImpl(ref ? { ...props, ref } : props)
})
const AlertDialogAction = React.forwardRef(function AlertDialogAction(props, ref) {
  return AlertDialogActionImpl(ref ? { ...props, ref } : props)
})
const AlertDialogCancel = React.forwardRef(function AlertDialogCancel(props, ref) {
  return AlertDialogCancelImpl(ref ? { ...props, ref } : props)
})
