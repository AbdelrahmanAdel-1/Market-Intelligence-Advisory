import { expect, test } from "@playwright/test";

test.describe("sign-up, sign-in and sign-out", () => {
  test("a new account can sign up, sign out and sign in again", async ({ page }) => {
    const email = `e2e-${Date.now()}@local.test`;
    const password = `e2e-${crypto.randomUUID()}`;

    await page.goto("/sign-up");
    await page.fill("#name", "E2E Tester");
    await page.fill("#email", email);
    await page.fill("#password", password);
    await page.fill("#confirm", `${password}x`);
    await page.click("button[type=submit]");
    await expect(page.locator("form")).toContainText(/match/i);
    await expect(page).toHaveURL(/sign-up/);

    await page.fill("#confirm", password);
    await page.click("button[type=submit]");
    await page.waitForURL((u) => !u.pathname.startsWith("/sign-up"));

    await page.getByRole("button", { name: /Account menu/ }).click();
    await page.getByRole("menuitem", { name: /Sign out/ }).click();
    await page.waitForURL(/sign-in/);

    await page.goto("/watchlists");
    await page.waitForURL(/sign-in/);

    await page.fill("#email", email);
    await page.fill("#password", "wrong-password-1");
    await page.click("button[type=submit]");
    await expect(page.locator("#signin-alert")).toContainText(/Wrong email or password/);

    await page.fill("#password", password);
    await page.click("button[type=submit]");
    await page.waitForURL((u) => !u.pathname.startsWith("/sign-in"));
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();

    // Signed in, the auth pages send you to Overview.
    await page.goto("/sign-in");
    await page.waitForURL((u) => u.pathname === "/");

    // Sign out from Settings, then sign in with an outside callback: it must stay on this site.
    await page.goto("/settings");
    await page.getByRole("button", { name: /Sign out/ }).click();
    await page.waitForURL(/sign-in/);
    const site = new URL(page.url()).origin;
    await page.goto("/sign-in?callbackUrl=https%3A%2F%2Fexample.org%2F");
    await page.fill("#email", email);
    await page.fill("#password", password);
    await page.click("button[type=submit]");
    await page.waitForURL((u) => !u.pathname.startsWith("/sign-in"));
    expect(new URL(page.url()).origin).toBe(site);
  });
});
