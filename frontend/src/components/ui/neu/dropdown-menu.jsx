// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { DropdownMenu as DropdownMenuPrimitive } from "radix-ui";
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
function DropdownMenuImpl({
  ...props
}) {
  return <DropdownMenuPrimitive.Root data-slot="dropdown-menu" {...props} />;
}
function DropdownMenuPortalImpl({
  ...props
}) {
  return <DropdownMenuPrimitive.Portal data-slot="dropdown-menu-portal" {...props} />;
}
function DropdownMenuTriggerImpl({
  ...props
}) {
  return <DropdownMenuPrimitive.Trigger
    data-slot="dropdown-menu-trigger"
    {...props}
  />;
}
function DropdownMenuContentImpl({
  className,
  sideOffset = 4,
  ...props
}) {
  return <DropdownMenuPrimitive.Portal>
      <DropdownMenuPrimitive.Content
    data-slot="dropdown-menu-content"
    sideOffset={sideOffset}
    className={cn(
      menuSurfaceClasses,
      "max-h-(--radix-dropdown-menu-content-available-height) min-w-[8rem] origin-(--radix-dropdown-menu-content-transform-origin) overflow-x-hidden overflow-y-auto",
      className
    )}
    {...props}
  />
    </DropdownMenuPrimitive.Portal>;
}
function DropdownMenuGroupImpl({
  ...props
}) {
  return <DropdownMenuPrimitive.Group data-slot="dropdown-menu-group" {...props} />;
}
function DropdownMenuItemImpl({
  className,
  inset,
  variant = "default",
  ...props
}) {
  return <DropdownMenuPrimitive.Item
    data-slot="dropdown-menu-item"
    data-inset={inset}
    data-variant={variant}
    className={cn(menuItemClasses, className)}
    {...props}
  />;
}
function DropdownMenuCheckboxItemImpl({
  className,
  children,
  checked,
  inset,
  ...props
}) {
  return <DropdownMenuPrimitive.CheckboxItem
    data-slot="dropdown-menu-checkbox-item"
    data-inset={inset}
    className={cn(menuCheckItemClasses, className)}
    checked={checked}
    {...props}
  >
      <span
    data-slot="dropdown-menu-checkbox-item-indicator"
    className={menuIndicatorClasses}
  >
        <DropdownMenuPrimitive.ItemIndicator>
          <CheckIcon className="size-4" />
        </DropdownMenuPrimitive.ItemIndicator>
      </span>
      {children}
    </DropdownMenuPrimitive.CheckboxItem>;
}
function DropdownMenuRadioGroupImpl({
  ...props
}) {
  return <DropdownMenuPrimitive.RadioGroup
    data-slot="dropdown-menu-radio-group"
    {...props}
  />;
}
function DropdownMenuRadioItemImpl({
  className,
  children,
  inset,
  ...props
}) {
  return <DropdownMenuPrimitive.RadioItem
    data-slot="dropdown-menu-radio-item"
    data-inset={inset}
    className={cn(menuCheckItemClasses, className)}
    {...props}
  >
      <span
    data-slot="dropdown-menu-radio-item-indicator"
    className={menuIndicatorClasses}
  >
        <DropdownMenuPrimitive.ItemIndicator>
          <CircleIcon className="size-2 fill-current" />
        </DropdownMenuPrimitive.ItemIndicator>
      </span>
      {children}
    </DropdownMenuPrimitive.RadioItem>;
}
function DropdownMenuLabelImpl({
  className,
  inset,
  ...props
}) {
  return <DropdownMenuPrimitive.Label
    data-slot="dropdown-menu-label"
    data-inset={inset}
    className={cn(menuLabelClasses, className)}
    {...props}
  />;
}
function DropdownMenuSeparatorImpl({
  className,
  ...props
}) {
  return <DropdownMenuPrimitive.Separator
    data-slot="dropdown-menu-separator"
    className={cn(menuSeparatorClasses, className)}
    {...props}
  />;
}
function DropdownMenuShortcutImpl({
  className,
  ...props
}) {
  return <span
    data-slot="dropdown-menu-shortcut"
    className={cn(menuShortcutClasses, className)}
    {...props}
  />;
}
function DropdownMenuSubImpl({
  ...props
}) {
  return <DropdownMenuPrimitive.Sub data-slot="dropdown-menu-sub" {...props} />;
}
function DropdownMenuSubTriggerImpl({
  className,
  inset,
  children,
  ...props
}) {
  return <DropdownMenuPrimitive.SubTrigger
    data-slot="dropdown-menu-sub-trigger"
    data-inset={inset}
    className={cn(menuSubTriggerClasses, className)}
    {...props}
  >
      {children}
      <ChevronRightIcon className="ms-auto scale-x-(--neu-dir)" />
    </DropdownMenuPrimitive.SubTrigger>;
}
function DropdownMenuSubContentImpl({
  className,
  ...props
}) {
  return <DropdownMenuPrimitive.SubContent
    data-slot="dropdown-menu-sub-content"
    className={cn(
      menuSurfaceClasses,
      "min-w-[8rem] origin-(--radix-dropdown-menu-content-transform-origin) overflow-hidden",
      className
    )}
    {...props}
  />;
}
export {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuPortal,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const DropdownMenu = React.forwardRef(function DropdownMenu(props, ref) {
  return DropdownMenuImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuPortal = React.forwardRef(function DropdownMenuPortal(props, ref) {
  return DropdownMenuPortalImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuTrigger = React.forwardRef(function DropdownMenuTrigger(props, ref) {
  return DropdownMenuTriggerImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuContent = React.forwardRef(function DropdownMenuContent(props, ref) {
  return DropdownMenuContentImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuGroup = React.forwardRef(function DropdownMenuGroup(props, ref) {
  return DropdownMenuGroupImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuItem = React.forwardRef(function DropdownMenuItem(props, ref) {
  return DropdownMenuItemImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuCheckboxItem = React.forwardRef(function DropdownMenuCheckboxItem(props, ref) {
  return DropdownMenuCheckboxItemImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuRadioGroup = React.forwardRef(function DropdownMenuRadioGroup(props, ref) {
  return DropdownMenuRadioGroupImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuRadioItem = React.forwardRef(function DropdownMenuRadioItem(props, ref) {
  return DropdownMenuRadioItemImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuLabel = React.forwardRef(function DropdownMenuLabel(props, ref) {
  return DropdownMenuLabelImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuSeparator = React.forwardRef(function DropdownMenuSeparator(props, ref) {
  return DropdownMenuSeparatorImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuShortcut = React.forwardRef(function DropdownMenuShortcut(props, ref) {
  return DropdownMenuShortcutImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuSub = React.forwardRef(function DropdownMenuSub(props, ref) {
  return DropdownMenuSubImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuSubTrigger = React.forwardRef(function DropdownMenuSubTrigger(props, ref) {
  return DropdownMenuSubTriggerImpl(ref ? { ...props, ref } : props)
})
const DropdownMenuSubContent = React.forwardRef(function DropdownMenuSubContent(props, ref) {
  return DropdownMenuSubContentImpl(ref ? { ...props, ref } : props)
})
