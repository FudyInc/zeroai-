// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Command as CommandPrimitive } from "cmdk";
import { SearchIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle
} from "@/components/ui/neu/dialog";
function scrollWithinList(node) {
  const list = node.closest("[cmdk-list]");
  if (!list) return;
  const item = node.getBoundingClientRect();
  const view = list.getBoundingClientRect();
  if (item.top < view.top) list.scrollTop -= view.top - item.top;
  else if (item.bottom > view.bottom)
    list.scrollTop += item.bottom - view.bottom;
}
function scopeScroll(node) {
  if (node) node.scrollIntoView = () => scrollWithinList(node);
}
function withScopedScroll(ref, scope) {
  return (node) => {
    scope(node);
    if (typeof ref === "function") ref(node);
    else if (ref) ref.current = node;
  };
}
function CommandImpl({
  className,
  ...props
}) {
  return <CommandPrimitive
    data-slot="command"
    className={cn(
      "neu flex h-full w-full flex-col overflow-hidden",
      className
    )}
    {...props}
  />;
}
function CommandDialogImpl({
  title = "Paleta de comandos",
  description = "Busca un comando para ejecutar",
  children,
  className,
  showCloseButton = true,
  ...props
}) {
  return <Dialog {...props}>
      <DialogHeader className="sr-only">
        <DialogTitle>{title}</DialogTitle>
        <DialogDescription>{description}</DialogDescription>
      </DialogHeader>
      <DialogContent
    className={cn("overflow-hidden p-0", className)}
    showCloseButton={showCloseButton}
  >
        <Command className="**:data-[slot=command-input-wrapper]:h-12 [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-(--neu-text-muted) [&_[cmdk-group]]:px-2 [&_[cmdk-group]:not([hidden])_~[cmdk-group]]:pt-0 [&_[cmdk-input-wrapper]_svg]:h-5 [&_[cmdk-input-wrapper]_svg]:w-5 [&_[cmdk-input]]:h-12 [&_[cmdk-item]]:px-2 [&_[cmdk-item]]:py-3 [&_[cmdk-item]_svg]:h-5 [&_[cmdk-item]_svg]:w-5">
          {children}
        </Command>
      </DialogContent>
    </Dialog>;
}
function CommandInputImpl({
  className,
  ...props
}) {
  return <div
    data-slot="command-input-wrapper"
    className="neu-pressed neu-field neu-concave mx-2 mt-2 flex h-9 shrink-0 items-center gap-2 px-3 [--neu-depth:0.33] focus-within:outline-solid focus-within:outline-(length:--neu-ring-width) focus-within:outline-offset-(--neu-ring-offset) focus-within:outline-[color:var(--neu-ring)]"
  >
      <SearchIcon className="size-4 shrink-0 text-(--neu-text-muted)" />
      <CommandPrimitive.Input
    data-slot="command-input"
    className={cn(
      "flex h-10 w-full bg-transparent py-3 text-sm outline-hidden placeholder:text-(--neu-text-muted) disabled:cursor-not-allowed disabled:opacity-50",
      className
    )}
    {...props}
  />
    </div>;
}
function CommandListImpl({
  className,
  ...props
}) {
  return <CommandPrimitive.List
    data-slot="command-list"
    className={cn(
      "max-h-[300px] scroll-py-1 overflow-x-hidden overflow-y-auto",
      className
    )}
    {...props}
  />;
}
function CommandEmptyImpl({
  className,
  ...props
}) {
  return <CommandPrimitive.Empty
    data-slot="command-empty"
    className={cn("py-6 text-center text-sm", className)}
    {...props}
  />;
}
function CommandGroupImpl({
  className,
  ref,
  ...props
}) {
  return <CommandPrimitive.Group
    ref={withScopedScroll(
      ref,
      (node) => scopeScroll(
        node?.querySelector("[cmdk-group-heading]") ?? null
      )
    )}
    data-slot="command-group"
    className={cn(
      "overflow-hidden p-1 [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-(--neu-text-muted)",
      className
    )}
    {...props}
  />;
}
function CommandSeparatorImpl({
  className,
  ...props
}) {
  return <CommandPrimitive.Separator
    data-slot="command-separator"
    aria-hidden="true"
    className={cn(
      "-mx-1 h-px bg-[color-mix(in_oklab,var(--neu-text)_10%,transparent)]",
      className
    )}
    {...props}
  />;
}
function CommandItemImpl({
  className,
  ref,
  ...props
}) {
  return <CommandPrimitive.Item
    ref={withScopedScroll(ref, scopeScroll)}
    data-slot="command-item"
    className={cn(
      "relative flex cursor-default items-center gap-2 rounded-[calc(var(--neu-radius)*0.5)] px-2 py-1.5 text-sm outline-hidden select-none data-[disabled=true]:pointer-events-none data-[disabled=true]:opacity-50 data-[selected=true]:bg-[color-mix(in_oklab,var(--neu-text)_10%,transparent)] data-[selected=true]:[box-shadow:inset_0_0_0_2px_var(--neu-ring)] [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4 [&_svg:not([class*='text-'])]:text-(--neu-text-muted)",
      className
    )}
    {...props}
  />;
}
function CommandShortcutImpl({
  className,
  ...props
}) {
  return <span
    data-slot="command-shortcut"
    className={cn(
      "ms-auto text-xs tracking-widest text-(--neu-text-muted)",
      className
    )}
    {...props}
  />;
}
export {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  CommandShortcut
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Command = React.forwardRef(function Command(props, ref) {
  return CommandImpl(ref ? { ...props, ref } : props)
})
const CommandDialog = React.forwardRef(function CommandDialog(props, ref) {
  return CommandDialogImpl(ref ? { ...props, ref } : props)
})
const CommandInput = React.forwardRef(function CommandInput(props, ref) {
  return CommandInputImpl(ref ? { ...props, ref } : props)
})
const CommandList = React.forwardRef(function CommandList(props, ref) {
  return CommandListImpl(ref ? { ...props, ref } : props)
})
const CommandEmpty = React.forwardRef(function CommandEmpty(props, ref) {
  return CommandEmptyImpl(ref ? { ...props, ref } : props)
})
const CommandGroup = React.forwardRef(function CommandGroup(props, ref) {
  return CommandGroupImpl(ref ? { ...props, ref } : props)
})
const CommandSeparator = React.forwardRef(function CommandSeparator(props, ref) {
  return CommandSeparatorImpl(ref ? { ...props, ref } : props)
})
const CommandItem = React.forwardRef(function CommandItem(props, ref) {
  return CommandItemImpl(ref ? { ...props, ref } : props)
})
const CommandShortcut = React.forwardRef(function CommandShortcut(props, ref) {
  return CommandShortcutImpl(ref ? { ...props, ref } : props)
})
