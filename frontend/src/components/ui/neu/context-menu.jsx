// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { ContextMenu as ContextMenuPrimitive } from "radix-ui";
import { CheckIcon, ChevronRightIcon, CircleIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  menuCheckItemClasses,
  menuIndicatorClasses,
  menuItemClasses,
  menuLabelClasses,
  menuSeparatorClasses,
  menuShortcutClasses,
  menuSubTriggerClasses,
  menuSurfaceClasses
} from "@/components/ui/neu/menu";
function ContextMenuImpl({
  ...props
}) {
  return <ContextMenuPrimitive.Root data-slot="context-menu" {...props} />;
}
function ContextMenuTriggerImpl({
  className,
  ...props
}) {
  return <ContextMenuPrimitive.Trigger
    data-slot="context-menu-trigger"
    className={cn("select-none", className)}
    {...props}
  />;
}
function ContextMenuGroupImpl({
  ...props
}) {
  return <ContextMenuPrimitive.Group data-slot="context-menu-group" {...props} />;
}
function ContextMenuPortalImpl({
  ...props
}) {
  return <ContextMenuPrimitive.Portal data-slot="context-menu-portal" {...props} />;
}
function ContextMenuSubImpl({
  ...props
}) {
  return <ContextMenuPrimitive.Sub data-slot="context-menu-sub" {...props} />;
}
function ContextMenuRadioGroupImpl({
  ...props
}) {
  return <ContextMenuPrimitive.RadioGroup
    data-slot="context-menu-radio-group"
    {...props}
  />;
}
function ContextMenuSubTriggerImpl({
  className,
  inset,
  children,
  ...props
}) {
  return <ContextMenuPrimitive.SubTrigger
    data-slot="context-menu-sub-trigger"
    data-inset={inset}
    className={cn(menuSubTriggerClasses, className)}
    {...props}
  >
      {children}
      <ChevronRightIcon className="ms-auto scale-x-(--neu-dir)" />
    </ContextMenuPrimitive.SubTrigger>;
}
function ContextMenuSubContentImpl({
  className,
  ...props
}) {
  return <ContextMenuPrimitive.SubContent
    data-slot="context-menu-sub-content"
    className={cn(
      menuSurfaceClasses,
      "min-w-[8rem] origin-(--radix-context-menu-content-transform-origin) overflow-hidden",
      className
    )}
    {...props}
  />;
}
function ContextMenuContentImpl({
  className,
  ...props
}) {
  return <ContextMenuPrimitive.Portal>
      <ContextMenuPrimitive.Content
    data-slot="context-menu-content"
    className={cn(
      menuSurfaceClasses,
      "max-h-(--radix-context-menu-content-available-height) min-w-[8rem] origin-(--radix-context-menu-content-transform-origin) overflow-x-hidden overflow-y-auto",
      className
    )}
    {...props}
  />
    </ContextMenuPrimitive.Portal>;
}
function ContextMenuItemImpl({
  className,
  inset,
  variant = "default",
  ...props
}) {
  return <ContextMenuPrimitive.Item
    data-slot="context-menu-item"
    data-inset={inset}
    data-variant={variant}
    className={cn(menuItemClasses, className)}
    {...props}
  />;
}
function ContextMenuCheckboxItemImpl({
  className,
  children,
  checked,
  inset,
  ...props
}) {
  return <ContextMenuPrimitive.CheckboxItem
    data-slot="context-menu-checkbox-item"
    data-inset={inset}
    className={cn(menuCheckItemClasses, className)}
    checked={checked}
    {...props}
  >
      <span className={menuIndicatorClasses}>
        <ContextMenuPrimitive.ItemIndicator>
          <CheckIcon className="size-4" />
        </ContextMenuPrimitive.ItemIndicator>
      </span>
      {children}
    </ContextMenuPrimitive.CheckboxItem>;
}
function ContextMenuRadioItemImpl({
  className,
  children,
  inset,
  ...props
}) {
  return <ContextMenuPrimitive.RadioItem
    data-slot="context-menu-radio-item"
    data-inset={inset}
    className={cn(menuCheckItemClasses, className)}
    {...props}
  >
      <span className={menuIndicatorClasses}>
        <ContextMenuPrimitive.ItemIndicator>
          <CircleIcon className="size-2 fill-current" />
        </ContextMenuPrimitive.ItemIndicator>
      </span>
      {children}
    </ContextMenuPrimitive.RadioItem>;
}
function ContextMenuLabelImpl({
  className,
  inset,
  ...props
}) {
  return <ContextMenuPrimitive.Label
    data-slot="context-menu-label"
    data-inset={inset}
    className={cn(menuLabelClasses, className)}
    {...props}
  />;
}
function ContextMenuSeparatorImpl({
  className,
  ...props
}) {
  return <ContextMenuPrimitive.Separator
    data-slot="context-menu-separator"
    className={cn(menuSeparatorClasses, className)}
    {...props}
  />;
}
function ContextMenuShortcutImpl({
  className,
  ...props
}) {
  return <span
    data-slot="context-menu-shortcut"
    className={cn(menuShortcutClasses, className)}
    {...props}
  />;
}
export {
  ContextMenu,
  ContextMenuCheckboxItem,
  ContextMenuContent,
  ContextMenuGroup,
  ContextMenuItem,
  ContextMenuLabel,
  ContextMenuPortal,
  ContextMenuRadioGroup,
  ContextMenuRadioItem,
  ContextMenuSeparator,
  ContextMenuShortcut,
  ContextMenuSub,
  ContextMenuSubContent,
  ContextMenuSubTrigger,
  ContextMenuTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const ContextMenu = React.forwardRef(function ContextMenu(props, ref) {
  return ContextMenuImpl(ref ? { ...props, ref } : props)
})
const ContextMenuTrigger = React.forwardRef(function ContextMenuTrigger(props, ref) {
  return ContextMenuTriggerImpl(ref ? { ...props, ref } : props)
})
const ContextMenuGroup = React.forwardRef(function ContextMenuGroup(props, ref) {
  return ContextMenuGroupImpl(ref ? { ...props, ref } : props)
})
const ContextMenuPortal = React.forwardRef(function ContextMenuPortal(props, ref) {
  return ContextMenuPortalImpl(ref ? { ...props, ref } : props)
})
const ContextMenuSub = React.forwardRef(function ContextMenuSub(props, ref) {
  return ContextMenuSubImpl(ref ? { ...props, ref } : props)
})
const ContextMenuRadioGroup = React.forwardRef(function ContextMenuRadioGroup(props, ref) {
  return ContextMenuRadioGroupImpl(ref ? { ...props, ref } : props)
})
const ContextMenuSubTrigger = React.forwardRef(function ContextMenuSubTrigger(props, ref) {
  return ContextMenuSubTriggerImpl(ref ? { ...props, ref } : props)
})
const ContextMenuSubContent = React.forwardRef(function ContextMenuSubContent(props, ref) {
  return ContextMenuSubContentImpl(ref ? { ...props, ref } : props)
})
const ContextMenuContent = React.forwardRef(function ContextMenuContent(props, ref) {
  return ContextMenuContentImpl(ref ? { ...props, ref } : props)
})
const ContextMenuItem = React.forwardRef(function ContextMenuItem(props, ref) {
  return ContextMenuItemImpl(ref ? { ...props, ref } : props)
})
const ContextMenuCheckboxItem = React.forwardRef(function ContextMenuCheckboxItem(props, ref) {
  return ContextMenuCheckboxItemImpl(ref ? { ...props, ref } : props)
})
const ContextMenuRadioItem = React.forwardRef(function ContextMenuRadioItem(props, ref) {
  return ContextMenuRadioItemImpl(ref ? { ...props, ref } : props)
})
const ContextMenuLabel = React.forwardRef(function ContextMenuLabel(props, ref) {
  return ContextMenuLabelImpl(ref ? { ...props, ref } : props)
})
const ContextMenuSeparator = React.forwardRef(function ContextMenuSeparator(props, ref) {
  return ContextMenuSeparatorImpl(ref ? { ...props, ref } : props)
})
const ContextMenuShortcut = React.forwardRef(function ContextMenuShortcut(props, ref) {
  return ContextMenuShortcutImpl(ref ? { ...props, ref } : props)
})
