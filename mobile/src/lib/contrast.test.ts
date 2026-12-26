import { describe, expect, it } from "vitest";
import {
  contrastRatio,
  hexToRgb,
  meetsAaNormalText,
  meetsAaNonText,
  relativeLuminance,
} from "./contrast";

describe("contrast utilities", () => {
  it("parses 6-digit hex colours", () => {
    expect(hexToRgb("#0F1E26")).toEqual({ r: 15, g: 30, b: 38 });
    expect(hexToRgb("#FFFFFF")).toEqual({ r: 255, g: 255, b: 255 });
  });

  it("parses 3-digit hex shorthand", () => {
    expect(hexToRgb("#FFF")).toEqual({ r: 255, g: 255, b: 255 });
    expect(hexToRgb("#000")).toEqual({ r: 0, g: 0, b: 0 });
  });

  it("returns null for invalid colours", () => {
    expect(hexToRgb("not-a-colour")).toBeNull();
    expect(hexToRgb("#GGGGGG")).toBeNull();
  });

  it("computes relative luminance", () => {
    expect(relativeLuminance({ r: 255, g: 255, b: 255 })).toBeCloseTo(1, 5);
    expect(relativeLuminance({ r: 0, g: 0, b: 0 })).toBeCloseTo(0, 5);
  });

  it("computes known contrast ratios", () => {
    // Black on white is exactly 21:1.
    expect(contrastRatio("#000000", "#FFFFFF")).toBeCloseTo(21, 1);
    // White on the app's primary slate ink.
    expect(contrastRatio("#FFFFFF", "#0F1E26")).toBeGreaterThan(15);
  });

  it("detects failing normal-text contrast", () => {
    expect(meetsAaNormalText("#FFFFFF", "#0F1E26")).toBe(true);
    expect(meetsAaNormalText("#F59E0B", "#FFFFFF")).toBe(false);
  });

  it("detects failing non-text contrast", () => {
    expect(meetsAaNonText("#FFFFFF", "#0F1E26")).toBe(true);
    expect(meetsAaNonText("#FEF3C7", "#FFFFFF")).toBe(false);
  });
});
