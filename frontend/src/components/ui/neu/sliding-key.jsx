// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
"use client";
import * as React from "react";
import { cn } from "@/lib/utils";
import { capFaceClasses, capLiftSmClasses } from "@/components/ui/neu/knob";
const keyRadiusClasses = "rounded-[max(0px,calc(var(--neu-radius)-4px))]";
function useSlidingKey(selector, enabled, forwardedRef) {
  const nodeRef = React.useRef(null);
  const [rect, setRect] = React.useState(null);
  React.useImperativeHandle(forwardedRef, () => nodeRef.current);
  React.useLayoutEffect(() => {
    const container = nodeRef.current;
    if (!container || !enabled) {
      setRect(null);
      return;
    }
    function measure() {
      const target = container?.querySelector(selector);
      setRect(
        target ? {
          left: target.offsetLeft,
          top: target.offsetTop,
          width: target.offsetWidth,
          height: target.offsetHeight
        } : null
      );
    }
    measure();
    const resize = new ResizeObserver(measure);
    resize.observe(container);
    const mutation = new MutationObserver(measure);
    mutation.observe(container, {
      attributeFilter: ["data-state"],
      subtree: true
    });
    return () => {
      resize.disconnect();
      mutation.disconnect();
    };
  }, [selector, enabled]);
  return { ref: nodeRef, rect };
}
function SlidingKeyImpl({
  rect,
  className
}) {
  if (!rect) return null;
  return <span
    aria-hidden
    data-slot="sliding-key"
    className={cn(
      capFaceClasses,
      capLiftSmClasses,
      keyRadiusClasses,
      "pointer-events-none absolute top-0 left-0 [transition:translate_240ms_cubic-bezier(0.23,1,0.32,1),width_240ms_cubic-bezier(0.23,1,0.32,1),height_240ms_cubic-bezier(0.23,1,0.32,1)] motion-reduce:[transition:none]",
      className
    )}
    style={{
      translate: `${rect.left}px ${rect.top}px`,
      width: rect.width,
      height: rect.height
    }}
  />;
}
export {
  SlidingKey,
  keyRadiusClasses,
  useSlidingKey
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const SlidingKey = React.forwardRef(function SlidingKey(props, ref) {
  return SlidingKeyImpl(ref ? { ...props, ref } : props)
})
