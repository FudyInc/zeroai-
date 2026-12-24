// Pack neu (neu.beyondtheinnovation.com), convertido de TSX para React 18.
"use client";
import * as React from "react";
import { Slot as SlotPrimitive } from "radix-ui";
import {
  Controller,
  FormProvider,
  useFormContext,
  useFormState
} from "react-hook-form";
import { cn } from "@/lib/utils";
import { Label } from "@/components/ui/neu/label";
const Form = FormProvider;
const FormFieldContext = React.createContext(
  {}
);
const FormField = ({
  ...props
}) => {
  return <FormFieldContext.Provider value={{ name: props.name }}>
      <Controller {...props} />
    </FormFieldContext.Provider>;
};
const useFormField = () => {
  const fieldContext = React.useContext(FormFieldContext);
  const itemContext = React.useContext(FormItemContext);
  const { getFieldState } = useFormContext();
  const formState = useFormState({ name: fieldContext.name });
  const fieldState = getFieldState(fieldContext.name, formState);
  if (!fieldContext) {
    throw new Error("useFormField should be used within <FormField>");
  }
  const { id } = itemContext;
  return {
    id,
    name: fieldContext.name,
    formItemId: `${id}-form-item`,
    formDescriptionId: `${id}-form-item-description`,
    formMessageId: `${id}-form-item-message`,
    ...fieldState
  };
};
const FormItemContext = React.createContext(
  {}
);
function FormItemImpl({ className, ...props }) {
  const id = React.useId();
  return <FormItemContext.Provider value={{ id }}>
      <div
    data-slot="form-item"
    className={cn("grid gap-2", className)}
    {...props}
  />
    </FormItemContext.Provider>;
}
function FormLabelImpl({
  className,
  ...props
}) {
  const { error, formItemId } = useFormField();
  return <Label
    data-slot="form-label"
    data-error={!!error}
    className={cn("data-[error=true]:text-destructive", className)}
    htmlFor={formItemId}
    {...props}
  />;
}
function FormControlImpl({
  ...props
}) {
  const { error, formItemId, formDescriptionId, formMessageId } = useFormField();
  return <SlotPrimitive.Slot
    data-slot="form-control"
    id={formItemId}
    aria-describedby={!error ? `${formDescriptionId}` : `${formDescriptionId} ${formMessageId}`}
    aria-invalid={!!error}
    {...props}
  />;
}
function FormDescriptionImpl({ className, ...props }) {
  const { formDescriptionId } = useFormField();
  return <p
    data-slot="form-description"
    id={formDescriptionId}
    className={cn("text-sm text-(--neu-text-muted)", className)}
    {...props}
  />;
}
function FormMessageImpl({ className, ...props }) {
  const { error, formMessageId } = useFormField();
  const body = error ? String(error?.message ?? "") : props.children;
  if (!body) {
    return null;
  }
  return <p
    data-slot="form-message"
    id={formMessageId}
    className={cn("text-sm text-destructive", className)}
    {...props}
  >
      {body}
    </p>;
}
export {
  Form,
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
  useFormField
};

/* ZEROAI: React 18 no pasa `ref` como prop; forwardRef lo devuelve a la implementación. */
const FormItem = React.forwardRef(function FormItem(props, ref) {
  return FormItemImpl(ref ? { ...props, ref } : props)
})
const FormLabel = React.forwardRef(function FormLabel(props, ref) {
  return FormLabelImpl(ref ? { ...props, ref } : props)
})
const FormControl = React.forwardRef(function FormControl(props, ref) {
  return FormControlImpl(ref ? { ...props, ref } : props)
})
const FormDescription = React.forwardRef(function FormDescription(props, ref) {
  return FormDescriptionImpl(ref ? { ...props, ref } : props)
})
const FormMessage = React.forwardRef(function FormMessage(props, ref) {
  return FormMessageImpl(ref ? { ...props, ref } : props)
})
