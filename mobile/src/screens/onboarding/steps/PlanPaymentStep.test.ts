import { describe, expect, it } from "vitest";
import { FALLBACK_PLANS } from "./PlanPaymentStep";

describe("PlanPaymentStep fallback catalogue", () => {
  it("matches the current flat per-business prices", () => {
    expect(
      FALLBACK_PLANS.map((plan) => ({
        key: plan.key,
        monthly: plan.monthlyPriceGbp,
        annual: plan.annualPriceGbp,
      }))
    ).toEqual([
      { key: "sole_trader", monthly: 39, annual: 390 },
      { key: "pro", monthly: 59, annual: 590 },
      { key: "team", monthly: 119, annual: 1190 },
    ]);
  });
});
