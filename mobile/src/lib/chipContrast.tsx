/**
 * Production-connected chip contrast helpers.
 *
 * Renders the real SelectableChip, captures its actual View className, resolves
 * the background/text colours through the real Tailwind config + shared theme
 * tokens, and returns the contrast ratio.
 */

import React from "react";
import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { SelectableChip } from "../components/ui/SelectableChip";
import { resolveColorClass } from "./tailwindTokens";
import { contrastRatio } from "./contrast";
import { theme } from "@mtp/shared-ts";

let capturedClassName: string | undefined;
let capturedStyle: Record<string, unknown> | undefined;

vi.mock(import("react-native-web"), async (importOriginal) => {
  const actual = await importOriginal<any>();
  return {
    ...actual,
    View: ({ className, style, children }: any) => {
      capturedClassName = className;
      capturedStyle = style ?? {};
      return (
        <div data-testid="chip-view" className={className} style={style}>
          {children}
        </div>
      );
    },
  };
});

function rgbToHex(rgb: string): string | null {
  const match = rgb.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
  if (!match) return null;
  const toHex = (n: string) => Number(n).toString(16).padStart(2, "0");
  return `#${toHex(match[1])}${toHex(match[2])}${toHex(match[3])}`;
}

export type ChipContrastResult = {
  background: string;
  text: string;
  ratio: number;
  selected: boolean;
};

/**
 * Render the real SelectableChip, capture its actual background class and text
 * colour, resolve both against production tokens, and return the contrast ratio.
 */
export function measureSelectableChipContrast(selected: boolean): ChipContrastResult {
  capturedClassName = undefined;
  capturedStyle = undefined;

  render(<SelectableChip label="Chip" selected={selected} onPress={vi.fn()} />);

  const textEl = screen.getByText("Chip") as HTMLElement;
  const inlineColor = textEl.style.color;

  const background = resolveColorClass(capturedClassName ?? "");
  if (!background) {
    throw new Error(`Could not resolve background class from "${capturedClassName}"`);
  }

  // Selected state sets explicit white inline style; unselected falls back to
  // the shared theme text colour.
  const text = inlineColor ? rgbToHex(inlineColor) ?? theme.colors.text : theme.colors.text;

  return {
    background,
    text,
    ratio: contrastRatio(text, background),
    selected,
  };
}
