// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Menubar as MenubarPrimitive } from "radix-ui";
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
function MenubarImpl({
  className,
  ...props
}) {
  return <MenubarPrimitive.Root
    data-slot="menubar"
    className={cn(
      "neu flex h-10 items-center gap-1 p-1 [--neu-depth:0.33]",
      className
    )}
    {...props}
  />;
}
function MenubarMenuImpl({
  ...props
}) {
  return <MenubarPrimitive.Menu data-slot="menubar-menu" {...props} />;
}
function MenubarGroupImpl({
  ...props
}) {
  return <MenubarPrimitive.Group data-slot="menubar-group" {...props} />;
}
function MenubarPortalImpl({
  ...props
}) {
  return <MenubarPrimitive.Portal data-slot="menubar-portal" {...props} />;
}
function MenubarRadioGroupImpl({
  ...props
}) {
  return <MenubarPrimitive.RadioGroup data-slot="menubar-radio-group" {...props} />;
}
function MenubarTriggerImpl({
  className,
  ...props
}) {
  return <MenubarPrimitive.Trigger
    data-slot="menubar-trigger"
    className={cn(
      "neu neu-active-sink neu-state-sink relative flex items-center rounded-[calc(var(--neu-radius)*0.5)] px-2.5 py-1 text-sm font-medium select-none [--neu-alpha:0] [--neu-glint:0] hover:bg-[color-mix(in_oklab,var(--neu-text)_6%,transparent)] active:[--neu-alpha:inherit] active:[--neu-glint:inherit] focus:data-[state=closed]:bg-[color-mix(in_oklab,var(--neu-text)_8%,transparent)] data-[state=open]:[--neu-alpha:inherit] data-[state=open]:[--neu-glint:inherit] after:absolute after:inset-x-2.5 after:bottom-0.5 after:h-0.5 after:rounded-full data-[state=open]:after:bg-(--neu-ring)",
      className
    )}
    {...props}
  />;
}
function MenubarContentImpl({
  className,
  align = "start",
  alignOffset = -4,
  sideOffset = 8,
  ...props
}) {
  return <MenubarPortal>
      <MenubarPrimitive.Content
    data-slot="menubar-content"
    align={align}
    alignOffset={alignOffset}
    sideOffset={sideOffset}
    className={cn(
      menuSurfaceClasses,
      "min-w-[12rem] origin-(--radix-menubar-content-transform-origin) overflow-hidden",
      className
    )}
    {...props}
  />
    </MenubarPortal>;
}
function MenubarItemImpl({
  className,
  inset,
  variant = "default",
  ...props
}) {
  return <MenubarPrimitive.Item
    data-slot="menubar-item"
    data-inset={inset}
    data-variant={variant}
    className={cn(menuItemClasses, className)}
    {...props}
  />;
}
function MenubarCheckboxItemImpl({
  className,
  children,
  checked,
  inset,
  ...props
}) {
  return <MenubarPrimitive.CheckboxItem
    data-slot="menubar-checkbox-item"
    data-inset={inset}
    className={cn(menuCheckItemClasses, className)}
    checked={checked}
    {...props}
  >
      <span className={menuIndicatorClasses}>
        <MenubarPrimitive.ItemIndicator>
          <CheckIcon className="size-4" />
        </MenubarPrimitive.ItemIndicator>
      </span>
      {children}
    </MenubarPrimitive.CheckboxItem>;
}
function MenubarRadioItemImpl({
  className,
  children,
  inset,
  ...props
}) {
  return <MenubarPrimitive.RadioItem
    data-slot="menubar-radio-item"
    data-inset={inset}
    className={cn(menuCheckItemClasses, className)}
    {...props}
  >
      <span className={menuIndicatorClasses}>
        <MenubarPrimitive.ItemIndicator>
          <CircleIcon className="size-2 fill-current" />
        </MenubarPrimitive.ItemIndicator>
      </span>
      {children}
    </MenubarPrimitive.RadioItem>;
}
function MenubarLabelImpl({
  className,
  inset,
  ...props
}) {
  return <MenubarPrimitive.Label
    data-slot="menubar-label"
    data-inset={inset}
    className={cn(menuLabelClasses, className)}
    {...props}
  />;
}
function MenubarSeparatorImpl({
  className,
  ...props
}) {
  return <MenubarPrimitive.Separator
    data-slot="menubar-separator"
    className={cn(menuSeparatorClasses, className)}
    {...props}
  />;
}
function MenubarShortcutImpl({
  className,
  ...props
}) {
  return <span
    data-slot="menubar-shortcut"
    className={cn(menuShortcutClasses, className)}
    {...props}
  />;
}
function MenubarSubImpl({
  ...props
}) {
  return <MenubarPrimitive.Sub data-slot="menubar-sub" {...props} />;
}
function MenubarSubTriggerImpl({
  className,
  inset,
  children,
  ...props
}) {
  return <MenubarPrimitive.SubTrigger
    data-slot="menubar-sub-trigger"
    data-inset={inset}
    className={cn(menuSubTriggerClasses, className)}
    {...props}
  >
      {children}
      <ChevronRightIcon className="ms-auto scale-x-(--neu-dir)" />
    </MenubarPrimitive.SubTrigger>;
}
function MenubarSubContentImpl({
  className,
  ...props
}) {
  return <MenubarPrimitive.SubContent
    data-slot="menubar-sub-content"
    className={cn(
      menuSurfaceClasses,
      "min-w-[8rem] origin-(--radix-menubar-content-transform-origin) overflow-hidden",
      className
    )}
    {...props}
  />;
}
export {
  Menubar,
  MenubarCheckboxItem,
  MenubarContent,
  MenubarGroup,
  MenubarItem,
  MenubarLabel,
  MenubarMenu,
  MenubarPortal,
  MenubarRadioGroup,
  MenubarRadioItem,
  MenubarSeparator,
  MenubarShortcut,
  MenubarSub,
  MenubarSubContent,
  MenubarSubTrigger,
  MenubarTrigger
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Menubar = React.forwardRef(function Menubar(props, ref) {
  return MenubarImpl(ref ? { ...props, ref } : props)
})
const MenubarMenu = React.forwardRef(function MenubarMenu(props, ref) {
  return MenubarMenuImpl(ref ? { ...props, ref } : props)
})
const MenubarGroup = React.forwardRef(function MenubarGroup(props, ref) {
  return MenubarGroupImpl(ref ? { ...props, ref } : props)
})
const MenubarPortal = React.forwardRef(function MenubarPortal(props, ref) {
  return MenubarPortalImpl(ref ? { ...props, ref } : props)
})
const MenubarRadioGroup = React.forwardRef(function MenubarRadioGroup(props, ref) {
  return MenubarRadioGroupImpl(ref ? { ...props, ref } : props)
})
const MenubarTrigger = React.forwardRef(function MenubarTrigger(props, ref) {
  return MenubarTriggerImpl(ref ? { ...props, ref } : props)
})
const MenubarContent = React.forwardRef(function MenubarContent(props, ref) {
  return MenubarContentImpl(ref ? { ...props, ref } : props)
})
const MenubarItem = React.forwardRef(function MenubarItem(props, ref) {
  return MenubarItemImpl(ref ? { ...props, ref } : props)
})
const MenubarCheckboxItem = React.forwardRef(function MenubarCheckboxItem(props, ref) {
  return MenubarCheckboxItemImpl(ref ? { ...props, ref } : props)
})
const MenubarRadioItem = React.forwardRef(function MenubarRadioItem(props, ref) {
  return MenubarRadioItemImpl(ref ? { ...props, ref } : props)
})
const MenubarLabel = React.forwardRef(function MenubarLabel(props, ref) {
  return MenubarLabelImpl(ref ? { ...props, ref } : props)
})
const MenubarSeparator = React.forwardRef(function MenubarSeparator(props, ref) {
  return MenubarSeparatorImpl(ref ? { ...props, ref } : props)
})
const MenubarShortcut = React.forwardRef(function MenubarShortcut(props, ref) {
  return MenubarShortcutImpl(ref ? { ...props, ref } : props)
})
const MenubarSub = React.forwardRef(function MenubarSub(props, ref) {
  return MenubarSubImpl(ref ? { ...props, ref } : props)
})
const MenubarSubTrigger = React.forwardRef(function MenubarSubTrigger(props, ref) {
  return MenubarSubTriggerImpl(ref ? { ...props, ref } : props)
})
const MenubarSubContent = React.forwardRef(function MenubarSubContent(props, ref) {
  return MenubarSubContentImpl(ref ? { ...props, ref } : props)
})
