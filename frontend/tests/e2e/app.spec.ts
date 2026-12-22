import { expect, test } from "@playwright/test";

test.describe("Twiggy Genie Phase 7 E2E", () => {
  test("responsive landing page has no horizontal overflow on desktop, tablet, and mobile", async ({
    page,
  }) => {
    for (const vp of [
      { width: 1440, height: 900 },
      { width: 768, height: 1024 },
      { width: 390, height: 844 },
    ]) {
      await page.setViewportSize(vp);
      await page.goto("/");
      await expect(page.getByRole("heading", { name: /Good food\./i })).toBeVisible();
      if (vp.width === 1440) {
        await page.screenshot({ path: "../docs/screenshots/homepage.png", fullPage: true });
      }
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
      );
      expect(overflow).toBe(false);
    }
  });

  test("full authenticated journey: register, address, browse, normal order, high-value 2-step, track, reload", async ({
    page,
  }) => {
    const uniqueEmail = `e2e-${Date.now()}@example.com`;
    await page.setViewportSize({ width: 1440, height: 900 });

    // 1. Register
    await page.goto("/register");
    await page.getByLabel("Full Name").fill("E2E Tester");
    await page.getByLabel("Email").fill(uniqueEmail);
    await page.getByRole("textbox", { name: /Password/i }).fill("StrongPass123!");
    await page.getByRole("button", { name: /Create Account/i }).click();
    await page.waitForURL("**/profile");

    // Verify no refresh/access token leaked to localStorage
    const localStorageKeys = await page.evaluate(() => Object.keys(window.localStorage));
    expect(localStorageKeys.join(",")).not.toMatch(/token|refresh|jwt/i);

    // 2. Add a Bengaluru delivery address
    await page.getByRole("button", { name: /Add Address/i }).click();
    await page.getByLabel("Street Address").fill("100ft Road Indiranagar");
    await page.getByRole("button", { name: /Save Address/i }).click();
    await expect(page.getByText("100ft Road Indiranagar")).toBeVisible();

    // 3. Reload page -> session restores via HttpOnly cookie
    await page.reload();
    await expect(page.getByText("100ft Road Indiranagar")).toBeVisible();

    // 4. Browse open Bengaluru restaurants & add a veg dish
    await page.goto("/restaurants");
    await page.getByLabel("Open restaurants only").check();
    await page.getByRole("button", { name: /View Menu/i }).first().click();
    await page.waitForURL("**/restaurants/**");

    const addBtn = page.getByRole("button", { name: /^Add to Cart$/i }).first();
    await expect(addBtn).toBeVisible();
    await addBtn.click();
    await expect(page.getByText(/Added 1 ×/i)).toBeVisible();

    // 5. Open Genie workspace, preview normal order & confirm 1-step
    await page.goto("/genie");
    await page.getByRole("button", { name: /Preview Order for Confirmation/i }).click();
    await expect(page.getByText(/Explicit Order Confirmation Required/i)).toBeVisible();
    await page.getByRole("button", { name: /Confirm & Place Order/i }).click();
    await expect(page.getByText(/Order Placed \(PLACED\)/i)).toBeVisible();

    // 6. Track order via live G3 tracker card
    await expect(page.getByText(/Live SSE|DELIVERED/i).first()).toBeVisible();
    await page.getByRole("button", { name: /Full Tracking/i }).click();
    await page.waitForURL("**/orders/**");
    await expect(page.getByText("Order Placed", { exact: true })).toBeVisible();

    // Verify G2 Preference Memory section on /profile
    await page.goto("/profile");
    await expect(page.getByText(/Learned Food Preferences \(G2\)/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /Reset Preferences/i })).toBeVisible();

    // 7. High-value >₹2,000 2-step confirmation test
    await page.goto("/restaurants");
    await page.getByLabel("Open restaurants only").check();
    await page.getByRole("button", { name: /View Menu/i }).first().click();
    const plusBtn = page.locator("button[aria-label^='Increase quantity']").first();
    for (let i = 0; i < 15; i++) {
      await plusBtn.click();
    }
    await page.getByRole("button", { name: /^Add to Cart$/i }).first().click();
    await page.goto("/genie");
    await page.getByRole("button", { name: /Preview Order for Confirmation/i }).click();
    const step1Btn = page.getByRole("button", { name: /Approve Order \(Step 1 of 2\)/i });
    await expect(step1Btn).toBeVisible();
    await step1Btn.click();
    const step2Btn = page.getByRole("button", {
      name: /Confirm High-Value Order \(Step 2 of 2\)/i,
    });
    await expect(step2Btn).toBeVisible();
    await step2Btn.click();
    await expect(page.getByText(/Order Placed \(PLACED\)/i)).toBeVisible();
  });
});
