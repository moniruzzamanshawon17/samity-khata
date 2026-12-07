import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

// Desktop and phone runs share one database, so each uses its own member.
const MEMBER = { desktop: ["SSR-0010", "Nurjahan Begum"], phone: ["SSR-0007", "Morium Nesa"] } as const;
const OFFLINE_MEMBER = { desktop: ["SSR-0009", "Shirin Akter"], phone: ["SSR-0006", "Hasina Parvin"] } as const;

test("a double tap on Save records the deposit once", async ({ page }, info) => {
  const [no, name] = MEMBER[info.project.name as keyof typeof MEMBER];
  await signIn(page, "collector@example.com");
  await page.goto("/collect");
  await page.getByRole("combobox", { name: "Member", exact: true }).fill(no);
  await page.getByRole("listbox", { name: "Matching members" }).getByRole("option", { name: new RegExp(no) }).click();
  await expect(page.getByLabel("Amount")).not.toHaveValue("");

  const posts: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/api/v1/transactions")) posts.push(r.headers()["idempotency-key"] ?? "");
  });
  const save = page.getByRole("button", { name: /^Save deposit/ });
  await save.dblclick();
  await expect(page.getByText(/^Saved #\d+/)).toBeVisible();

  // At most one request went out, and if two did they carried the same key.
  expect(new Set(posts).size).toBe(1);
  const today = page.locator("section", { hasText: "My collections today" });
  await expect(today.getByText(`${name} · Deposit`)).toHaveCount(1);
});

test("a deposit made offline is queued and sent when the network returns", async ({ page, context }, info) => {
  const [no, name] = OFFLINE_MEMBER[info.project.name as keyof typeof OFFLINE_MEMBER];
  await signIn(page, "collector@example.com");
  await page.goto("/collect");
  await page.getByRole("combobox", { name: "Member", exact: true }).fill(no);
  await page.getByRole("listbox", { name: "Matching members" }).getByRole("option", { name: new RegExp(no) }).click();
  await expect(page.getByLabel("Amount")).not.toHaveValue("");

  await context.setOffline(true);
  await page.getByRole("button", { name: /^Save deposit/ }).click();
  await expect(page.getByText(/No connection/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Waiting to send (1)" })).toBeVisible();

  // Coming back online sends the queue by itself (no tap needed).
  await context.setOffline(false);
  await expect(page.getByRole("heading", { name: /Waiting to send/ })).toHaveCount(0, { timeout: 15_000 });
  await expect(page.locator("section", { hasText: "My collections today" }).getByText(`${name} · Deposit`)).toHaveCount(1);
});
