"use client";

import { toast } from "sonner";
import { useAssistantModel } from "@/hooks/data";
import { cn } from "@/lib/utils";

/** Choose the model the assistant runs on. Saved with the account. */
export function ModelPicker({ compact = false, className }: { compact?: boolean; className?: string }) {
  const { models, defaultId, current, choose } = useAssistantModel();
  if (!current || models.length < 2) return null;
  return (
    <label className={cn("inline-flex items-center gap-2 text-[13px]", className)} title={current.note}>
      {!compact && <span className="text-muted-foreground">Model</span>}
      <select
        value={current.id}
        onChange={async (e) => {
          const m = models.find((x) => x.id === e.target.value);
          await choose(e.target.value);
          toast(`The assistant now uses ${m?.label ?? e.target.value}`, { description: "New conversations start with this model." });
        }}
        className={cn("border border-[var(--input)] bg-white px-2 font-medium", compact ? "h-10" : "h-9")}
        aria-label="Assistant model"
      >
        {models.map((m) => (
          <option key={m.id} value={m.id}>
            {m.label}
            {m.id === defaultId ? " (default)" : ""}
            {!compact && m.note && m.id !== defaultId ? ` · ${m.note}` : ""}
          </option>
        ))}
      </select>
    </label>
  );
}
