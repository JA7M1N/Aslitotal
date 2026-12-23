import { expect, test } from "@playwright/test";

test("legal pages are reachable from the footer and marked as drafts", async ({ page }) => {
  for (const [link, heading] of [
    ["Privacy", "Privacy policy"],
    ["Terms", "Terms of use"],
    ["Disclosures", "Disclosures"],
  ]) {
    await page.goto("/");
    await page.getByRole("navigation", { name: "Legal" }).getByRole("link", { name: link }).click();
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await expect(page.getByText("DRAFT – requires review by Indian counsel before publication.")).toBeVisible();
    await expect(page.getByText("Not affiliated with any platform.").first()).toBeVisible();
  }
  await page.goto("/privacy");
  await expect(page.locator("#retention-periods")).toContainText("Uploaded screenshots");
  await expect(page.getByText(/Grievance officer:/).last()).toBeVisible();
});
