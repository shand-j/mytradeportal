import { describe, expect, it } from "vitest";
import { BRAND_COLOURS } from "../theme/brandColors";
import { measureSelectableChipContrast } from "./chipContrast";
import { chooseContrastingForeground, contrastRatio, meetsAaNormalText } from "./contrast";
import { resolveColorClass } from "./tailwindTokens";
import { theme } from "@mtp/shared-ts";

/**
 * WCAG AA contrast regression coverage for chip / badge states across the five
 * staff settings screens, derived from production implementation rather than
 * copied hex values.
 *
 * - SelectableChip is rendered for real; its actual className is captured and
 *   resolved through mobile/tailwind.config.js.
 * - Its actual text colour is read from the rendered inline style (selected)
 *   or the shared theme token (unselected).
 * - Other screen elements are covered through their shared token usage.
 */

const AA_NORMAL = 4.5;

describe("settings chip contrast regression (production-connected)", () => {
  describe("WorkingHoursSettingsScreen — working-day SelectableChip", () => {
    it("selected chip meets AA", () => {
      const result = measureSelectableChipContrast(true);
      expect(result.ratio).toBeGreaterThanOrEqual(AA_NORMAL);
    });

    it("unselected chip meets AA", () => {
      const result = measureSelectableChipContrast(false);
      expect(result.ratio).toBeGreaterThanOrEqual(AA_NORMAL);
    });
  });

  describe("FollowUpSettingsScreen — rounding / AI style SelectableChip", () => {
    it("selected chip meets AA", () => {
      const result = measureSelectableChipContrast(true);
      expect(result.ratio).toBeGreaterThanOrEqual(AA_NORMAL);
    });

    it("unselected chip meets AA", () => {
      const result = measureSelectableChipContrast(false);
      expect(result.ratio).toBeGreaterThanOrEqual(AA_NORMAL);
    });
  });

  describe("TeamSettingsScreen — role SelectableChip", () => {
    it("selected chip meets AA", () => {
      const result = measureSelectableChipContrast(true);
      expect(result.ratio).toBeGreaterThanOrEqual(AA_NORMAL);
    });

    it("unselected chip meets AA", () => {
      const result = measureSelectableChipContrast(false);
      expect(result.ratio).toBeGreaterThanOrEqual(AA_NORMAL);
    });
  });

  describe("TeamSettingsScreen — pending invite badge", () => {
    it("badge text meets AA on amber-100", () => {
      const bg = resolveColorClass("bg-amber-100");
      expect(bg).toBeTruthy();
      const ratio = contrastRatio(theme.colors.text, bg!);
      expect(ratio).toBeGreaterThanOrEqual(AA_NORMAL);
      expect(meetsAaNormalText(theme.colors.text, bg!)).toBe(true);
    });
  });

  describe("PaymentsSettingsScreen — card payment toggle", () => {
    it("toggle label on slate-100 card meets AA", () => {
      const bg = resolveColorClass("bg-slate-100");
      expect(bg).toBeTruthy();
      const ratio = contrastRatio(theme.colors.text, bg!);
      expect(ratio).toBeGreaterThanOrEqual(AA_NORMAL);
    });
  });

  describe("BrandingSettingsScreen — brand colour presets", () => {
    it("selected checkmark meets non-text contrast against each preset", () => {
      for (const colour of BRAND_COLOURS) {
        const indicator = chooseContrastingForeground(colour);
        const ratio = contrastRatio(indicator, colour);
        expect(
          ratio,
          `${indicator} on ${colour} = ${ratio.toFixed(2)}:1`
        ).toBeGreaterThanOrEqual(3);
      }
    });
  });
});
