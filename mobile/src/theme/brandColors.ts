/**
 * Brand colour preset palette used by the white-label colour picker.
 *
 * Kept in a native-dependency-free module so it can be imported by tests and
 * other shared code without pulling in expo-image / expo-image-picker.
 */
export const BRAND_COLOURS = [
  "#FFC107", // hi-vis yellow
  "#0EA5E9", // sky
  "#059669", // emerald
  "#D97706", // amber
  "#DC2626", // red
  "#111827", // slate
] as const;
