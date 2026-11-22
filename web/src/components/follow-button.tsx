"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Check, Plus } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useBoardActions, useSession } from "@/hooks/data";
import type { Venue } from "@/lib/types";
import { cn } from "@/lib/utils";

export function FollowButton({ venue, size = "sm", className }: { venue: Pick<Venue, "id" | "short" | "my">; size?: "sm" | "default"; className?: string }) {
  const { user } = useSession();
  const actions = useBoardActions();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const following = venue.my?.status === "following";

  async function toggle(e: React.MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (!user) {
      router.push("/login");
      return;
    }
    setBusy(true);
    try {
      if (following) {
        await actions.remove(venue.id);
        toast(`${venue.short} removed from your board`);
      } else {
        await actions.follow(venue.id);
        toast(`${venue.short} is on your board`, { description: "Its deadlines are now in your calendar feed." });
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Button
      size={size}
      variant={following ? "default" : "outline"}
      onClick={toggle}
      disabled={busy}
      className={cn("min-w-[104px]", className)}
      aria-pressed={following}
    >
      {following ? <Check /> : <Plus />}
      {following ? "Following" : "Follow"}
    </Button>
  );
}
