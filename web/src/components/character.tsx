import Image from "next/image";
import { cn } from "@/lib/utils";

export type Pose = "avatar" | "thinking" | "presenting" | "happy" | "waiting";

const MOTION = {
  none: "",
  bob: "cb-anim animate-[cb-bob_2.4s_ease-in-out_infinite]",
  think: "cb-anim animate-[cb-think_1.1s_ease-in-out_infinite]",
  pop: "cb-anim animate-[cb-pop_.5s_cubic-bezier(.3,1.5,.5,1)_both]",
} as const;

/** The flap-tile announcer, Callboard's assistant. Light backgrounds only: its body is black. */
export function Character({
  pose,
  size = 64,
  motion = "none",
  alt = "",
  className,
}: {
  pose: Pose;
  size?: number;
  motion?: keyof typeof MOTION;
  alt?: string;
  className?: string;
}) {
  return (
    <Image
      src={`/brand/characters/${pose}.svg`}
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
