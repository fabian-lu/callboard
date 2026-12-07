"use client";

import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { useAssistantModel } from "@/hooks/data";
import { cn } from "@/lib/utils";

/** Choose the model the assistant runs on (deployment models or user's custom API). */
export function ModelPicker({ compact = false, className }: { compact?: boolean; className?: string }) {
  const { models, defaultId, current, llm, choose } = useAssistantModel();
  const router = useRouter();
  if (!current && !models.length) return null;
  const activeValue = current?.agent_id === "custom" ? "__custom_active__" : (current?.id ?? "");
  return (
    <label className={cn("inline-flex items-center gap-2 text-[13px]", className)} title={current?.note}>
      {!compact && <span className="text-muted-foreground">Model</span>}
      <select
        value={activeValue}
        onChange={async (e) => {
          const val = e.target.value;
          if (val === "__configure_custom__") {
            router.push("/profile#llm");
            return;
          }
          if (val === "__custom_active__") return;
          const m = models.find((x) => x.id === val);
          await choose(val);
          toast(`The assistant now uses ${m?.label ?? val}`, { description: "Switched to deployment model." });
        }}
        className={cn("max-w-[230px] truncate border border-[var(--input)] bg-white px-2 font-medium", compact ? "h-10" : "h-9")}
        aria-label="Assistant model"
      >
        {llm?.mode === "custom" && llm.model && (
          <option value="__custom_active__">
            Custom: {llm.model} ({llm.provider_label || "API"})
          </option>
        )}
        {models.map((m) => (
          <option key={m.id} value={m.id}>
            {m.label}
            {m.id === defaultId ? " (default)" : ""}
            {!compact && m.note && m.id !== defaultId ? ` · ${m.note}` : ""}
          </option>
        ))}
        <option value="__configure_custom__">
          {llm?.has_key ? "Custom API settings…" : "+ Bring your own API / model…"}
        </option>
      </select>
    </label>
  );
}
