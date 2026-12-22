/** B2B dashboard: API client (X-API-Key in sessionStorage) and pure view-model helpers. */

export const B2B_KEY = "asli.b2b.key";

export type Limits = {
  watchlists: number;
  products_per_watchlist: number;
  pincodes_per_watchlist: number;
  history_days: number;
  exports_per_day: number;
  requests_per_day: number;
};
export type Me = { org_id: string; org_name: string; plan: string; limits: Limits; requests_today: number };
export type Product = {
  id: string;
  brand: string;
  name: string;
  variant: string | null;
  net_qty: number;
  unit: "g" | "ml" | "pcs";
  pack_count: number;
  category: string | null;
};
export type Watchlist = { id: string; name: string; product_ids: string[]; pincodes: string[] };
export type Cell = {
  product_id: string;
  platform_id: string;
  cluster_id: string;
  day: string;
  suppressed: boolean;
  provider_data_only: boolean;
  observations: number;
  median_price_paise: number | null;
  min_price_paise: number | null;
  in_stock_rate: number | null;
  low_30d_paise: number | null;
  median_mrp_paise: number | null;
  discount_vs_mrp_pct: number | null;
  fee_load_500_paise: number | null;
  fee_load_500_verified_paise: number | null;
};
export type PricesResponse = {
  from: string;
  to: string;
  pincode_clusters: Record<string, string>;
  products: Record<string, Product>;
  cells: Cell[];
  suppressed_cells: number;
};

export class B2BError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function apiBase(): string {
  return process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
}

export async function b2b<T>(key: string, path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", "X-API-Key": key };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`${apiBase()}/b2b/v1${path}`, {
    method: init.method ?? (init.body !== undefined ? "POST" : "GET"),
    headers,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
  });
  const text = await res.text();
  const data: unknown = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const err = (data as { error?: { code?: string; message?: string } } | null)?.error;
    throw new B2BError(res.status, err?.code ?? "error", err?.message ?? `HTTP ${res.status}`);
  }
  return data as T;
}

export function rupees(paise: number | null | undefined): string {
  if (paise === null || paise === undefined) return "–";
  const r = paise / 100;
  return `₹${Number.isInteger(r) ? r.toFixed(0) : r.toFixed(2)}`;
}

export function productLabel(p: Product | undefined): string {
  if (!p) return "Unknown product";
  const pack = p.pack_count > 1 ? `${p.pack_count} × ` : "";
  return `${p.brand} ${p.name}${p.variant ? ` ${p.variant}` : ""} (${pack}${p.net_qty} ${p.unit})`;
}

/** Latest non-suppressed cell per (product, platform, cluster). */
export function latestCells(cells: Cell[]): Cell[] {
  const best = new Map<string, Cell>();
  for (const c of cells) {
    if (c.suppressed || c.median_price_paise === null) continue;
    const k = `${c.product_id}|${c.platform_id}|${c.cluster_id}`;
    const prev = best.get(k);
    if (!prev || c.day > prev.day) best.set(k, c);
  }
  return [...best.values()];
}

export type Heatmap = {
  platforms: string[];
  clusters: string[];
  value: (platform: string, cluster: string) => number | null;
  min: number;
  max: number;
};

/** Platform × cluster grid of the latest median price for one product. */
export function heatmap(cells: Cell[], productId: string): Heatmap {
  const latest = latestCells(cells).filter((c) => c.product_id === productId);
  const grid = new Map(latest.map((c) => [`${c.platform_id}|${c.cluster_id}`, c.median_price_paise as number]));
  const vals = [...grid.values()];
  return {
    platforms: [...new Set(latest.map((c) => c.platform_id))].sort(),
    clusters: [...new Set(latest.map((c) => c.cluster_id))].sort(),
    value: (p, cl) => grid.get(`${p}|${cl}`) ?? null,
    min: vals.length ? Math.min(...vals) : 0,
    max: vals.length ? Math.max(...vals) : 0,
  };
}

