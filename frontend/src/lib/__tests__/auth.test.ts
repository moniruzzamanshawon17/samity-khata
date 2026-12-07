import { describe, expect, it } from "vitest";
import { safeFrom } from "../auth";

describe("safeFrom", () => {
  it("only follows paths inside the app", () => {
    expect(safeFrom("/members/3")).toBe("/members/3");
    expect(safeFrom("//evil.example/x")).toBeNull();
    expect(safeFrom("https://evil.example")).toBeNull();
    expect(safeFrom(undefined)).toBeNull();
    expect(safeFrom(42)).toBeNull();
  });
});
