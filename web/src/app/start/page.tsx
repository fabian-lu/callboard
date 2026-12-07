"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Loader2, Sparkles, UserRound } from "lucide-react";
import { AuthFrame } from "@/components/auth-forms";
import { Character } from "@/components/character";
import { useMeta, useSession } from "@/hooks/data";
import { api } from "@/lib/api";
import { toast } from "sonner";

/** Showcase mode: continue as the owner, or start a demo with a temporary account. */
export default function StartPage() {
  const { user, mutate } = useSession();
  const { demo, owner, isLoading } = useMeta();
  const router = useRouter();
  const [busy, setBusy] = useState<"owner" | "demo" | null>(null);

  useEffect(() => {
    if (!isLoading && !demo) router.replace(user ? "/board" : "/login");
  }, [user, demo, isLoading, router]);

  async function go(kind: "owner" | "demo") {
    setBusy(kind);
    try {
      if (user) {
        await api(user.demo ? "/api/demo/end" : "/api/auth/logout", { method: "POST" }).catch(() => {});
      }
      await api(kind === "owner" ? "/api/demo/owner" : "/api/demo/start", { method: "POST" });
      await mutate();
      router.push(kind === "owner" ? "/board" : "/welcome?demo=1");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "That did not work");
      setBusy(null);
    }
  }

  return (
    <AuthFrame
      title="See Callboard in action."
      intro="Start a demo: you get a fresh account, the assistant interviews you like a new researcher and builds your board, and then a short tour shows you around. The demo account is deleted after 24 hours."
    >
      <div className="space-y-4">
        <div className="flex justify-center pb-2">
          <Character pose="presenting" size={120} />
        </div>
        <button
          type="button"
          disabled={!!busy}
          onClick={() => go("demo")}
          className="flex w-full items-center gap-4 border-2 border-black bg-black p-5 text-left text-white transition-opacity hover:opacity-90 disabled:opacity-60"
        >
          {busy === "demo" ? <Loader2 className="size-6 shrink-0 animate-spin" /> : <Sparkles className="size-6 shrink-0" />}
          <span className="min-w-0 flex-1">
            <span className="block text-[18px] font-bold">Start a demo</span>
            <span className="block text-[13.5px] text-white/75">A new researcher, from the first question to a full board</span>
          </span>
          <ArrowRight className="size-5 shrink-0" />
        </button>
        {owner && (
          <button
            type="button"
            disabled={!!busy}
            onClick={() => go("owner")}
            className="flex w-full items-center gap-4 border border-black p-5 text-left transition-colors hover:bg-[var(--sand-light)] disabled:opacity-60"
          >
            {busy === "owner" ? <Loader2 className="size-6 shrink-0 animate-spin" /> : <UserRound className="size-6 shrink-0" />}
            <span className="min-w-0 flex-1">
              <span className="block text-[18px] font-bold">Continue as {owner}</span>
              <span className="block text-[13.5px] text-black/60">The real account, with its board and profile</span>
            </span>
            <ArrowRight className="size-5 shrink-0" />
          </button>
        )}
      </div>
    </AuthFrame>
  );
}
