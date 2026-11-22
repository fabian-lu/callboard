import Image from "next/image";
import { cn } from "@/lib/utils";

export type Pose = "avatar" | "thinking" | "presenting" | "happy" | "waiting";

/** Entrance effects for the whole drawing. Each pose also moves a little on its own (see `still`). */
const MOTION = {
  none: "",
  pop: "cb-anim animate-[cb-pop_.5s_cubic-bezier(.3,1.5,.5,1)_both]",
} as const;

/**
 * The flap-tile announcer, Callboard's assistant. Light backgrounds only: its body is black.
 * By default each pose has a small idle movement (blinking, swinging legs, a flipping board),
 * built into the SVGs in /brand/characters/motion (design/characters/build_motion.py).
 * `still` shows the plain drawing.
 */
export function Character({
  pose,
  size = 64,
  motion = "none",
  alt = "",
  still = false,
  className,
}: {
  pose: Pose;
  size?: number;
  motion?: keyof typeof MOTION;
  alt?: string;
  still?: boolean;
  className?: string;
}) {
  return (
    <Image
      src={`/brand/characters/${still ? "" : "motion/"}${pose}.svg`}
      width={size}
      height={size}
      alt={alt}
      aria-hidden={alt ? undefined : true}
      draggable={false}
      unoptimized
      className={cn("shrink-0 select-none", MOTION[motion], className)}
    />
  );
}

/** Empty states: the character plus a short line and an optional action. */
export function EmptyState({ pose = "waiting", title, children }: { pose?: Pose; title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 py-10 text-center">
      <Character pose={pose} size={150} motion="pop" />
      <div className="text-[19px] font-bold">{title}</div>
      {children && <div className="max-w-md text-[14.5px] text-black/70">{children}</div>}
    </div>
  );
}
