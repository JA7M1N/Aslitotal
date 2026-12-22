import { expect, test, type Page, type Route } from "@playwright/test";

const P1 = "01aaaaaa-0000-7000-8000-0000000000a1";
const P2 = "01aaaaaa-0000-7000-8000-0000000000a2";
const ME = {
  org_id: "org",
  org_name: "Demo Brand Pvt Ltd",
  plan: "pilot",
  limits: {
    watchlists: 2,
    products_per_watchlist: 25,
    pincodes_per_watchlist: 10,
    history_days: 30,
    exports_per_day: 2,
    requests_per_day: 2000,
  },
  requests_today: 3,
};
const PRODUCTS = {
  [P1]: {
    id: P1,
    brand: "Amul",
    name: "Butter",
    variant: null,
    net_qty: 100,
    unit: "g",
    pack_count: 1,
    category: "dairy",
  },
  [P2]: {
    id: P2,
    brand: "Britannia",
    name: "Butter",
    variant: null,
    net_qty: 100,
    unit: "g",
    pack_count: 1,
    category: "dairy",
  },
};
const cell = (
  product_id: string,
  platform_id: string,
  day: string,
  price: number,
  extra: Record<string, unknown> = {},
) => ({
  product_id,
  platform_id,
  cluster_id: "tdr1w",
  day,
  suppressed: false,
  provider_data_only: false,
  observations: 6,
  median_price_paise: price,
  min_price_paise: price,
  in_stock_rate: 1,
  low_30d_paise: price,
  median_mrp_paise: 6200,
  discount_vs_mrp_pct: 5,
  fee_load_500_paise: 900,
  fee_load_500_verified_paise: null,
  ...extra,
});

async function mockB2B(page: Page, calls: { created: unknown[] }) {
  const watchlists: unknown[] = [];
  await page.route("http://api.test/b2b/v1/**", async (route: Route) => {
    const req = route.request();
    const url = new URL(req.url());
    const cors = {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Headers": "x-api-key, content-type",
      "Access-Control-Allow-Methods": "GET, POST, DELETE",
    };
    if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, headers: cors, contentType: "application/json", body: JSON.stringify(body) });
    if (req.headers()["x-api-key"] !== "asli_b2b_good")
      return json({ error: { code: "invalid_api_key", message: "unknown or revoked API key" } }, 401);
    if (url.pathname === "/b2b/v1/me") return json(ME);
    if (url.pathname === "/b2b/v1/products") return json({ products: Object.values(PRODUCTS) });
    if (url.pathname === "/b2b/v1/watchlists" && req.method() === "GET") return json({ watchlists });
    if (url.pathname === "/b2b/v1/watchlists") {
      const body = req.postDataJSON() as { name: string; product_ids: string[]; pincodes: string[] };
      calls.created.push(body);
      const w = { id: "wl1", ...body };
      watchlists.push(w);
      return json(w, 201);
    }
    if (url.pathname === "/b2b/v1/prices")
      return json({
        from: "2026-11-24",
        to: "2026-12-23",
        pincode_clusters: { "560034": "tdr1w" },
        products: PRODUCTS,
        suppressed_cells: 1,
        cells: [
          cell(P1, "blinkit", "2026-12-22", 5600),
          cell(P1, "blinkit", "2026-12-23", 5800, { low_30d_paise: 5400, in_stock_rate: 0.2 }),
          cell(P1, "zepto", "2026-12-23", 5500),
          cell(P2, "zepto", "2026-12-23", 5200),
        ],
      });
    return json({ error: { code: "not_found", message: "no mock" } }, 404);
  });
}

test("brand signs in, builds a watchlist and sees aggregated views", async ({ page }) => {
  const calls = { created: [] as unknown[] };
  await mockB2B(page, calls);
  await page.goto("/b2b");

  await page.getByLabel("API key").fill("asli_b2b_bad");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator("p.error")).toContainText("unknown or revoked");

  await page.getByLabel("API key").fill("asli_b2b_good");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Demo Brand Pvt Ltd" })).toBeVisible();
  await expect(page.getByText("0/2 watchlists")).toBeVisible();

  await page.getByText("New watchlist").click();
  await page.getByLabel("Name").fill("Butter");
  await page.getByLabel("Search SKUs").fill("butter");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByLabel(/Amul Butter/).check();
  await page.getByLabel(/Britannia Butter/).check();
  await page.getByLabel(/Pincodes/).fill("560034");
  await page.getByRole("button", { name: "Create watchlist" }).click();

  expect(calls.created).toEqual([{ name: "Butter", product_ids: [P1, P2], pincodes: ["560034"] }]);
  await expect(page.getByRole("heading", { name: "Price heatmap" })).toBeVisible();
  await expect(page.getByText("1 hidden (fewer than 5 contributors)")).toBeVisible();
  const heat = page.locator("table.heatmap");
  await expect(heat.getByRole("row", { name: /Blinkit/ })).toContainText("₹58");
  await expect(heat.getByRole("row", { name: /Zepto/ })).toContainText("₹55");
  await expect(page.locator("table.timeline td.stockout")).toHaveCount(1);
  await expect(page.getByText("7.4% above 30-day low")).toBeVisible();
  await expect(page.getByRole("row", { name: /Britannia Butter/ }).first()).toContainText("₹52 / 100 g");
});
