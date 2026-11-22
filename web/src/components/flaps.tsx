"use client";

import { motion } from "motion/react";
import { cn } from "@/lib/utils";

/** Monochrome split-flap counter, e.g. 044. Flips in when the value changes. */
export function Flaps({
  value,
  digits = 3,
  size = "md",
  tone = "default",
  className,
}: {
  value: number;
  digits?: number;
  size?: "sm" | "md" | "lg";
  tone?: "default" | "urgent" | "estimated";
  className?: string;
}) {
  const str = String(Math.max(0, Math.min(value, 10 ** digits - 1))).padStart(digits, "0");
  const dims = {
    sm: "h-[22px] w-[16px] text-[13px]",
    md: "h-[34px] w-[25px] text-[21px]",
    lg: "h-[52px] w-[38px] text-[34px]",
  }[size];
  return (
    <span className={cn("inline-flex gap-[2px] [perspective:400px]", className)} aria-label={String(value)}>
      {[...str].map((c, i) => (
        <motion.span
          key={`${i}-${c}`}
          initial={{ rotateX: -90, opacity: 0.4 }}
          animate={{ rotateX: 0, opacity: 1 }}
          transition={{ delay: i * 0.05, type: "spring", stiffness: 260, damping: 18 }}
          className={cn(
            "relative grid place-items-center bg-[linear-gradient(#1a1a1a_50%,#0d0d0d_50%)] font-mono font-bold leading-none",
            "after:absolute after:inset-x-0 after:top-1/2 after:h-px after:bg-black/80",
            dims,
            tone === "urgent" ? "text-[#ff6a4d]" : tone === "estimated" ? "text-[#bdb6a8]" : "text-white",
          )}
        >
          {c}
        </motion.span>
      ))}
    </span>
  );
}
