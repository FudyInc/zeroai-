// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
"use client";
import * as React from "react";
import { Slot as SlotPrimitive } from "radix-ui";
import { cva } from "class-variance-authority";
import { PanelLeftIcon } from "lucide-react";
import { useIsMobile } from "@/hooks/use-mobile";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/neu/button";
import { Input } from "@/components/ui/neu/input";
import { Separator } from "@/components/ui/neu/separator";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle
} from "@/components/ui/neu/sheet";
import { Skeleton } from "@/components/ui/neu/skeleton";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger
} from "@/components/ui/neu/tooltip";
const SIDEBAR_COOKIE_NAME = "sidebar_state";
const SIDEBAR_COOKIE_MAX_AGE = 60 * 60 * 24 * 7;
const SIDEBAR_WIDTH = "16rem";
const SIDEBAR_WIDTH_MOBILE = "18rem";
const SIDEBAR_WIDTH_ICON = "3rem";
const SIDEBAR_KEYBOARD_SHORTCUT = "b";
const SidebarContext = React.createContext(null);
function useSidebar() {
  const context = React.useContext(SidebarContext);
  if (!context) {
    throw new Error("useSidebar must be used within a SidebarProvider.");
  }
  return context;
}
function SidebarProviderImpl({
  defaultOpen = true,
  open: openProp,
  onOpenChange: setOpenProp,
  className,
  style,
  children,
  ...props
}) {
  const isMobile = useIsMobile();
  const [openMobile, setOpenMobile] = React.useState(false);
  const [_open, _setOpen] = React.useState(defaultOpen);
  const open = openProp ?? _open;
  const setOpen = React.useCallback(
    (value) => {
      const openState = typeof value === "function" ? value(open) : value;
      if (setOpenProp) {
        setOpenProp(openState);
      } else {
        _setOpen(openState);
      }
      document.cookie = `${SIDEBAR_COOKIE_NAME}=${openState}; path=/; max-age=${SIDEBAR_COOKIE_MAX_AGE}`;
    },
    [setOpenProp, open]
  );
  const toggleSidebar = React.useCallback(() => {
    return isMobile ? setOpenMobile((open2) => !open2) : setOpen((open2) => !open2);
  }, [isMobile, setOpen, setOpenMobile]);
  React.useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === SIDEBAR_KEYBOARD_SHORTCUT && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        toggleSidebar();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [toggleSidebar]);
  const state = open ? "expanded" : "collapsed";
  const contextValue = React.useMemo(
    () => ({
      state,
      open,
      setOpen,
      isMobile,
      openMobile,
      setOpenMobile,
      toggleSidebar
    }),
    [state, open, setOpen, isMobile, openMobile, setOpenMobile, toggleSidebar]
  );
  return <SidebarContext.Provider value={contextValue}>
      <TooltipProvider delayDuration={0}>
        <div
    data-slot="sidebar-wrapper"
    style={{
      "--sidebar-width": SIDEBAR_WIDTH,
      "--sidebar-width-icon": SIDEBAR_WIDTH_ICON,
      ...style
    }}
    className={cn(
      "neu-ground group/sidebar-wrapper flex min-h-svh w-full",
      className
    )}
    {...props}
  >
          {children}
        </div>
      </TooltipProvider>
    </SidebarContext.Provider>;
}
function SidebarImpl({
  side = "left",
  variant = "sidebar",
  collapsible = "offcanvas",
  className,
  children,
  dir,
  ...props
}) {
  const { isMobile, state, openMobile, setOpenMobile } = useSidebar();
  if (collapsible === "none") {
    return <div
      data-slot="sidebar"
      dir={dir}
      className={cn(
        "neu-ground flex h-full w-(--sidebar-width) flex-col",
        className
      )}
      {...props}
    >
        {children}
      </div>;
  }
  if (isMobile) {
    return <Sheet open={openMobile} onOpenChange={setOpenMobile} {...props}>
        <SheetContent
      dir={dir}
      data-sidebar="sidebar"
      data-slot="sidebar"
      data-mobile="true"
      className="w-(--sidebar-width) p-0"
      style={{
        "--sidebar-width": SIDEBAR_WIDTH_MOBILE
      }}
      side={side}
      showCloseButton={false}
    >
          <SheetHeader className="sr-only">
            <SheetTitle>Sidebar</SheetTitle>
            <SheetDescription>Displays the mobile sidebar.</SheetDescription>
          </SheetHeader>
          <div className="flex h-full w-full flex-col">{children}</div>
        </SheetContent>
      </Sheet>;
  }
  return <div
    className="group peer hidden md:block"
    data-state={state}
    data-collapsible={state === "collapsed" ? collapsible : ""}
    data-variant={variant}
    data-side={side}
    data-slot="sidebar"
  >
      {
    /* This is what handles the sidebar gap on desktop */
  }
      <div
    data-slot="sidebar-gap"
    className={cn(
      "relative w-(--sidebar-width) bg-transparent transition-[width] duration-200 ease-linear motion-reduce:transition-none",
      "group-data-[collapsible=offcanvas]:w-0",
      "group-data-[side=right]:rotate-180",
      variant === "floating" || variant === "inset" ? "group-data-[collapsible=icon]:w-[calc(var(--sidebar-width-icon)+(--spacing(4)))]" : "group-data-[collapsible=icon]:w-(--sidebar-width-icon)"
    )}
  />
      <div
    data-slot="sidebar-container"
    data-side={side}
    dir={dir}
    className={cn(
      "fixed inset-y-0 z-10 hidden h-svh w-(--sidebar-width) transition-[left,right,width] duration-200 ease-linear motion-reduce:transition-none md:flex",
      side === "left" ? "start-0 group-data-[collapsible=offcanvas]:start-[calc(var(--sidebar-width)*-1)]" : "end-0 group-data-[collapsible=offcanvas]:end-[calc(var(--sidebar-width)*-1)]",
      variant === "floating" || variant === "inset" ? "p-2 group-data-[collapsible=icon]:w-[calc(var(--sidebar-width-icon)+(--spacing(4))+2px)]" : "border-[color-mix(in_oklab,var(--neu-text)_12%,transparent)] group-data-[collapsible=icon]:w-(--sidebar-width-icon) group-data-[side=left]:border-e group-data-[side=right]:border-s",
      className
    )}
    {...props}
  >
        <div
    data-sidebar="sidebar"
    data-slot="sidebar-inner"
    className="neu-ground flex h-full w-full flex-col group-data-[variant=floating]:rounded-(--neu-radius) group-data-[variant=floating]:border group-data-[variant=floating]:border-[color-mix(in_oklab,var(--neu-text)_12%,transparent)]"
  >
          {children}
        </div>
      </div>
    </div>;
}
function SidebarTriggerImpl({
  className,
  onClick,
  ...props
}) {
  const { toggleSidebar } = useSidebar();
  return <Button
    data-sidebar="trigger"
    data-slot="sidebar-trigger"
    variant="ghost"
    size="icon"
    className={cn("size-7", className)}
    onClick={(event) => {
      onClick?.(event);
      toggleSidebar();
    }}
    {...props}
  >
      <PanelLeftIcon className="scale-x-(--neu-dir)" />
      <span className="sr-only">Mostrar u ocultar la barra lateral</span>
    </Button>;
}
function SidebarRailImpl({ className, ...props }) {
  const { toggleSidebar } = useSidebar();
  return <button
    data-sidebar="rail"
    data-slot="sidebar-rail"
    aria-label="Mostrar u ocultar la barra lateral"
    tabIndex={-1}
    onClick={toggleSidebar}
    title="Mostrar u ocultar la barra lateral"
    className={cn(
      "absolute inset-y-0 z-20 hidden w-4 translate-x-[calc(var(--neu-dir)*-50%)] transition-all ease-linear group-data-[side=left]:-end-4 group-data-[side=right]:start-0 after:absolute after:inset-y-0 after:start-1/2 after:w-[2px] hover:after:bg-[color-mix(in_oklab,var(--neu-text)_12%,transparent)] motion-reduce:transition-none sm:flex",
      "in-data-[side=left]:cursor-(--neu-resize-start) in-data-[side=right]:cursor-(--neu-resize-end)",
      "[[data-side=left][data-state=collapsed]_&]:cursor-(--neu-resize-end) [[data-side=right][data-state=collapsed]_&]:cursor-(--neu-resize-start)",
      "group-data-[collapsible=offcanvas]:translate-x-0 group-data-[collapsible=offcanvas]:after:start-full hover:group-data-[collapsible=offcanvas]:bg-[color-mix(in_oklab,var(--neu-text)_6%,transparent)]",
      "[[data-side=left][data-collapsible=offcanvas]_&]:-end-2",
      "[[data-side=right][data-collapsible=offcanvas]_&]:-start-2",
      className
    )}
    {...props}
  />;
}
function SidebarInsetImpl({ className, ...props }) {
  return <main
    data-slot="sidebar-inset"
    className={cn(
      "relative flex w-full flex-1 flex-col",
      "md:peer-data-[variant=inset]:m-2 md:peer-data-[variant=inset]:rounded-(--neu-radius) md:peer-data-[variant=inset]:border md:peer-data-[variant=inset]:border-[color-mix(in_oklab,var(--neu-text)_12%,transparent)] md:peer-data-[variant=inset]:peer-data-[state=expanded]:peer-data-[side=left]:ms-0 md:peer-data-[variant=inset]:peer-data-[state=expanded]:peer-data-[side=right]:me-0",
      className
    )}
    {...props}
  />;
}
function SidebarInputImpl({
  className,
  ...props
}) {
  return <Input
    data-slot="sidebar-input"
    data-sidebar="input"
    className={cn("h-8 w-full", className)}
    {...props}
  />;
}
function SidebarHeaderImpl({ className, ...props }) {
  return <div
    data-slot="sidebar-header"
    data-sidebar="header"
    className={cn("flex flex-col gap-2 p-2", className)}
    {...props}
  />;
}
function SidebarFooterImpl({ className, ...props }) {
  return <div
    data-slot="sidebar-footer"
    data-sidebar="footer"
    className={cn("flex flex-col gap-2 p-2", className)}
    {...props}
  />;
}
function SidebarSeparatorImpl({
  className,
  ...props
}) {
  return <Separator
    data-slot="sidebar-separator"
    data-sidebar="separator"
    className={cn("mx-2 w-auto", className)}
    {...props}
  />;
}
function SidebarContentImpl({ className, ...props }) {
  return <div
    data-slot="sidebar-content"
    data-sidebar="content"
    className={cn(
      "flex min-h-0 flex-1 flex-col gap-2 overflow-auto group-data-[collapsible=icon]:overflow-hidden",
      className
    )}
    {...props}
  />;
}
function SidebarGroupImpl({ className, ...props }) {
  return <div
    data-slot="sidebar-group"
    data-sidebar="group"
    className={cn("relative flex w-full min-w-0 flex-col p-2", className)}
    {...props}
  />;
}
function SidebarGroupLabelImpl({
  className,
  asChild = false,
  ...props
}) {
  const Comp = asChild ? SlotPrimitive.Slot : "div";
  return <Comp
    data-slot="sidebar-group-label"
    data-sidebar="group-label"
    className={cn(
      "flex h-8 shrink-0 items-center rounded-[calc(var(--neu-radius)/2)] px-2 text-xs font-medium text-(--neu-text-muted) transition-[margin,opacity] duration-200 ease-linear motion-reduce:transition-none focus-visible:outline-solid focus-visible:outline-(length:--neu-ring-width) focus-visible:outline-offset-(--neu-ring-offset) focus-visible:outline-(--neu-ring) [&>svg]:size-4 [&>svg]:shrink-0",
      "group-data-[collapsible=icon]:-mt-8 group-data-[collapsible=icon]:opacity-0",
      className
    )}
    {...props}
  />;
}
function SidebarGroupActionImpl({
  className,
  asChild = false,
  ...props
}) {
  const Comp = asChild ? SlotPrimitive.Slot : "button";
  return <Comp
    data-slot="sidebar-group-action"
    data-sidebar="group-action"
    className={cn(
      "absolute top-3.5 end-3 flex aspect-square w-5 items-center justify-center rounded-[calc(var(--neu-radius)/2)] p-0 text-(--neu-text-muted) transition-transform hover:text-(--neu-text) focus-visible:outline-solid focus-visible:outline-(length:--neu-ring-width) focus-visible:outline-offset-(--neu-ring-offset) focus-visible:outline-(--neu-ring) [&>svg]:size-4 [&>svg]:shrink-0",
      // Increases the hit area of the button on mobile.
      "after:absolute after:-inset-2 md:after:hidden",
      "group-data-[collapsible=icon]:hidden",
      className
    )}
    {...props}
  />;
}
function SidebarGroupContentImpl({
  className,
  ...props
}) {
  return <div
    data-slot="sidebar-group-content"
    data-sidebar="group-content"
    className={cn("w-full text-sm", className)}
    {...props}
  />;
}
function SidebarMenuImpl({ className, ...props }) {
  return <ul
    data-slot="sidebar-menu"
    data-sidebar="menu"
    className={cn("flex w-full min-w-0 flex-col gap-1", className)}
    {...props}
  />;
}
function SidebarMenuItemImpl({ className, ...props }) {
  return <li
    data-slot="sidebar-menu-item"
    data-sidebar="menu-item"
    className={cn("group/menu-item relative", className)}
    {...props}
  />;
}
const sidebarMenuButtonVariants = cva(
  "peer/menu-button group/menu-button neu neu-active-sink neu-state-sink relative flex w-full items-center gap-2 overflow-hidden rounded-[calc(var(--neu-radius)/2)] p-2 text-start text-sm [--neu-alpha:0] [--neu-depth:0.17] [--neu-glint:0] group-has-data-[sidebar=menu-action]/menu-item:pe-8 group-data-[collapsible=icon]:size-8! group-data-[collapsible=icon]:p-2! hover:bg-[color-mix(in_oklab,var(--neu-text)_6%,transparent)] active:[--neu-alpha:inherit] active:[--neu-glint:inherit] disabled:pointer-events-none disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:opacity-50 data-[active=true]:font-medium data-[active=true]:[--neu-alpha:inherit] data-[active=true]:[--neu-glint:inherit] before:absolute before:inset-y-2 before:start-0.5 before:w-[3px] before:rounded-full data-[active=true]:before:bg-(--neu-ring) data-[state=open]:[--neu-alpha:inherit] data-[state=open]:[--neu-glint:inherit] [&>span:last-child]:truncate [&>svg]:size-4 [&>svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "",
        outline: "border border-[color-mix(in_oklab,var(--neu-text)_12%,transparent)]"
      },
      size: {
        default: "h-8 text-sm",
        sm: "h-7 text-xs",
        lg: "h-12 text-sm group-data-[collapsible=icon]:p-0!"
      }
    },
    defaultVariants: {
      variant: "default",
      size: "default"
    }
  }
);
function SidebarMenuButtonImpl({
  asChild = false,
  isActive = false,
  variant = "default",
  size = "default",
  tooltip,
  className,
  ...props
}) {
  const Comp = asChild ? SlotPrimitive.Slot : "button";
  const { isMobile, state } = useSidebar();
  const button = <Comp
    data-slot="sidebar-menu-button"
    data-sidebar="menu-button"
    data-size={size}
    data-active={isActive}
    className={cn(
      sidebarMenuButtonVariants({ variant, size }),
      isActive && "neu-pressed",
      className
    )}
    {...props}
  />;
  if (!tooltip) {
    return button;
  }
  if (typeof tooltip === "string") {
    tooltip = {
      children: tooltip
    };
  }
  return <Tooltip>
      <TooltipTrigger asChild>{button}</TooltipTrigger>
      <TooltipContent
    side="right"
    align="center"
    hidden={state !== "collapsed" || isMobile}
    {...tooltip}
  />
    </Tooltip>;
}
function SidebarMenuActionImpl({
  className,
  asChild = false,
  showOnHover = false,
  ...props
}) {
  const Comp = asChild ? SlotPrimitive.Slot : "button";
  return <Comp
    data-slot="sidebar-menu-action"
    data-sidebar="menu-action"
    className={cn(
      "absolute top-1.5 end-1 flex aspect-square w-5 items-center justify-center rounded-[calc(var(--neu-radius)/2)] p-0 text-(--neu-text-muted) transition-transform peer-hover/menu-button:text-(--neu-text) hover:text-(--neu-text) focus-visible:outline-solid focus-visible:outline-(length:--neu-ring-width) focus-visible:outline-offset-(--neu-ring-offset) focus-visible:outline-(--neu-ring) [&>svg]:size-4 [&>svg]:shrink-0",
      // Increases the hit area of the button on mobile.
      "after:absolute after:-inset-2 md:after:hidden",
      "peer-data-[size=sm]/menu-button:top-1",
      "peer-data-[size=default]/menu-button:top-1.5",
      "peer-data-[size=lg]/menu-button:top-2.5",
      "group-data-[collapsible=icon]:hidden",
      showOnHover && "group-focus-within/menu-item:opacity-100 group-hover/menu-item:opacity-100 peer-data-[active=true]/menu-button:text-(--neu-text) data-[state=open]:opacity-100 md:opacity-0",
      className
    )}
    {...props}
  />;
}
function SidebarMenuBadgeImpl({
  className,
  ...props
}) {
  return <div
    data-slot="sidebar-menu-badge"
    data-sidebar="menu-badge"
    className={cn(
      "pointer-events-none absolute end-1 flex h-5 min-w-5 items-center justify-center rounded-[calc(var(--neu-radius)/2)] px-1 text-xs font-medium text-(--neu-text-muted) tabular-nums select-none",
      "peer-hover/menu-button:text-(--neu-text) peer-data-[active=true]/menu-button:text-(--neu-text)",
      "peer-data-[size=sm]/menu-button:top-1",
      "peer-data-[size=default]/menu-button:top-1.5",
      "peer-data-[size=lg]/menu-button:top-2.5",
      "group-data-[collapsible=icon]:hidden",
      className
    )}
    {...props}
  />;
}
function SidebarMenuSkeletonImpl({
  className,
  showIcon = false,
  ...props
}) {
  const [width] = React.useState(() => {
    return `${Math.floor(Math.random() * 40) + 50}%`;
  });
  return <div
    data-slot="sidebar-menu-skeleton"
    data-sidebar="menu-skeleton"
    className={cn(
      "flex h-8 items-center gap-2 rounded-[calc(var(--neu-radius)/2)] px-2",
      className
    )}
    {...props}
  >
      {showIcon && <Skeleton className="size-4" data-sidebar="menu-skeleton-icon" />}
      <Skeleton
    className="h-4 max-w-(--skeleton-width) flex-1"
    data-sidebar="menu-skeleton-text"
    style={{
      "--skeleton-width": width
    }}
  />
    </div>;
}
function SidebarMenuSubImpl({ className, ...props }) {
  return <ul
    data-slot="sidebar-menu-sub"
    data-sidebar="menu-sub"
    className={cn(
      "mx-3.5 flex min-w-0 translate-x-[calc(var(--neu-dir)*1px)] flex-col gap-1 border-s border-[color-mix(in_oklab,var(--neu-text)_12%,transparent)] px-2.5 py-0.5",
      "group-data-[collapsible=icon]:hidden",
      className
    )}
    {...props}
  />;
}
function SidebarMenuSubItemImpl({
  className,
  ...props
}) {
  return <li
    data-slot="sidebar-menu-sub-item"
    data-sidebar="menu-sub-item"
    className={cn("group/menu-sub-item relative", className)}
    {...props}
  />;
}
function SidebarMenuSubButtonImpl({
  asChild = false,
  size = "md",
  isActive = false,
  className,
  ...props
}) {
  const Comp = asChild ? SlotPrimitive.Slot : "a";
  return <Comp
    data-slot="sidebar-menu-sub-button"
    data-sidebar="menu-sub-button"
    data-size={size}
    data-active={isActive}
    className={cn(
      "neu neu-active-sink flex h-7 min-w-0 translate-x-[calc(var(--neu-dir)*-1px)] items-center gap-2 overflow-hidden rounded-[calc(var(--neu-radius)/2)] px-2 [--neu-alpha:0] [--neu-depth:0.17] [--neu-glint:0] hover:bg-[color-mix(in_oklab,var(--neu-text)_6%,transparent)] active:[--neu-alpha:inherit] active:[--neu-glint:inherit] disabled:pointer-events-none disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:opacity-50 data-[active=true]:[--neu-alpha:inherit] data-[active=true]:[--neu-glint:inherit] [&>span:last-child]:truncate [&>svg]:size-4 [&>svg]:shrink-0",
      size === "sm" && "text-xs",
      size === "md" && "text-sm",
      "group-data-[collapsible=icon]:hidden",
      isActive && "neu-pressed",
      className
    )}
    {...props}
  />;
}
export {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupAction,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInput,
  SidebarInset,
  SidebarMenu,
  SidebarMenuAction,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarMenuSkeleton,
  SidebarMenuSub,
  SidebarMenuSubButton,
  SidebarMenuSubItem,
  SidebarProvider,
  SidebarRail,
  SidebarSeparator,
  SidebarTrigger,
  useSidebar
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const SidebarProvider = React.forwardRef(function SidebarProvider(props, ref) {
  return SidebarProviderImpl(ref ? { ...props, ref } : props)
})
const Sidebar = React.forwardRef(function Sidebar(props, ref) {
  return SidebarImpl(ref ? { ...props, ref } : props)
})
const SidebarTrigger = React.forwardRef(function SidebarTrigger(props, ref) {
  return SidebarTriggerImpl(ref ? { ...props, ref } : props)
})
const SidebarRail = React.forwardRef(function SidebarRail(props, ref) {
  return SidebarRailImpl(ref ? { ...props, ref } : props)
})
const SidebarInset = React.forwardRef(function SidebarInset(props, ref) {
  return SidebarInsetImpl(ref ? { ...props, ref } : props)
})
const SidebarInput = React.forwardRef(function SidebarInput(props, ref) {
  return SidebarInputImpl(ref ? { ...props, ref } : props)
})
const SidebarHeader = React.forwardRef(function SidebarHeader(props, ref) {
  return SidebarHeaderImpl(ref ? { ...props, ref } : props)
})
const SidebarFooter = React.forwardRef(function SidebarFooter(props, ref) {
  return SidebarFooterImpl(ref ? { ...props, ref } : props)
})
const SidebarSeparator = React.forwardRef(function SidebarSeparator(props, ref) {
  return SidebarSeparatorImpl(ref ? { ...props, ref } : props)
})
const SidebarContent = React.forwardRef(function SidebarContent(props, ref) {
  return SidebarContentImpl(ref ? { ...props, ref } : props)
})
const SidebarGroup = React.forwardRef(function SidebarGroup(props, ref) {
  return SidebarGroupImpl(ref ? { ...props, ref } : props)
})
const SidebarGroupLabel = React.forwardRef(function SidebarGroupLabel(props, ref) {
  return SidebarGroupLabelImpl(ref ? { ...props, ref } : props)
})
const SidebarGroupAction = React.forwardRef(function SidebarGroupAction(props, ref) {
  return SidebarGroupActionImpl(ref ? { ...props, ref } : props)
})
const SidebarGroupContent = React.forwardRef(function SidebarGroupContent(props, ref) {
  return SidebarGroupContentImpl(ref ? { ...props, ref } : props)
})
const SidebarMenu = React.forwardRef(function SidebarMenu(props, ref) {
  return SidebarMenuImpl(ref ? { ...props, ref } : props)
})
const SidebarMenuItem = React.forwardRef(function SidebarMenuItem(props, ref) {
  return SidebarMenuItemImpl(ref ? { ...props, ref } : props)
})
const SidebarMenuButton = React.forwardRef(function SidebarMenuButton(props, ref) {
  return SidebarMenuButtonImpl(ref ? { ...props, ref } : props)
})
const SidebarMenuAction = React.forwardRef(function SidebarMenuAction(props, ref) {
  return SidebarMenuActionImpl(ref ? { ...props, ref } : props)
})
const SidebarMenuBadge = React.forwardRef(function SidebarMenuBadge(props, ref) {
  return SidebarMenuBadgeImpl(ref ? { ...props, ref } : props)
})
const SidebarMenuSkeleton = React.forwardRef(function SidebarMenuSkeleton(props, ref) {
  return SidebarMenuSkeletonImpl(ref ? { ...props, ref } : props)
})
const SidebarMenuSub = React.forwardRef(function SidebarMenuSub(props, ref) {
  return SidebarMenuSubImpl(ref ? { ...props, ref } : props)
})
const SidebarMenuSubItem = React.forwardRef(function SidebarMenuSubItem(props, ref) {
  return SidebarMenuSubItemImpl(ref ? { ...props, ref } : props)
})
const SidebarMenuSubButton = React.forwardRef(function SidebarMenuSubButton(props, ref) {
  return SidebarMenuSubButtonImpl(ref ? { ...props, ref } : props)
})
