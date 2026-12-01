"use client";

import { usePathname, useRouter } from "next/navigation";
import { useSession } from "@/hooks/data";
import { api } from "@/lib/api";

/** A slim bar while a temporary demo account is signed in. */
export function DemoBanner() {
  const { user, mutate } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  if (!user?.demo) return null;

  async function end() {
    await api("/api/demo/end", { method: "POST" }).catch(() => {});
    await mutate(null, { revalidate: true });
    router.push("/start");
  }

  return (
    <div className="bg-[var(--sand)] text-[13.5px]">
      <div className="mx-auto flex max-w-[1320px] flex-wrap items-center gap-x-5 gap-y-1 px-5 py-2 sm:px-8">
        <span className="font-semibold">Demo account</span>
        <span className="text-black/70">Everything you do here is deleted after 24 hours.</span>
        <span className="ml-auto flex gap-4">
          {pathname !== "/welcome" && (
            <button type="button" className="link-u font-semibold" onClick={() => router.push("/board?tour=board")}>
              Show the tour
            </button>
          )}
          <button type="button" className="link-u font-semibold" onClick={end}>
            End demo
          </button>
        </span>
      </div>
    </div>
  );
}
