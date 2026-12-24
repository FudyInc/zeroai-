// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
"use client";
import {
  CircleCheckIcon,
  InfoIcon,
  Loader2Icon,
  OctagonXIcon,
  TriangleAlertIcon
} from "lucide-react";
import { Toaster as Sonner } from "sonner";
import { cn } from "@/lib/utils";
const focusRing = "focus-visible:outline-solid! focus-visible:outline-(length:--neu-ring-width)! focus-visible:outline-offset-(--neu-ring-offset)! focus-visible:outline-[color:var(--neu-ring)]!";
const Toaster = ({
  theme = "system",
  toastOptions,
  ...props
}) => {
  const classNames = toastOptions?.classNames;
  return <Sonner
    theme={theme}
    className="neu-ground toaster group"
    icons={{
      success: <CircleCheckIcon className="size-4" />,
      info: <InfoIcon className="size-4" />,
      warning: <TriangleAlertIcon className="size-4" />,
      error: <OctagonXIcon className="size-4" />,
      loading: <span className="inline-flex animate-spin">
            <Loader2Icon className="size-4" />
          </span>
    }}
    style={{
      "--normal-bg": "var(--neu-surface)",
      "--normal-text": "var(--neu-text)",
      "--normal-border": "color-mix(in oklab, var(--neu-text) 12%, transparent)",
      "--border-radius": "calc(var(--neu-radius) * 0.75)"
    }}
    toastOptions={{
      ...toastOptions,
      classNames: {
        ...classNames,
        toast: cn(focusRing, classNames?.toast),
        description: cn("text-(--neu-text-muted)!", classNames?.description),
        actionButton: cn(focusRing, classNames?.actionButton),
        cancelButton: cn(focusRing, classNames?.cancelButton),
        closeButton: cn(focusRing, classNames?.closeButton)
      }
    }}
    {...props}
  />;
};
export {
  Toaster
};
