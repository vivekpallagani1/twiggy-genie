import { expect, test } from "@playwright/test";

const OUT = "../docs/screenshots/ui-redesign";

test.describe("UI Redesign Screenshots & Responsive/A11y Audit", () => {
  test("capture all 15 redesign screenshots and verify viewports", async ({ page }) => {
    test.setTimeout(120_000);
    const email = `redesign-${Date.now()}@example.com`;

    // 1. Desktop & Large Desktop Homepage + Mobile Homepage
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.goto("/");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth),
    ).toBe(true);

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Good food\./i })).toBeVisible();
    await page.screenshot({ path: `${OUT}/desktop-homepage.png`, fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth),
    ).toBe(true);
    await page.screenshot({ path: `${OUT}/mobile-homepage.png`, fullPage: true });

    // 2. Login & Register
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login");
    await page.screenshot({ path: `${OUT}/login.png`, fullPage: true });

    await page.goto("/register");
    await page.screenshot({ path: `${OUT}/register.png`, fullPage: true });

    // Register user & add address
    await page.getByLabel("Full name").fill("Aarav Sharma");
    await page.getByLabel("Email").fill(email);
    await page.getByRole("textbox", { name: /Password/i }).fill("StrongPass123!");
    await page.getByRole("button", { name: /Create Account/i }).click();
    await page.waitForURL("**/profile");

    await page.getByRole("button", { name: /Add Address/i }).click();
    await page.getByLabel("Street Address").fill("100ft Rd Indiranagar");
    await page.getByRole("button", { name: /Save Address/i }).click();
    await expect(page.getByText("100ft Rd Indiranagar")).toBeVisible();
    await page.screenshot({ path: `${OUT}/profile.png`, fullPage: false });
    await page.getByText(/Learned Food Preferences/i).scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${OUT}/preference-memory.png`, fullPage: false });

    // 3. Restaurant Catalogue & Menu
    await page.goto("/restaurants");
    await page.getByLabel("Open restaurants only").check();
    await expect(page.getByRole("button", { name: /View Menu/i }).first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${OUT}/restaurant-catalogue.png`, fullPage: false });

    await page.getByRole("button", { name: /View Menu/i }).first().click();
    await page.waitForURL("**/restaurants/**");
    await expect(page.getByRole("button", { name: /^Add to Cart$/i }).first()).toBeVisible();
    await page.screenshot({ path: `${OUT}/restaurant-menu.png`, fullPage: false });

    await page.getByRole("button", { name: /^Add to Cart$/i }).first().click();
    await expect(page.getByText(/Added 1 ×/i)).toBeVisible();

    // 4. Genie Chat, Cart Panel & Normal Order Confirmation
    await page.goto("/genie");
    await expect(page.getByRole("heading", { name: "Your Cart" })).toBeVisible();
    await page.screenshot({ path: `${OUT}/genie-chat.png`, fullPage: false });
    await page.screenshot({ path: `${OUT}/cart-panel.png`, fullPage: false });

    await page.getByRole("button", { name: /Preview Order for Confirmation/i }).click();
    await expect(page.getByText(/Explicit Order Confirmation Required/i)).toBeVisible();
    await page.screenshot({ path: `${OUT}/order-confirmation.png`, fullPage: false });

    await page.getByRole("button", { name: /Confirm & Place Order/i }).click();
    await expect(page.getByText(/Order Placed \(PLACED\)/i)).toBeVisible();

    // 5. Live Order Tracking (Desktop & Mobile) + Order History
    await page.getByRole("button", { name: /Full Tracking/i }).click();
    await page.waitForURL("**/orders/**");
    await expect(page.getByText("Order Placed", { exact: true })).toBeVisible();
    await page.waitForTimeout(350);
    await page.screenshot({ path: `${OUT}/live-order-tracking.png`, fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: `${OUT}/mobile-tracking.png`, fullPage: true });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/orders");
    await page.screenshot({ path: `${OUT}/order-history.png`, fullPage: true });

    // 6. High-Value Confirmation (>₹2,000)
    await page.goto("/restaurants");
    await page.getByLabel("Open restaurants only").check();
    await page.getByRole("button", { name: /View Menu/i }).first().click();
    const plusBtn = page.locator("button[aria-label^='Increase quantity']").first();
    for (let i = 0; i < 15; i++) {
      await plusBtn.click();
    }
    await page.getByRole("button", { name: /^Add to Cart$/i }).first().click();
    await expect(page.getByText(/Added \d+ ×/i)).toBeVisible();
    await page.goto("/genie");
    await page.getByRole("button", { name: /Preview Order for Confirmation/i }).click();
    await page.getByRole("button", { name: /Approve Order \(Step 1 of 2\)/i }).click();
    await expect(
      page.getByRole("button", { name: /Confirm High-Value Order \(Step 2 of 2\)/i }),
    ).toBeVisible();
    await page.screenshot({ path: `${OUT}/high-value-confirmation.png`, fullPage: false });
  });
});