/** Sequential blue ramp (light = cheapest, dark = dearest). */
const RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];
export function rampColor(v: number, min: number, max: number): { bg: string; fg: string } {
  const t = max > min ? (v - min) / (max - min) : 0;
  const i = Math.min(RAMP.length - 1, Math.round(t * (RAMP.length - 1)));
  return { bg: RAMP[i], fg: i >= 3 ? "#ffffff" : "#0b0b0b" };
}

/** Days × platform in-stock rates for one product (averaged across clusters). */
export function stockTimeline(
  cells: Cell[],
  productId: string,
): { days: string[]; rows: { platform: string; rates: (number | null)[] }[] } {
  const mine = cells.filter((c) => c.product_id === productId && !c.suppressed && c.in_stock_rate !== null);
  const days = [...new Set(mine.map((c) => c.day))].sort();
  const platforms = [...new Set(mine.map((c) => c.platform_id))].sort();
  const rows = platforms.map((platform) => ({
    platform,
    rates: days.map((d) => {
      const xs = mine.filter((c) => c.platform_id === platform && c.day === d).map((c) => c.in_stock_rate as number);
      return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null;
    }),
  }));
  return { days, rows };
}

/** Price per 100 g / 100 ml / 1 piece. */
export function unitPrice(pricePaise: number, p: Product): { paise: number; per: string } {
  const qty = p.net_qty * Math.max(1, p.pack_count);
  if (p.unit === "pcs") return { paise: Math.round(pricePaise / qty), per: "pc" };
  return { paise: Math.round((pricePaise * 100) / qty), per: `100 ${p.unit}` };
}

export type UnitRow = { product: Product; platform: string; price: number; unit: { paise: number; per: string } };

/** Cheapest latest offer per product, ranked by unit price within each unit. */
export function unitComparison(cells: Cell[], products: Record<string, Product>): UnitRow[] {
  const best = new Map<string, Cell>();
  for (const c of latestCells(cells)) {
    const prev = best.get(c.product_id);
    if (!prev || (c.median_price_paise as number) < (prev.median_price_paise as number)) best.set(c.product_id, c);
  }
  const rows: UnitRow[] = [];
  for (const [pid, c] of best) {
    const product = products[pid];
    if (!product) continue;
    const price = c.median_price_paise as number;
    rows.push({ product, platform: c.platform_id, price, unit: unitPrice(price, product) });
  }
  return rows.sort((a, b) => a.unit.per.localeCompare(b.unit.per) || a.unit.paise - b.unit.paise);
}

export type ClaimCheck = {
  cell: Cell;
  verdict: "genuine" | "inflated" | "no_claim";
  aboveLowPct: number;
};

/** A discount vs MRP is "inflated" when today's price is above the product's own 30-day low. */
export function discountClaims(cells: Cell[]): ClaimCheck[] {
  return latestCells(cells)
    .filter((c) => c.low_30d_paise !== null)
    .map((c) => {
      const price = c.median_price_paise as number;
      const low = c.low_30d_paise as number;
      const aboveLowPct = low > 0 ? Math.round(((price - low) * 1000) / low) / 10 : 0;
      const claims = (c.discount_vs_mrp_pct ?? 0) > 0;
      const verdict: ClaimCheck["verdict"] = !claims ? "no_claim" : aboveLowPct > 0 ? "inflated" : "genuine";
      return { cell: c, verdict, aboveLowPct };
    })
    .sort((a, b) => b.aboveLowPct - a.aboveLowPct);
}

export const PLATFORM_NAMES: Record<string, string> = {
  blinkit: "Blinkit",
  zepto: "Zepto",
  instamart: "Instamart",
  flipkart_minutes: "Flipkart Minutes",
  bb_now: "BB Now",
  amazon_now: "Amazon Now",
  jiomart: "JioMart",
  dmart_ready: "DMart Ready",
};
export const platformName = (id: string) => PLATFORM_NAMES[id] ?? id;
