"use client";

import { SWRConfig } from "swr";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { AssistantShell } from "@/components/assistant/assistant";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <SWRConfig value={{ revalidateOnFocus: false }}>
      <TooltipProvider>
        <AssistantShell>{children}</AssistantShell>
        <Toaster position="bottom-left" toastOptions={{ className: "rounded-none" }} />
      </TooltipProvider>
    </SWRConfig>
  );
}
