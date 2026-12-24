// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { GripVerticalIcon } from "lucide-react";
import * as ResizablePrimitive from "react-resizable-panels";
import { cn } from "@/lib/utils";
function ResizablePanelGroupImpl({
  className,
  ...props
}) {
  return <ResizablePrimitive.Group
    data-slot="resizable-panel-group"
    className={cn(
      "flex h-full w-full aria-[orientation=vertical]:flex-col",
      className
    )}
    {...props}
  />;
}
function ResizablePanelImpl({ ...props }) {
  return <ResizablePrimitive.Panel data-slot="resizable-panel" {...props} />;
}
function ResizableHandleImpl({
  withHandle,
  className,
  ...props
}) {
  return <ResizablePrimitive.Separator
    data-slot="resizable-handle"
    className={cn(
      "neu-line relative flex items-center justify-center after:absolute after:inset-y-0 after:left-1/2 after:w-2 after:-translate-x-1/2 focus-visible:outline-solid focus-visible:outline-(length:--neu-ring-width) focus-visible:outline-offset-1 focus-visible:outline-[color:var(--neu-ring)] aria-[orientation=horizontal]:w-full aria-[orientation=horizontal]:after:left-0 aria-[orientation=horizontal]:after:h-2 aria-[orientation=horizontal]:after:w-full aria-[orientation=horizontal]:after:translate-x-0 aria-[orientation=horizontal]:after:-translate-y-1/2 [&[aria-orientation=horizontal]>div]:rotate-90",
      className
    )}
    {...props}
  >
      {withHandle && <div className="neu z-10 flex h-4 w-3 items-center justify-center [--neu-depth:0.17] [--neu-radius:4px]">
          <GripVerticalIcon className="size-2.5 text-(--neu-text-muted)" />
        </div>}
    </ResizablePrimitive.Separator>;
}
export {
  ResizableHandle,
  ResizablePanel,
  ResizablePanelGroup
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const ResizablePanelGroup = React.forwardRef(function ResizablePanelGroup(props, ref) {
  return ResizablePanelGroupImpl(ref ? { ...props, ref } : props)
})
const ResizablePanel = React.forwardRef(function ResizablePanel(props, ref) {
  return ResizablePanelImpl(ref ? { ...props, ref } : props)
})
const ResizableHandle = React.forwardRef(function ResizableHandle(props, ref) {
  return ResizableHandleImpl(ref ? { ...props, ref } : props)
})
