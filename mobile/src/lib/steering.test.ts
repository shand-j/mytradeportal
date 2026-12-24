import { describe, expect, it } from "vitest";
import {
  isUkOrEuStorefront,
  normalizeStorefrontCountry,
  shouldShowExternalPurchase,
} from "./steering";

describe("storefront normalisation", () => {
  it("accepts Apple alpha-2 and alpha-3 country codes", () => {
    expect(normalizeStorefrontCountry(" gb ")).toBe("GB");
    expect(normalizeStorefrontCountry("usa")).toBe("USA");
    expect(normalizeStorefrontCountry("")).toBeNull();
    expect(normalizeStorefrontCountry(null)).toBeNull();
  });

  it.each(["GB", "GBR", "DE", "DEU", "FR", "FRA", "IE", "IRL", "ES", "ESP"])(
    "identifies %s as a restricted UK/EU storefront",
    (country) => {
      expect(isUkOrEuStorefront(country)).toBe(true);
    }
  );

  it("does not classify the US or an unknown storefront as UK/EU", () => {
    expect(isUkOrEuStorefront("US")).toBe(false);
    expect(isUkOrEuStorefront(null)).toBe(false);
  });
});

describe("external purchase steering", () => {
  it.each(["US", "USA", "us"])("allows the external purchase CTA for %s", (country) => {
    expect(shouldShowExternalPurchase(country)).toBe(true);
  });

  it.each(["GB", "GBR", "DE", "DEU", "FR", "FRA", null, undefined])(
    "hides the external purchase CTA by default for %s",
    (country) => {
      expect(shouldShowExternalPurchase(country)).toBe(false);
    }
  );

  it("allows the remote CMA override only for the UK", () => {
    expect(shouldShowExternalPurchase("GB", true)).toBe(true);
    expect(shouldShowExternalPurchase("GBR", true)).toBe(true);
    expect(shouldShowExternalPurchase("DE", true)).toBe(false);
    expect(shouldShowExternalPurchase("FRA", true)).toBe(false);
    expect(shouldShowExternalPurchase(null, true)).toBe(false);
  });
});
