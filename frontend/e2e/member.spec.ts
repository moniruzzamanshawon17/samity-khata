import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("a member pays an instalment online and sees it on their loan", async ({ page }) => {
  await signIn(page, "rahima@example.com");
  await page.goto("/me/loan");
  await page.getByRole("button", { name: /with bKash/ }).click();
  // The test checkout (fake provider) asks for wallet, OTP and PIN like bKash.
  await expect(page.getByText("Test payment", { exact: true })).toBeVisible();
  await page.getByLabel("Your wallet number").fill("01712345678");
  await page.getByRole("button", { name: "Proceed" }).click();
  await page.getByLabel(/Verification code/).fill("123456");
  await page.getByRole("button", { name: "Proceed" }).click();
  await page.getByLabel(/PIN for/).fill("12121");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page).toHaveURL(/\/me\/loan\?payment=success/);
  await expect(page.getByText("Payment received. Thank you!")).toBeVisible();
});

test("a member can cancel on the checkout page", async ({ page }) => {
  await signIn(page, "rahima@example.com");
  await page.goto("/me/loan");
  await page.getByRole("button", { name: /with bKash/ }).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page).toHaveURL(/\/me\/loan\?payment=cancelled/);
  await expect(page.getByText("Payment cancelled.")).toBeVisible();
});
