// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Drawer as DrawerPrimitive } from "vaul";
import { cn } from "@/lib/utils";
function DrawerImpl({
  ...props
}) {
  return <DrawerPrimitive.Root data-slot="drawer" {...props} />;
}
function DrawerTriggerImpl({
  ...props
}) {
  return <DrawerPrimitive.Trigger data-slot="drawer-trigger" {...props} />;
}
function DrawerPortalImpl({
  ...props
}) {
  return <DrawerPrimitive.Portal data-slot="drawer-portal" {...props} />;
}
function DrawerCloseImpl({
  ...props
}) {
  return <DrawerPrimitive.Close data-slot="drawer-close" {...props} />;
}
function DrawerOverlayImpl({
  className,
  ...props
}) {
  return <DrawerPrimitive.Overlay
    data-slot="drawer-overlay"
    className={cn(
      "fixed inset-0 z-50 bg-[oklch(from_var(--neu-surface)_0.15_c_h/0.55)] data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 motion-reduce:data-[state=closed]:animate-none motion-reduce:data-[state=open]:animate-none",
      className
    )}
    {...props}
  />;
}
function DrawerContentImpl({
  className,
  children,
  ...props
}) {
  return <DrawerPortal data-slot="drawer-portal">
      <DrawerOverlay />
      <DrawerPrimitive.Content
    data-slot="drawer-content"
    className={cn(
      "group/drawer-content neu neu-overlay-scrim fixed z-50 flex h-auto flex-col rounded-none",
      " data-[vaul-drawer-direction=top]:inset-x-0 data-[vaul-drawer-direction=top]:top-0 data-[vaul-drawer-direction=top]:mb-24 data-[vaul-drawer-direction=top]:max-h-[80vh] data-[vaul-drawer-direction=top]:rounded-b-[calc(var(--neu-radius)*1.5)]",
      " data-[vaul-drawer-direction=bottom]:inset-x-0 data-[vaul-drawer-direction=bottom]:bottom-0 data-[vaul-drawer-direction=bottom]:mt-24 data-[vaul-drawer-direction=bottom]:max-h-[80vh] data-[vaul-drawer-direction=bottom]:rounded-t-[calc(var(--neu-radius)*1.5)]",
      " data-[vaul-drawer-direction=right]:inset-y-0 data-[vaul-drawer-direction=right]:right-0 data-[vaul-drawer-direction=right]:w-3/4 data-[vaul-drawer-direction=right]:rounded-l-[calc(var(--neu-radius)*1.5)] data-[vaul-drawer-direction=right]:sm:max-w-sm",
      " data-[vaul-drawer-direction=left]:inset-y-0 data-[vaul-drawer-direction=left]:left-0 data-[vaul-drawer-direction=left]:w-3/4 data-[vaul-drawer-direction=left]:rounded-r-[calc(var(--neu-radius)*1.5)] data-[vaul-drawer-direction=left]:sm:max-w-sm",
      className
    )}
    {...props}
  >
        <div className="neu-pressed mx-auto mt-4 hidden h-1.5 w-[100px] shrink-0 rounded-full [--neu-alpha:0.8] [--neu-depth:0.08] group-data-[vaul-drawer-direction=bottom]/drawer-content:block" />
        {children}
      </DrawerPrimitive.Content>
    </DrawerPortal>;
}
function DrawerHeaderImpl({ className, ...props }) {
  return <div
    data-slot="drawer-header"
    className={cn(
      "flex flex-col gap-0.5 p-4 group-data-[vaul-drawer-direction=bottom]/drawer-content:text-center group-data-[vaul-drawer-direction=top]/drawer-content:text-center md:gap-1.5 md:text-start",
      className
    )}
    {...props}
  />;
}
function DrawerFooterImpl({ className, ...props }) {
  return <div
    data-slot="drawer-footer"
    className={cn("mt-auto flex flex-col gap-2 p-4", className)}
    {...props}
  />;
}
function DrawerTitleImpl({
  className,
  ...props
}) {
  return <DrawerPrimitive.Title
    data-slot="drawer-title"
    className={cn("font-semibold", className)}
    {...props}
  />;
}
function DrawerDescriptionImpl({
  className,
  ...props
}) {
  return <DrawerPrimitive.Description
    data-slot="drawer-description"
    className={cn("text-sm text-(--neu-text-muted)", className)}
    {...props}
  />;
}
export {
  Drawer,
  DrawerClose,
  DrawerContent,
  DrawerDescription,
  DrawerFooter,
  DrawerHeader,
  DrawerOverlay,
  DrawerPortal,
  DrawerTitle,
  DrawerTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Drawer = React.forwardRef(function Drawer(props, ref) {
  return DrawerImpl(ref ? { ...props, ref } : props)
})
const DrawerTrigger = React.forwardRef(function DrawerTrigger(props, ref) {
  return DrawerTriggerImpl(ref ? { ...props, ref } : props)
})
const DrawerPortal = React.forwardRef(function DrawerPortal(props, ref) {
  return DrawerPortalImpl(ref ? { ...props, ref } : props)
})
const DrawerClose = React.forwardRef(function DrawerClose(props, ref) {
  return DrawerCloseImpl(ref ? { ...props, ref } : props)
})
const DrawerOverlay = React.forwardRef(function DrawerOverlay(props, ref) {
  return DrawerOverlayImpl(ref ? { ...props, ref } : props)
})
const DrawerContent = React.forwardRef(function DrawerContent(props, ref) {
  return DrawerContentImpl(ref ? { ...props, ref } : props)
})
const DrawerHeader = React.forwardRef(function DrawerHeader(props, ref) {
  return DrawerHeaderImpl(ref ? { ...props, ref } : props)
})
const DrawerFooter = React.forwardRef(function DrawerFooter(props, ref) {
  return DrawerFooterImpl(ref ? { ...props, ref } : props)
})
const DrawerTitle = React.forwardRef(function DrawerTitle(props, ref) {
  return DrawerTitleImpl(ref ? { ...props, ref } : props)
})
const DrawerDescription = React.forwardRef(function DrawerDescription(props, ref) {
  return DrawerDescriptionImpl(ref ? { ...props, ref } : props)
})
