"use client";

import { useApi } from "@/components/useApi";
import { rupees, type Kpi, type Kpis } from "@/lib/api";

const CARDS: { key: string; label: string; format: "pct" | "ratio" | "paise"; help: string }[] = [
  { key: "activation", label: "Activation", format: "pct", help: "New users who ran a compare within 7 days" },
  { key: "weekly_comparisons_per_wau", label: "Compares per WAU", format: "ratio", help: "Last 7 days" },
  {
    key: "verification_rate",
    label: "Verification rate",
    format: "pct",
    help: "Quotes followed by a checkout screenshot",
  },
  {
    key: "quote_accuracy",
    label: "Quote accuracy",
    format: "pct",
    help: "Verified totals within ₹10 of the quote (30 days)",
  },
  {
    key: "median_verified_saving_paise",
    label: "Median verified saving",
    format: "paise",
    help: "Per verified order vs usual app",
  },
  { key: "d30_retention", label: "D30 retention", format: "pct", help: "Users active again 30 days after signup" },
  { key: "affiliate_ctr", label: "Deep-link CTR", format: "pct", help: "Quote options clicked through" },
];

function fmt(v: number | null, f: "pct" | "ratio" | "paise"): string {
  if (v === null || v === undefined) return "–";
  if (f === "pct") return `${(v * 100).toFixed(1)}%`;
  if (f === "paise") return rupees(v);
  return v.toFixed(2);
}

export default function Dashboard() {
  const { data, error } = useApi<Kpis>("/admin/kpis");
  return (
    <main className="wide">
      <h1>Dashboard</h1>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <div className="cards">
        {CARDS.map((c) => {
          const raw = data?.[c.key];
          const k: Kpi | null =
            raw && typeof raw === "object" ? (raw as Kpi) : typeof raw === "number" ? { value: raw, n: 0 } : null;
          return (
            <section key={c.key} className="card" aria-label={c.label}>
              <h2>{c.label}</h2>
              <p className="big">{fmt(k?.value ?? null, c.format)}</p>
              <p className="muted">
                {c.help}
                {k && k.n > 0 ? ` · n=${k.n}` : ""}
                {k?.target != null ? ` · target ${fmt(k.target, c.format)}` : ""}
              </p>
            </section>
          );
        })}
      </div>
      {typeof data?.computed_at === "string" && (
        <p className="muted">Computed {new Date(data.computed_at).toLocaleString("en-IN")}</p>
      )}
    </main>
  );
}
