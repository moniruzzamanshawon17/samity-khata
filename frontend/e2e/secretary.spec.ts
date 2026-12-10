import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("dashboard totals come from the server and the secretary sees only their samity", async ({ page }) => {
  await signIn(page, "secretary@example.com");
  await expect(page.getByText("Total savings")).toBeVisible();
  await page.goto("/members");
  await expect(page.getByText("SSR-0001")).toBeVisible();
  // Padma's members belong to another samity (another customer of the platform).
  await page.getByPlaceholder("Search name, phone or member no.").fill("PMS-0001");
  await expect(page.getByText(/No members match/)).toBeVisible();
});

test("loan preview shows the server's eligibility and schedule", async ({ page }) => {
  await signIn(page, "secretary@example.com");
  await page.goto("/loans/new");
  await page.getByRole("combobox", { name: "Member", exact: true }).fill("SSR-0004");
  await page.getByRole("listbox", { name: "Matching members" }).getByRole("option", { name: /SSR-0004/ }).click();
  await page.getByLabel("Amount").fill("5000");
  await expect(page.getByText("Monthly instalment")).toBeVisible();
  await expect(page.getByText(/Clause 4.2/)).toBeVisible();
  // SSR-0001 already has an open loan: the server lists it as a problem.
  await page.getByRole("button", { name: "Change member" }).click();
  await page.getByRole("combobox", { name: "Member", exact: true }).fill("SSR-0001");
  await page.getByRole("listbox", { name: "Matching members" }).getByRole("option", { name: /SSR-0001/ }).click();
  await expect(page.getByText(/already has an open loan/i)).toBeVisible();
  await expect(page.getByRole("button", { name: /Issue loan/ })).toBeDisabled();
});

test("a session survives a reload (refresh cookie) and logout ends it", async ({ page }) => {
  await signIn(page, "secretary@example.com");
  await page.reload();
  await expect(page.getByText("Total savings")).toBeVisible(); // restored from the httpOnly cookie
  expect(await page.evaluate(() => Object.keys(localStorage).filter((k) => k.includes("token")))).toEqual([]);

  await page.getByRole("button", { name: /Nasrin/ }).first().click();
  await page.getByRole("menuitem", { name: "Sign out" }).or(page.getByRole("button", { name: "Sign out" })).first().click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/members");
  await expect(page).toHaveURL(/\/login/);
});

test("the pricing page knows you are signed in", async ({ page }) => {
  await signIn(page, "secretary@example.com");
  await page.goto("/pricing");
  await expect(page.getByRole("link", { name: "Sign in" })).toHaveCount(0);
  await page.getByRole("link", { name: "Back to dashboard" }).first().click();
  await expect(page.getByText("Total savings")).toBeVisible();
});

test("the secretary can check waiting online payments", async ({ page }) => {
  await signIn(page, "secretary@example.com");
  await page.goto("/payments");
  await expect(page.getByRole("heading", { name: "Online payments" })).toBeVisible();
  await page.getByRole("button", { name: "Check waiting payments now" }).click();
  await expect(page.getByText(/^Checked \d+:/)).toBeVisible();
});
