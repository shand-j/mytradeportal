/**
 * WCAG 2.2 contrast utilities.
 *
 * Deterministic regression helpers used by mobile unit tests so chip/text
 * colour pairs cannot silently fall below AA thresholds.
 */

type Rgb = { r: number; g: number; b: number };

const AA_NORMAL_TEXT = 4.5;
const AA_LARGE_TEXT = 3.0;
const AA_NON_TEXT = 3.0;

export { AA_NORMAL_TEXT, AA_LARGE_TEXT, AA_NON_TEXT };

export function hexToRgb(hex: string): Rgb | null {
  const normalized = hex.replace("#", "").trim().toUpperCase();
  if (/^[0-9A-F]{3}$/.test(normalized)) {
    const full = normalized
      .split("")
      .map((c) => c + c)
      .join("");
    return parseRgb(full);
  }
  if (/^[0-9A-F]{6}$/.test(normalized)) {
    return parseRgb(normalized);
  }
  return null;
}

function parseRgb(hex6: string): Rgb {
  const num = parseInt(hex6, 16);
  return {
    r: (num >> 16) & 255,
    g: (num >> 8) & 255,
    b: num & 255,
  };
}

function srgbToLinear(channel: number): number {
  const s = channel / 255;
  return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
}

export function relativeLuminance(rgb: Rgb): number {
  return (
    0.2126 * srgbToLinear(rgb.r) +
    0.7152 * srgbToLinear(rgb.g) +
    0.0722 * srgbToLinear(rgb.b)
  );
}

/**
 * Contrast ratio of two sRGB hex colours, per WCAG.
 * Throws if either value is not a 3- or 6-digit hex colour.
 */
export function contrastRatio(foreground: string, background: string): number {
  const fg = hexToRgb(foreground);
  const bg = hexToRgb(background);
  if (!fg || !bg) {
    throw new Error(`Invalid hex colour pair: ${foreground} on ${background}`);
  }
  const l1 = relativeLuminance(fg);
  const l2 = relativeLuminance(bg);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return (lighter + 0.05) / (darker + 0.05);
}

export function meetsAaNormalText(foreground: string, background: string): boolean {
  return contrastRatio(foreground, background) >= AA_NORMAL_TEXT;
}

export function meetsAaLargeText(foreground: string, background: string): boolean {
  return contrastRatio(foreground, background) >= AA_LARGE_TEXT;
}

export function meetsAaNonText(foreground: string, background: string): boolean {
  return contrastRatio(foreground, background) >= AA_NON_TEXT;
}

/**
 * Choose a light or dark foreground colour that will contrast with the given
 * background. Uses the same relative-luminance formula as WCAG contrast.
 */
export function chooseContrastingForeground(background: string): "#FFFFFF" | "#111827" {
  const rgb = hexToRgb(background);
  if (!rgb) return "#111827";
  return relativeLuminance(rgb) > 0.179 ? "#111827" : "#FFFFFF";
}

