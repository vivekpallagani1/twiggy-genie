import { expect, test } from "@playwright/test";

test.describe("Twiggy Genie Natural-Language Browser Flow", () => {
  test("natural-language Genie ordering, multi-turn invalidation, approval, live G3 tracking, and reload", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const uniqueEmail = `genie-nl-${Date.now()}@example.com`;
    await page.setViewportSize({ width: 1440, height: 900 });

    // 1. Register synthetic user with veg diet + peanut allergy
    await page.goto("/register");
    await page.getByLabel("Full name").fill("NL Genie Tester");
    await page.getByLabel("Email").fill(uniqueEmail);
    await page.getByRole("textbox", { name: /Password/i }).fill("StrongPass123!");
    await page.getByRole("button", { name: "peanut" }).click();
    await page.getByRole("button", { name: /Create Account/i }).click();
    await page.waitForURL("**/profile");

    // 2. Add Bengaluru delivery address
    await page.getByRole("button", { name: /Add Address/i }).click();
    await page.getByLabel("Street Address").fill("12 MG Road Indiranagar");
    await page.getByRole("button", { name: /Save Address/i }).click();
    await expect(page.getByText("12 MG Road Indiranagar")).toBeVisible();

    // 3. Open Genie workspace & submit natural-language request
    await page.goto("/genie");
    const composer = page.getByLabel("Message Genie");
    await composer.fill("Order a safe vegetarian dish in Bengaluru under ₹500");
    await page.getByRole("button", { name: /Send message/i }).click();

    // 4. Observe tool trace + live cart + order preview (zero orders before approval)
    await expect(page.getByText(/MCP Tool Activity/i)).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText(/Explicit Order Confirmation Required/i)).toBeVisible({
      timeout: 30_000,
    });
    await page.screenshot({ path: "../docs/screenshots/genie-preview.png", fullPage: false });

    // Verify zero orders placed before explicit approval
    await expect(page.getByText(/Order Placed/i)).toHaveCount(0);

    // 5. Multi-turn modification ("make it two") -> new preview replaces old
    await composer.fill("make it two");
    await page.getByRole("button", { name: /Send message/i }).click();
    await expect(composer).toBeEnabled({ timeout: 30_000 });
    await expect(page.getByText(/2 ×/i).first()).toBeVisible();

    // 6. Explicit approval -> order placed -> live G3 tracking inside Genie
    await page.getByRole("button", { name: /Confirm & Place Order/i }).click();
    await expect(page.getByText(/Order Placed \(PLACED\)/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/Live SSE|DELIVERED/i).first()).toBeVisible();
    await page.screenshot({ path: "../docs/screenshots/genie-tracking.png", fullPage: false });

    // 7. Navigate to full tracking page & reload session
    await page.getByRole("button", { name: /Full Tracking/i }).click();
    await page.waitForURL("**/orders/**");
    await expect(page.getByText("Order Placed", { exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByText("Order Placed", { exact: true })).toBeVisible();
  });
});
