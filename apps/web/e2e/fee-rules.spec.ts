import { expect, test, type Page, type Route } from "@playwright/test";

const ACTIVE = {
  id: "01aaaaaa-0000-7000-8000-000000000001",
  platform_id: "blinkit",
  version: "2026-11-15.1",
  scope_city: "*",
  scope_pincodes: [],
  status: "active",
  effective_from: "2026-11-14T18:30:00Z",
  effective_to: null,
  author: "seed",
  source_note: null,
};
const CONFIG: Record<string, unknown> & { fees: Record<string, unknown>[] } = {
  platform: "blinkit",
  version: "2026-11-15.1",
  effective_from: "2026-11-15T00:00:00+05:30",
  source: "public help page",
  scope: { city: "*", pincodes: [] },
  min_order_paise: 0,
  fees: [
    {
      id: "small_cart",
      label: "Small cart fee",
      category: "small_cart",
      type: "threshold",
      amount_paise: 2000,
      applies_below_paise: 9900,
    },
  ],
};

async function mockApi(page: Page, drafts: unknown[]) {
  await page.route("http://api.test/v1/**", async (route: Route) => {
    const url = new URL(route.request().url());
    const cors = {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Headers": "authorization, content-type",
      "Access-Control-Allow-Methods": "GET, POST, PATCH",
    };
    if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, headers: cors, contentType: "application/json", body: JSON.stringify(body) });
    if (url.pathname === "/v1/admin/fee-rules") return json([ACTIVE]);
    if (url.pathname === `/v1/admin/fee-rules/${ACTIVE.id}`) return json({ ...ACTIVE, config: CONFIG });
    if (url.pathname === "/v1/admin/fee-rules/drafts") {
      drafts.push(route.request().postDataJSON());
      return json({ error: { code: "unexpected", message: "should not be called" } }, 500);
    }
    return json({});
  });
  await page.addInitScript(() => {
    window.sessionStorage.setItem(
      "asli.admin.session",
      JSON.stringify({ token: "test", email: "editor@test.local", role: "editor" }),
    );
  });
}

async function replaceEditorText(page: Page, text: string) {
  const editor = page.getByTestId("fee-editor").locator(".monaco-editor").first();
  await editor.click();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.press("Delete");
  await page.keyboard.insertText(text);
}

test("schema validation errors are shown and block saving a draft", async ({ page }) => {
  const drafts: unknown[] = [];
  await mockApi(page, drafts);
  await page.goto("/admin/fee-rules");
  await page.getByRole("button", { name: "Open" }).click();
  await page.getByRole("button", { name: /New draft from v2026-11-15.1/ }).click();

  const status = page.getByTestId("schema-status");
  await expect(status).toContainText("Valid against fee_rules.schema.json");
  await expect(page.getByRole("button", { name: "Save as draft" })).toBeEnabled();

  // An unknown fee type and a negative amount: both must be reported.
  const bad = {
    ...CONFIG,
    version: "2026-12-23.1",
    fees: [{ ...CONFIG.fees[0], type: "mystery", amount_paise: -5 }],
  };
  await replaceEditorText(page, JSON.stringify(bad));
  const errors = page.getByRole("list", { name: "Schema errors" });
  await expect(errors).toBeVisible();
  await expect(errors).toContainText("/fees/0/type");
  await expect(errors).toContainText("must be one of flat, threshold");
  await expect(errors).toContainText("/fees/0/amount_paise");
  await expect(page.getByRole("button", { name: "Save as draft" })).toBeDisabled();

  await replaceEditorText(page, "{ not json");
  await expect(errors).toContainText("Invalid JSON");

  await replaceEditorText(page, JSON.stringify({ ...CONFIG, version: "2026-12-23.1" }));
  await expect(status).toContainText("Valid against fee_rules.schema.json");
  expect(drafts).toHaveLength(0);
});

test("signed-out visitors are sent to the login page", async ({ page }) => {
  await page.goto("/admin/fee-rules");
  await expect(page).toHaveURL(/\/admin\/login$/);
  await expect(page.getByRole("heading", { name: "Admin sign-in" })).toBeVisible();
  await expect(page.getByText("Not affiliated with any platform.")).toBeVisible();
  await expect(
    page.getByText("We may earn a commission if you order via our links. This never changes the ranking."),
  ).toBeVisible();
});
