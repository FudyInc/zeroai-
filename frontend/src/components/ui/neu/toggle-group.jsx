// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
"use client";
import * as React from "react";
import { ToggleGroup as ToggleGroupPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
import {
  keyRadiusClasses,
  SlidingKey,
  useSlidingKey
} from "@/components/ui/neu/sliding-key";
import { toggleChipVariants } from "@/components/ui/neu/toggle";
const ToggleGroupContext = React.createContext({
  size: "default",
  variant: "default",
  spacing: 0
});
function ToggleGroupImpl({
  className,
  variant,
  size,
  spacing = 0,
  children,
  ref,
  ...props
}) {
  const { ref: groupRef, rect: key } = useSlidingKey(
    "[data-slot=toggle-group-item][data-state=on]",
    props.type === "single",
    ref
  );
  return <ToggleGroupPrimitive.Root
    data-slot="toggle-group"
    data-variant={variant}
    data-size={size}
    data-spacing={spacing}
    data-orientation={props.orientation}
    data-key={key ? "sliding" : "item"}
    ref={groupRef}
    style={{ "--gap": spacing }}
    className={cn(
      "neu-pressed neu-concave group/toggle-group relative flex w-fit items-center gap-[max(--spacing(0.5),--spacing(var(--gap)))] p-1 [--neu-depth:0.25] data-[orientation=vertical]:flex-col data-[orientation=vertical]:items-stretch",
      className
    )}
    {...props}
  >
      <SlidingKey rect={key} />
      <ToggleGroupContext.Provider value={{ variant, size, spacing }}>
        {children}
      </ToggleGroupContext.Provider>
    </ToggleGroupPrimitive.Root>;
}
function ToggleGroupItemImpl({
  className,
  children,
  variant = "default",
  size = "default",
  ...props
}) {
  const context = React.useContext(ToggleGroupContext);
  return <ToggleGroupPrimitive.Item
    data-slot="toggle-group-item"
    data-variant={context.variant || variant}
    data-size={context.size || size}
    data-spacing={context.spacing}
    className={cn(
      toggleChipVariants({
        variant: context.variant || variant,
        size: context.size || size
      }),
      keyRadiusClasses,
      "relative shrink-0 focus:z-10 focus-visible:z-10 group-data-[key=sliding]/toggle-group:[background:none] group-data-[key=sliding]/toggle-group:[box-shadow:none]",
      className
    )}
    {...props}
  >
      {children}
    </ToggleGroupPrimitive.Item>;
}
export {
  ToggleGroup,
  ToggleGroupItem
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const ToggleGroup = React.forwardRef(function ToggleGroup(props, ref) {
  return ToggleGroupImpl(ref ? { ...props, ref } : props)
})
const ToggleGroupItem = React.forwardRef(function ToggleGroupItem(props, ref) {
  return ToggleGroupItemImpl(ref ? { ...props, ref } : props)
})
