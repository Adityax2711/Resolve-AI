import { expect, test } from "@playwright/test";

const DEV_PASSWORD = process.env.E2E_DEV_PASSWORD || "ResolveAI-Dev-2026!";

test.describe("ResolveAI Enterprise E2E Suite", () => {
  test("unauthenticated visitor redirects to /login and reviewer session persists via HttpOnly cookies", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/login/);

    await page.getByLabel(/Work Email/i).fill("reviewer@resolveai.dev");
    await page.getByLabel(/Password/i).fill(DEV_PASSWORD);
    await page.getByRole("button", { name: /Sign In/i }).click();

    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("heading", { name: /Operations Overview/i })).toBeVisible();

    // Verify JWTs are never placed in browser web storage
    const storageCounts = await page.evaluate(() => ({
      local: window.localStorage.length,
      session: window.sessionStorage.length,
    }));
    expect(storageCounts.local).toBe(0);
    expect(storageCounts.session).toBe(0);

    // Reload and confirm HttpOnly cookie session persists
    await page.reload();
    await expect(page.getByRole("heading", { name: /Operations Overview/i })).toBeVisible();

    // Role-based navigation check for reviewer
    const nav = page.getByRole("navigation", { name: "Primary navigation" });
    await expect(nav.getByText("Human Review Center")).toBeVisible();
    await expect(nav.getByText("Audit Trail")).toHaveCount(0);
    await expect(nav.getByText("User Administration")).toHaveCount(0);

    // Direct navigation to admin route shows RBAC restriction banner
    await page.goto("/admin/users");
    await expect(page.getByText("Access Restricted")).toBeVisible();
  });

  test("operator submits new investigation, views SSE/workspace, searches policies, and reviews case", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByLabel(/Work Email/i).fill("reviewer@resolveai.dev");
    await page.getByLabel(/Password/i).fill(DEV_PASSWORD);
    await page.getByRole("button", { name: /Sign In/i }).click();
    await expect(page).toHaveURL(/\/$/);

    // 1. Submit new investigation (flagged customer -> safe PENDING_HUMAN escalation)
    await page.goto("/investigations/new");
    await page.getByLabel(/Customer Email/i).fill("diana.frost@example.com");
    await page.getByLabel(/Order Reference/i).fill("ORD-E2E-CHECK");
    await page
      .getByLabel(/Customer Complaint/i)
      .fill("Playwright E2E investigation verification for damaged item delivery.");
    await page.getByLabel(/Requested Amount/i).fill("45.00");
    await page.getByRole("button", { name: /Run Investigation Workflow/i }).click();

    await expect(page).toHaveURL(/\/investigations\/[0-9a-f-]+$/);
    await expect(page.getByRole("heading", { name: "AI Advisory Recommendation" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Deterministic Decision Gate" })).toBeVisible();

    // 2. Verify Case Directory renders and searches
    await page.goto("/cases");
    await expect(page.getByRole("heading", { name: /Case Directory/i })).toBeVisible();
    await expect(page.locator("table")).toBeVisible();

    // 3. Verify Policy Library FTS search
    await page.goto("/policies");
    await expect(page.getByRole("heading", { name: /Refund Policy Library/i })).toBeVisible();
    await page.getByLabel(/Search policies/i).fill("damaged");
    await page.getByRole("button", { name: /Search/i }).click();
    await expect(page.getByText(/Damaged or Defective Item Refund Policy/i).first()).toBeVisible();

    // 4. Verify Human Review Center loads and opens detail
    await page.goto("/reviews");
    await expect(page.getByRole("heading", { name: /Human Review Center/i })).toBeVisible();
    const firstRow = page.locator("tbody tr").first();
    await expect(firstRow).toBeVisible();
    await firstRow.click();
    await expect(page).toHaveURL(/\/reviews\/[0-9a-f-]+$/);
    await expect(
      page.getByRole("heading", { name: /Human Review Inspection|Review —/i })
    ).toBeVisible();

    // 5. Sign out clears session cleanly
    await page.getByRole("button", { name: /Sign out/i }).click();
    await expect(page).toHaveURL(/\/login/);
  });

  test("admin accesses Audit Trail and User Administration", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel(/Work Email/i).fill("admin@resolveai.dev");
    await page.getByLabel(/Password/i).fill(DEV_PASSWORD);
    await page.getByRole("button", { name: /Sign In/i }).click();
    await expect(page).toHaveURL(/\/$/);

    const nav = page.getByRole("navigation", { name: "Primary navigation" });
    await expect(nav.getByText("Audit Trail")).toBeVisible();
    await expect(nav.getByText("User Administration")).toBeVisible();

    await page.goto("/audit-logs");
    await expect(page.getByRole("heading", { name: /Audit Trail/i })).toBeVisible();
    await expect(page.locator("tbody tr").first()).toBeVisible();

    await page.goto("/admin/users");
    await expect(page.getByRole("heading", { name: /User & Role Administration/i })).toBeVisible();
    await expect(page.getByText("analyst@resolveai.dev")).toBeVisible();
    await expect(page.getByText("reviewer@resolveai.dev")).toBeVisible();
  });
});
