import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { clsx } from "clsx";
import { forwardRef, type ButtonHTMLAttributes } from "react";

/** One `primary` button per screen at most (front-design-system). */
export const buttonVariants = cva(
  [
    "inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center gap-2",
    "rounded-ctl border border-solid px-4 font-sans",
    "motion-safe:transition-colors motion-safe:duration-150",
    "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-late",
    "aria-disabled:cursor-default aria-disabled:opacity-50",
  ],
  {
    variants: {
      variant: {
        primary:
          "border-late bg-late font-semibold text-on-late hover:border-late-d hover:bg-late-d",
        outline: "border-field bg-transparent font-semibold text-ink hover:bg-ink/5",
        quiet: "border-transparent bg-transparent font-normal text-ink hover:bg-ink/5",
        link: "border-transparent bg-transparent font-normal text-late underline hover:bg-ink/5",
      },
    },
    defaultVariants: { variant: "outline" },
  },
);

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean };

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { asChild = false, variant, className, type, ...props },
  ref,
) {
  const Component = asChild ? Slot : "button";
  return (
    <Component
      ref={ref}
      type={asChild ? type : (type ?? "button")}
      className={clsx(buttonVariants({ variant }), className)}
      {...props}
    />
  );
});
