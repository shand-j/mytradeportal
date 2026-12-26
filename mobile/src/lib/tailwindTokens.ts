/**
 * Resolve Tailwind class tokens against the real mobile Tailwind config.
 *
 * Used by contrast regression tests so chip background/text assertions stay
 * tied to production styles rather than copied hex values.
 */

import { createRequire } from "module";
import resolveConfig from "tailwindcss/resolveConfig";

const require = createRequire(import.meta.url);
const tailwindConfig = require("../../tailwind.config.js");
const fullConfig = resolveConfig(tailwindConfig);

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function getColorValue(obj: unknown, path: string[]): string | null {
  if (path.length === 0) {
    if (typeof obj === "string") return obj;
    return null;
  }
  const [head, ...rest] = path;
  if (isObject(obj) && head in obj) {
    return getColorValue(obj[head], rest);
  }
  return null;
}

/**
 * Resolve a single background/text colour class token (e.g. `bg-primary`,
 * `bg-slate-200`, `text-white`) to a hex colour string using the project's
 * Tailwind config. Returns null for unknown tokens.
 */
export function resolveColorClass(className: string): string | null {
  const parts = className.trim().split(/\s+/);
  for (const part of parts) {
    if (part.startsWith("bg-") || part.startsWith("text-") || part.startsWith("border-")) {
      const token = part.replace(/^(bg|text|border)-/, "");
      // Tokens may be "primary", "primary-DEFAULT", "slate-200", "white".
      const segments = token.split("-");
      const value = getColorValue(fullConfig.theme.colors, segments);
      if (typeof value === "string") return normalizeHex(value);
      // Try with DEFAULT suffix for semantic colours like "primary".
      if (segments.length === 1) {
        const defaultValue = getColorValue(fullConfig.theme.colors, [segments[0], "DEFAULT"]);
        if (typeof defaultValue === "string") return normalizeHex(defaultValue);
      }
    }
  }
  return null;
}

function normalizeHex(value: string): string {
  const hex = value.replace("#", "").toLowerCase();
  if (hex.length === 3) {
    return `#${hex
      .split("")
      .map((c) => c + c)
      .join("")}`;
  }
  return `#${hex}`;
}
