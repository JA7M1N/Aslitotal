import assert from "node:assert/strict";
import { test } from "node:test";

import {
  discountClaims,
  heatmap,
  latestCells,
  rampColor,
  stockTimeline,
  unitComparison,
  unitPrice,
  type Cell,
  type Product,
} from "./b2b.ts";

const base: Omit<Cell, "product_id" | "platform_id" | "cluster_id" | "day" | "median_price_paise"> = {
  suppressed: false,
  provider_data_only: false,
  observations: 6,
  min_price_paise: null,
  in_stock_rate: 1,
  low_30d_paise: null,
  median_mrp_paise: null,
  discount_vs_mrp_pct: null,
  fee_load_500_paise: null,
  fee_load_500_verified_paise: null,
};
const cell = (o: Partial<Cell> & Pick<Cell, "product_id" | "platform_id" | "day" | "median_price_paise">): Cell => ({
  ...base,
  cluster_id: "c1",
  ...o,
});
const milk: Product = {
  id: "m",
  brand: "Amul",
  name: "Milk",
  variant: null,
  net_qty: 500,
  unit: "ml",
  pack_count: 1,
  category: "dairy",
};
const eggs: Product = {
  id: "e",
  brand: "Farm",
  name: "Eggs",
  variant: null,
  net_qty: 6,
  unit: "pcs",
  pack_count: 2,
  category: "eggs",
};

test("latestCells keeps the newest unsuppressed cell", () => {
  const cells = [
    cell({ product_id: "m", platform_id: "zepto", day: "2026-12-01", median_price_paise: 3000 }),
    cell({ product_id: "m", platform_id: "zepto", day: "2026-12-02", median_price_paise: 3100 }),
    cell({ product_id: "m", platform_id: "zepto", day: "2026-12-03", median_price_paise: null, suppressed: true }),
  ];
  assert.deepEqual(
    latestCells(cells).map((c) => c.median_price_paise),
    [3100],
  );
});

test("heatmap and ramp", () => {
  const cells = [
    cell({ product_id: "m", platform_id: "zepto", day: "d", median_price_paise: 3000 }),
    cell({ product_id: "m", platform_id: "blinkit", day: "d", median_price_paise: 3600, cluster_id: "c2" }),
  ];
  const h = heatmap(cells, "m");
  assert.deepEqual([h.platforms, h.clusters, h.min, h.max], [["blinkit", "zepto"], ["c1", "c2"], 3000, 3600]);
  assert.equal(h.value("zepto", "c2"), null);
  assert.equal(rampColor(3000, 3000, 3600).bg, "#cce3fd");
  assert.equal(rampColor(3600, 3000, 3600).fg, "#ffffff");
});

test("unit prices and comparison", () => {
  assert.deepEqual(unitPrice(3000, milk), { paise: 600, per: "100 ml" });
  assert.deepEqual(unitPrice(1200, eggs), { paise: 100, per: "pc" });
  const rows = unitComparison(
    [
      cell({ product_id: "m", platform_id: "zepto", day: "d", median_price_paise: 3000 }),
      cell({ product_id: "m", platform_id: "blinkit", day: "d", median_price_paise: 2800 }),
      cell({ product_id: "e", platform_id: "zepto", day: "d", median_price_paise: 1200 }),
    ],
    { m: milk, e: eggs },
  );
  assert.deepEqual(
    rows.map((r) => [r.product.id, r.platform]),
    [
      ["m", "blinkit"],
      ["e", "zepto"],
    ],
  );
});

test("discount claim check", () => {
  const checks = discountClaims([
    cell({
      product_id: "m",
      platform_id: "zepto",
      day: "d",
      median_price_paise: 3300,
      low_30d_paise: 3000,
      discount_vs_mrp_pct: 10,
    }),
    cell({
      product_id: "m",
      platform_id: "blinkit",
      day: "d",
      median_price_paise: 3000,
      low_30d_paise: 3000,
      discount_vs_mrp_pct: 5,
    }),
    cell({
      product_id: "e",
      platform_id: "zepto",
      day: "d",
      median_price_paise: 1200,
      low_30d_paise: 1000,
      discount_vs_mrp_pct: 0,
    }),
  ]);
  assert.deepEqual(
    checks.map((c) => [c.cell.platform_id, c.verdict, c.aboveLowPct]),
    [
      ["zepto", "no_claim", 20],
      ["zepto", "inflated", 10],
      ["blinkit", "genuine", 0],
    ],
  );
});

test("stock timeline averages clusters", () => {
  const t = stockTimeline(
    [
      cell({ product_id: "m", platform_id: "zepto", day: "d1", median_price_paise: 1, in_stock_rate: 1 }),
      cell({
        product_id: "m",
        platform_id: "zepto",
        day: "d1",
        median_price_paise: 1,
        in_stock_rate: 0,
        cluster_id: "c2",
      }),
      cell({ product_id: "m", platform_id: "zepto", day: "d2", median_price_paise: 1, in_stock_rate: 0.25 }),
    ],
    "m",
  );
  assert.deepEqual(t, { days: ["d1", "d2"], rows: [{ platform: "zepto", rates: [0.5, 0.25] }] });
});

test("fee index month table", async () => {
  const { monthTable, monthLabel, citySlug } = await import("./feeIndex.ts");
  const row = (platform_id: string, avg: number, month = "2026-11") => ({
    platform_id,
    city: "Bengaluru",
    month,
    orders: 9,
    avg_fees_paise: avg,
    fee_type_share: { handling: 1 },
    avg_fee_by_type_paise: { handling: avg },
  });
  const t = monthTable(
    {
      city: "Bengaluru",
      latest_month: "2026-11",
      months: ["2026-11"],
      rows: [row("zepto", 2500), row("blinkit", 1900), row("x", 1, "2026-10")],
      methodology: "",
    },
    "2026-11",
  );
  assert.deepEqual(
    t.rows.map((r) => r.platform_id),
    ["blinkit", "zepto"],
  );
  assert.deepEqual(t.feeTypes, ["handling"]);
  assert.equal(monthLabel("2026-11"), "November 2026");
  assert.equal(citySlug(" New Delhi "), "new-delhi");
});
