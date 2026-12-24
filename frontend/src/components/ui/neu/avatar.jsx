// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { Avatar as AvatarPrimitive } from "radix-ui";
import { cn } from "@/lib/utils";
function AvatarImpl({
  className,
  size = "default",
  ...props
}) {
  return <AvatarPrimitive.Root
    data-slot="avatar"
    data-size={size}
    className={cn(
      "neu group/avatar relative flex size-8 shrink-0 rounded-full select-none [--neu-depth:0.17] data-[size=lg]:size-10 data-[size=sm]:size-6",
      className
    )}
    {...props}
  />;
}
function AvatarImageImpl({
  className,
  ...props
}) {
  return <AvatarPrimitive.Image
    data-slot="avatar-image"
    className={cn(
      "aspect-square size-full rounded-full [corner-shape:var(--neu-corner)] object-cover",
      className
    )}
    {...props}
  />;
}
function AvatarFallbackImpl({
  className,
  ...props
}) {
  return <AvatarPrimitive.Fallback
    data-slot="avatar-fallback"
    className={cn(
      "neu-pressed flex size-full items-center justify-center rounded-full text-sm text-(--neu-text-muted) group-data-[size=sm]/avatar:text-xs",
      className
    )}
    {...props}
  />;
}
function AvatarBadgeImpl({ className, ...props }) {
  return <span
    data-slot="avatar-badge"
    className={cn(
      "absolute end-0 bottom-0 z-10 inline-flex items-center justify-center rounded-full [corner-shape:var(--neu-corner)] bg-(--neu-ring) text-(--neu-surface) ring-2 ring-(--neu-surface) select-none",
      "group-data-[size=sm]/avatar:size-2 group-data-[size=sm]/avatar:[&>svg]:hidden",
      "group-data-[size=default]/avatar:size-2.5 group-data-[size=default]/avatar:[&>svg]:size-2",
      "group-data-[size=lg]/avatar:size-3 group-data-[size=lg]/avatar:[&>svg]:size-2",
      className
    )}
    {...props}
  />;
}
function AvatarGroupImpl({ className, ...props }) {
  return <div
    data-slot="avatar-group"
    className={cn(
      "group/avatar-group flex -space-x-2 *:data-[slot=avatar]:outline-2 *:data-[slot=avatar]:outline-(--neu-surface)",
      className
    )}
    {...props}
  />;
}
function AvatarGroupCountImpl({
  className,
  ...props
}) {
  return <div
    data-slot="avatar-group-count"
    className={cn(
      "neu relative flex size-8 shrink-0 items-center justify-center rounded-full text-sm text-(--neu-text-muted) outline-2 outline-(--neu-surface) [--neu-depth:0.17] group-has-data-[size=lg]/avatar-group:size-10 group-has-data-[size=sm]/avatar-group:size-6 [&>svg]:size-4 group-has-data-[size=lg]/avatar-group:[&>svg]:size-5 group-has-data-[size=sm]/avatar-group:[&>svg]:size-3",
      className
    )}
    {...props}
  />;
}
export {
  Avatar,
  AvatarBadge,
  AvatarFallback,
  AvatarGroup,
  AvatarGroupCount,
  AvatarImage
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Avatar = React.forwardRef(function Avatar(props, ref) {
  return AvatarImpl(ref ? { ...props, ref } : props)
})
const AvatarImage = React.forwardRef(function AvatarImage(props, ref) {
  return AvatarImageImpl(ref ? { ...props, ref } : props)
})
const AvatarFallback = React.forwardRef(function AvatarFallback(props, ref) {
  return AvatarFallbackImpl(ref ? { ...props, ref } : props)
})
const AvatarBadge = React.forwardRef(function AvatarBadge(props, ref) {
  return AvatarBadgeImpl(ref ? { ...props, ref } : props)
})
const AvatarGroup = React.forwardRef(function AvatarGroup(props, ref) {
  return AvatarGroupImpl(ref ? { ...props, ref } : props)
})
const AvatarGroupCount = React.forwardRef(function AvatarGroupCount(props, ref) {
  return AvatarGroupCountImpl(ref ? { ...props, ref } : props)
})
