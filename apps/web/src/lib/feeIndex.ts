/** Public QC Fee Index: types and formatting (server-rendered page, no client state). */

export type FeeIndexRow = {
  platform_id: string;
  city: string;
  month: string;
  orders: number;
  avg_fees_paise: number;
  fee_type_share: Record<string, number>;
  avg_fee_by_type_paise: Record<string, number>;
};
export type FeeIndex = {
  city: string;
  latest_month: string | null;
  months: string[];
  rows: FeeIndexRow[];
  methodology: string;
};

export const FEE_TYPE_LABELS: Record<string, string> = {
  delivery: "Delivery",
  handling: "Handling",
  small_cart: "Small cart",
  surge: "Surge / rain",
  late_night: "Late night",
  platform: "Platform",
  packaging: "Packaging",
};

export function monthLabel(month: string): string {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString("en-IN", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function pct(share: number): string {
  return `${Math.round(share * 100)}%`;
}

/** Rows for one month, cheapest average first, plus the fee types seen that month. */
export function monthTable(index: FeeIndex, month: string): { rows: FeeIndexRow[]; feeTypes: string[] } {
  const rows = index.rows.filter((r) => r.month === month).sort((a, b) => a.avg_fees_paise - b.avg_fees_paise);
  const feeTypes = [...new Set(rows.flatMap((r) => Object.keys(r.fee_type_share)))].sort();
  return { rows, feeTypes };
}

export function citySlug(city: string): string {
  return city.trim().toLowerCase().replace(/\s+/g, "-");
}
