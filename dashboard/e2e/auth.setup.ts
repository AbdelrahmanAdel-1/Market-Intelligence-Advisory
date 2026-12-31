import { expect, test as setup } from "@playwright/test";

const STATE = "e2e/.auth/user.json";

setup("sign in once for the signed-in tests", async ({ page }) => {
  const email = process.env.E2E_EMAIL;
  const password = process.env.E2E_PASSWORD;
  if (email && password) {
    await page.goto("/sign-in");
    await page.fill("#email", email);
    await page.fill("#password", password);
    await page.click("button[type=submit]");
  } else {
    // A throwaway local account; the password is made up per run and never stored.
    const pw = `e2e-${crypto.randomUUID()}`;
    await page.goto("/sign-up");
    await page.fill("#name", "E2E Tester");
    await page.fill("#email", `e2e-${Date.now()}@local.test`);
    await page.fill("#password", pw);
    await page.fill("#confirm", pw);
    await page.click("button[type=submit]");
  }
  await page.waitForURL((u) => !/\/sign-(in|up)/.test(u.pathname));
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.context().storageState({ path: STATE });
});
