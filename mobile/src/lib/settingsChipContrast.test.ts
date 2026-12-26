import { describe, expect, it } from "vitest";
import { contrastRatio, meetsAaNormalText } from "./contrast";

/**
 * WCAG AA contrast regression coverage for shared chip / badge states across
 * the five staff settings screens.
 *
 * Tokens are taken from:
 *  - mobile/tailwind.config.js
 *  - packages/shared/ts/src/theme.ts
 *  - SelectableChip.tsx selected/unselected styles
 *  - Inline Tailwind classes in the settings screens.
 */

type ContrastCase = {
  name: string;
  foreground: string;
  background: string;
  screens: string[];
};

const cases: ContrastCase[] = [
  {
    name: "SelectableChip selected label",
    foreground: "#FFFFFF",
    background: "#0F1E26",
    screens: ["WorkingHoursSettingsScreen", "FollowUpSettingsScreen", "TeamSettingsScreen"],
  },
  {
    name: "SelectableChip unselected label",
    foreground: "#111827",
    background: "#FFFFFF",
    screens: ["WorkingHoursSettingsScreen", "FollowUpSettingsScreen", "TeamSettingsScreen"],
  },
  {
    name: "Settings card label text",
    foreground: "#111827",
    background: "#F1F5F9",
    screens: ["FollowUpSettingsScreen", "PaymentsSettingsScreen"],
  },
  {
    name: "Team pending invite badge text",
    foreground: "#111827",
    background: "#FEF3C7",
    screens: ["TeamSettingsScreen"],
  },
];

describe("settings chip contrast regression (WCAG AA)", () => {
  describe.each(cases)("$name", (c) => {
    it(`passes AA normal text on ${c.screens.join(", ")}`, () => {
      const ratio = contrastRatio(c.foreground, c.background);
      expect(
        ratio,
        `${c.foreground} on ${c.background} = ${ratio.toFixed(2)}:1, expected >= 4.5:1`
      ).toBeGreaterThanOrEqual(4.5);
      expect(meetsAaNormalText(c.foreground, c.background)).toBe(true);
    });
  });
});
