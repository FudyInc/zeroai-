// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
"use client";
import * as React from "react";
import { OTPInput, OTPInputContext } from "input-otp";
import { MinusIcon } from "lucide-react";
import { cn } from "@/lib/utils";
function InputOTPImpl({
  className,
  containerClassName,
  ...props
}) {
  return <OTPInput
    data-slot="input-otp"
    containerClassName={cn(
      "flex items-center gap-2 has-disabled:opacity-50",
      containerClassName
    )}
    spellCheck={false}
    className={cn("disabled:cursor-not-allowed", className)}
    {...props}
  />;
}
function InputOTPGroupImpl({ className, ...props }) {
  return <div
    data-slot="input-otp-group"
    className={cn("flex items-center gap-1.5", className)}
    {...props}
  />;
}
function InputOTPSlotImpl({
  index,
  className,
  ...props
}) {
  const inputOTPContext = React.useContext(OTPInputContext);
  const { char, hasFakeCaret, isActive } = inputOTPContext?.slots[index] ?? {};
  return <div
    data-slot="input-otp-slot"
    data-active={isActive}
    className={cn(
      "neu-pressed neu-field neu-concave relative flex h-9 w-9 items-center justify-center rounded-[calc(var(--neu-radius)/2)] text-sm [--neu-depth:0.33] aria-invalid:border-2 aria-invalid:border-destructive data-[active=true]:z-10 data-[active=true]:outline-(length:--neu-ring-width) data-[active=true]:outline-offset-(--neu-ring-offset) data-[active=true]:outline-[color:var(--neu-ring)] data-[active=true]:aria-invalid:outline-destructive",
      className
    )}
    {...props}
  >
      {char}
      {hasFakeCaret && <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <div className="animate-caret-blink h-4 w-px bg-current duration-1000 motion-reduce:animate-none" />
        </div>}
    </div>;
}
function InputOTPSeparatorImpl({
  className,
  ...props
}) {
  return <div
    data-slot="input-otp-separator"
    className={cn("flex items-center", className)}
    role="separator"
    {...props}
  >
      <MinusIcon className="size-4 text-(--neu-text-muted)" />
    </div>;
}
export {
  InputOTP,
  InputOTPGroup,
  InputOTPSeparator,
  InputOTPSlot
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const InputOTP = React.forwardRef(function InputOTP(props, ref) {
  return InputOTPImpl(ref ? { ...props, ref } : props)
})
const InputOTPGroup = React.forwardRef(function InputOTPGroup(props, ref) {
  return InputOTPGroupImpl(ref ? { ...props, ref } : props)
})
const InputOTPSlot = React.forwardRef(function InputOTPSlot(props, ref) {
  return InputOTPSlotImpl(ref ? { ...props, ref } : props)
})
const InputOTPSeparator = React.forwardRef(function InputOTPSeparator(props, ref) {
  return InputOTPSeparatorImpl(ref ? { ...props, ref } : props)
})
