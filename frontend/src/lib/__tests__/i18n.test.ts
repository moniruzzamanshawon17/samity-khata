import { describe, expect, it } from "vitest";
import { interpolate, translate } from "../i18n";

describe("translate", () => {
  it("returns the English key in English, Bangla in Bangla", () => {
    expect(translate("Members", "en")).toBe("Members");
    expect(translate("Members", "bn")).toBe("সদস্য");
  });

  it("falls back to English when a key has no Bangla", () => {
    expect(translate("A sentence nobody translated", "bn")).toBe("A sentence nobody translated");
  });

  it("fills placeholders, with Bangla digits in Bangla", () => {
    expect(translate("Showing {from}–{to} of {total}", "en", { from: 1, to: 20, total: 57 })).toBe("Showing 1–20 of 57");
    expect(translate("Showing {from}–{to} of {total}", "bn", { from: 1, to: 20, total: 57 })).toBe("৫৭টির মধ্যে ১–২০");
  });
});

describe("interpolate", () => {
  it("leaves unknown placeholders alone", () => {
    expect(interpolate("Hello {name}, {other}", { name: "Rahima" }, "en")).toBe("Hello Rahima, {other}");
  });
});
