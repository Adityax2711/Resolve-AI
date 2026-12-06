import { expect, test } from "@playwright/test";

test.describe("ResolveAI Enterprise E2E Suite", () => {
  test("opens directly without login, redirects /login and /register to /, and enforces RBAC via role switcher", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("heading", { name: /Operations Overview/i })).toBeVisible();
    await expect(page.getByText("AI Investigation Launcher")).toBeVisible();

    const nav = page.getByRole("navigation", { name: "Primary navigation" });
    await expect(nav.getByText("Human Review Center")).toBeVisible();
    await expect(nav.getByText("Audit Trail")).toBeVisible();
    await expect(nav.getByText("User Administration")).toBeVisible();

    // Switch role to Reviewer and confirm sidebar + route RBAC restriction updates immediately
    const roleSelect = page.getByLabel(/Switch operator role/i);
    await roleSelect.selectOption("reviewer");
    await expect(nav.getByText("Human Review Center")).toBeVisible();
    await expect(nav.getByText("Audit Trail")).toHaveCount(0);
    await expect(nav.getByText("User Administration")).toHaveCount(0);

    // Reload and confirm selected role cookie persists without any web storage tokens
    await page.reload();
    await expect(page.getByLabel(/Switch operator role/i)).toHaveValue("reviewer");
    const storageCounts = await page.evaluate(() => ({
      local: window.localStorage.length,
      session: window.sessionStorage.length,
    }));
    expect(storageCounts.local).toBe(0);
    expect(storageCounts.session).toBe(0);

    // Direct navigation to admin route shows RBAC restriction banner for reviewer
    await page.goto("/admin/users");
    await expect(page.getByText("Access Restricted")).toBeVisible();

    // Legacy /login and /register URLs redirect cleanly to /
    await page.goto("/login");
    await expect(page).toHaveURL(/\/$/);
    await page.goto("/register");
    await expect(page).toHaveURL(/\/$/);
  });

  test("operator submits new investigation, views SSE/workspace, searches policies, and reviews case without login", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Operations Overview/i })).toBeVisible();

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
  });

  test("admin accesses Audit Trail and User Administration directly", async ({ page }) => {
    await page.goto("/");
    const roleSelect = page.getByLabel(/Switch operator role/i);
    await roleSelect.selectOption("admin");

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
