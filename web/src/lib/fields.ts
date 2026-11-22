import type { Field, Tier } from "./types";

export const FIELDS: Record<Field, { label: string; short: string; color: string }> = {
  nlp: { label: "Natural Language Processing", short: "NLP", color: "var(--f-nlp)" },
  ml: { label: "Machine Learning & AI", short: "ML & AI", color: "var(--f-ml)" },
  dm: { label: "Data Mining & Information Retrieval", short: "Data Mining & IR", color: "var(--f-dm)" },
  stats: { label: "Statistics", short: "Statistics", color: "var(--f-stats)" },
  bench: { label: "Benchmarks, Datasets & Demos", short: "Benchmarks & Demos", color: "var(--f-bench)" },
};
export const FIELD_ORDER: Field[] = ["nlp", "ml", "dm", "stats", "bench"];
export const TIER_RANK: Record<Tier, number> = { "A*": 0, A: 1, B: 2, C: 3, unranked: 4 };
