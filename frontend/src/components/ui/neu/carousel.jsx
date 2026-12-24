// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
"use client";
import * as React from "react";
import useEmblaCarousel from "embla-carousel-react";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/neu/button";
const CarouselContext = React.createContext(null);
function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
function useCarousel() {
  const context = React.useContext(CarouselContext);
  if (!context) {
    throw new Error("useCarousel must be used within a <Carousel />");
  }
  return context;
}
function CarouselImpl({
  orientation = "horizontal",
  opts,
  setApi,
  plugins,
  className,
  children,
  ...props
}) {
  const [carouselRef, api] = useEmblaCarousel(
    {
      ...opts,
      axis: orientation === "horizontal" ? "x" : "y"
    },
    plugins
  );
  const [canScrollPrev, setCanScrollPrev] = React.useState(false);
  const [canScrollNext, setCanScrollNext] = React.useState(false);
  const onSelect = React.useCallback((api2) => {
    if (!api2) return;
    setCanScrollPrev(api2.canScrollPrev());
    setCanScrollNext(api2.canScrollNext());
  }, []);
  const scrollPrev = React.useCallback(() => {
    api?.scrollPrev(prefersReducedMotion());
  }, [api]);
  const scrollNext = React.useCallback(() => {
    api?.scrollNext(prefersReducedMotion());
  }, [api]);
  const handleKeyDown = React.useCallback(
    (event) => {
      const [prevKey, nextKey] = orientation === "vertical" ? ["ArrowUp", "ArrowDown"] : opts?.direction === "rtl" ? ["ArrowRight", "ArrowLeft"] : ["ArrowLeft", "ArrowRight"];
      if (event.key === prevKey) {
        event.preventDefault();
        scrollPrev();
      } else if (event.key === nextKey) {
        event.preventDefault();
        scrollNext();
      }
    },
    [orientation, opts?.direction, scrollPrev, scrollNext]
  );
  React.useEffect(() => {
    if (!api || !setApi) return;
    setApi(api);
  }, [api, setApi]);
  React.useEffect(() => {
    if (!api) return;
    onSelect(api);
    api.on("reInit", onSelect);
    api.on("select", onSelect);
    return () => {
      api?.off("reInit", onSelect);
      api?.off("select", onSelect);
    };
  }, [api, onSelect]);
  return <CarouselContext.Provider
    value={{
      carouselRef,
      api,
      opts,
      orientation: orientation || (opts?.axis === "y" ? "vertical" : "horizontal"),
      scrollPrev,
      scrollNext,
      canScrollPrev,
      canScrollNext
    }}
  >
      <div
    onKeyDownCapture={handleKeyDown}
    className={cn("relative", className)}
    role="region"
    aria-roledescription="carousel"
    data-slot="carousel"
    {...props}
  >
        {children}
      </div>
    </CarouselContext.Provider>;
}
function CarouselContentImpl({ className, ...props }) {
  const { carouselRef, orientation } = useCarousel();
  return <div
    ref={carouselRef}
    className="overflow-hidden"
    data-slot="carousel-content"
  >
      <div
    className={cn(
      "flex",
      orientation === "horizontal" ? "-ms-4" : "-mt-4 flex-col",
      className
    )}
    {...props}
  />
    </div>;
}
function CarouselItemImpl({ className, ...props }) {
  const { orientation } = useCarousel();
  return <div
    role="group"
    aria-roledescription="slide"
    data-slot="carousel-item"
    className={cn(
      "min-w-0 shrink-0 grow-0 basis-full",
      orientation === "horizontal" ? "ps-4" : "pt-4",
      className
    )}
    {...props}
  />;
}
function CarouselPreviousImpl({
  className,
  variant = "outline",
  size = "icon",
  ...props
}) {
  const { orientation, scrollPrev, canScrollPrev } = useCarousel();
  return <Button
    data-slot="carousel-previous"
    variant={variant}
    size={size}
    className={cn(
      "absolute size-8 touch-manipulation rounded-full [--neu-depth:0.33]",
      orientation === "horizontal" ? "top-1/2 -start-12 -translate-y-1/2" : "-top-12 left-1/2 -translate-x-1/2",
      className
    )}
    disabled={!canScrollPrev}
    onClick={scrollPrev}
    {...props}
  >
      <ArrowLeft
    className={orientation === "horizontal" ? "scale-x-(--neu-dir)" : "rotate-90"}
  />
      <span className="sr-only">Diapositiva anterior</span>
    </Button>;
}
function CarouselNextImpl({
  className,
  variant = "outline",
  size = "icon",
  ...props
}) {
  const { orientation, scrollNext, canScrollNext } = useCarousel();
  return <Button
    data-slot="carousel-next"
    variant={variant}
    size={size}
    className={cn(
      "absolute size-8 touch-manipulation rounded-full [--neu-depth:0.33]",
      orientation === "horizontal" ? "top-1/2 -end-12 -translate-y-1/2" : "-bottom-12 left-1/2 -translate-x-1/2",
      className
    )}
    disabled={!canScrollNext}
    onClick={scrollNext}
    {...props}
  >
      <ArrowRight
    className={orientation === "horizontal" ? "scale-x-(--neu-dir)" : "rotate-90"}
  />
      <span className="sr-only">Diapositiva siguiente</span>
    </Button>;
}
export {
  Carousel,
  CarouselContent,
  CarouselItem,
  CarouselNext,
  CarouselPrevious,
  useCarousel
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const Carousel = React.forwardRef(function Carousel(props, ref) {
  return CarouselImpl(ref ? { ...props, ref } : props)
})
const CarouselContent = React.forwardRef(function CarouselContent(props, ref) {
  return CarouselContentImpl(ref ? { ...props, ref } : props)
})
const CarouselItem = React.forwardRef(function CarouselItem(props, ref) {
  return CarouselItemImpl(ref ? { ...props, ref } : props)
})
const CarouselPrevious = React.forwardRef(function CarouselPrevious(props, ref) {
  return CarouselPreviousImpl(ref ? { ...props, ref } : props)
})
const CarouselNext = React.forwardRef(function CarouselNext(props, ref) {
  return CarouselNextImpl(ref ? { ...props, ref } : props)
})
