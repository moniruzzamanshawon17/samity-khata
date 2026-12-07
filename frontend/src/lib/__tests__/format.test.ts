import { describe, expect, it } from "vitest";
import { isBdMobile, paisaToInput, takaToPaisa, ymd } from "../format";

describe("takaToPaisa", () => {
  it.each([
    ["500", 50_000],
    ["1777.5", 177_750],
    ["1777.50", 177_750],
    ["0.07", 7],
    ["1,86,500", 18_650_000],
    ["Tk 500", 50_000],
    ["৳ ৫০০", 50_000],
    ["১২৫০.৫০", 125_050],
  ])("%s → %i paisa", (input, paisa) => {
    expect(takaToPaisa(input)).toBe(paisa);
  });

  it("never introduces floating-point error", () => {
    // parseFloat("1.15") * 100 = 114.99999999999999; integer parsing gives exactly 115.
    expect(takaToPaisa("1.15")).toBe(115);
    expect(takaToPaisa("4.35")).toBe(435);
  });

  it.each(["", "abc", "-5", "1.234", ".5", "5.", "1e5"])("rejects %j", (input) => {
    expect(takaToPaisa(input)).toBeNull();
  });
});

describe("paisaToInput", () => {
  it("writes what an amount box should show", () => {
    expect(paisaToInput(50_000)).toBe("500");
    expect(paisaToInput(177_750)).toBe("1777.50");
    expect(paisaToInput(7)).toBe("0.07");
  });

  it("round-trips with takaToPaisa", () => {
    for (const p of [1, 99, 100, 12_345, 5_000_000]) expect(takaToPaisa(paisaToInput(p))).toBe(p);
  });
});

describe("isBdMobile", () => {
  it.each(["01712345678", "+8801712345678", "০১৭১২৩৪৫৬৭৮", "017-1234-5678"])("accepts %s", (n) => {
    expect(isBdMobile(n)).toBe(true);
  });
  it.each(["0171234567", "01212345678", "1712345678", "abc"])("rejects %s", (n) => {
    expect(isBdMobile(n)).toBe(false);
  });
});

describe("ymd", () => {
  it("parses ISO dates and never throws on junk", () => {
    expect(ymd("2026-07-10")).toEqual([2026, 7, 10]);
    expect(ymd("2026-07-10T05:00:00Z")).toEqual([2026, 7, 10]);
    expect(ymd("")).toHaveLength(3);
  });
});
