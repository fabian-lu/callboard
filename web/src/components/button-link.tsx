import Link from "next/link";
import type { VariantProps } from "class-variance-authority";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** A Next <Link> that looks like a Button (avoids rendering a <button> inside an <a>). */
export function ButtonLink({
  href,
  variant,
  size,
  className,
  children,
  ...rest
}: { href: string; className?: string; children: React.ReactNode } & VariantProps<typeof buttonVariants> &
  Omit<React.ComponentProps<typeof Link>, "href" | "className">) {
  return (
    <Link href={href} className={cn(buttonVariants({ variant, size }), className)} {...rest}>
      {children}
    </Link>
  );
}
