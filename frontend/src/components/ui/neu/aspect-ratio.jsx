// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
import * as React from "react"
"use client";
import { AspectRatio as AspectRatioPrimitive } from "radix-ui";
function AspectRatioImpl({
  ...props
}) {
  return <AspectRatioPrimitive.Root data-slot="aspect-ratio" {...props} />;
}
export {
  AspectRatio
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const AspectRatio = React.forwardRef(function AspectRatio(props, ref) {
  return AspectRatioImpl(ref ? { ...props, ref } : props)
})
