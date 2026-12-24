const EU_COUNTRIES = new Set([
  "AT", "AUT", "BE", "BEL", "BG", "BGR", "HR", "HRV", "CY", "CYP", "CZ", "CZE",
  "DK", "DNK", "EE", "EST", "FI", "FIN", "FR", "FRA", "DE", "DEU", "GR", "GRC",
  "HU", "HUN", "IE", "IRL", "IT", "ITA", "LV", "LVA", "LT", "LTU", "LU", "LUX",
  "MT", "MLT", "NL", "NLD", "PL", "POL", "PT", "PRT", "RO", "ROU", "SK", "SVK",
  "SI", "SVN", "ES", "ESP", "SE", "SWE",
]);

export function normalizeStorefrontCountry(country: string | null | undefined): string | null {
  const normalized = country?.trim().toUpperCase();
  return normalized ? normalized : null;
}

export function isUkOrEuStorefront(country: string | null | undefined): boolean {
  const normalized = normalizeStorefrontCountry(country);
  return normalized === "GB" || normalized === "GBR" || (normalized ? EU_COUNTRIES.has(normalized) : false);
}

export function shouldShowExternalPurchase(
  country: string | null | undefined,
  ukSteeringOverride = false
): boolean {
  const normalized = normalizeStorefrontCountry(country);
  if (normalized === "US" || normalized === "USA") return true;
  return (normalized === "GB" || normalized === "GBR") && ukSteeringOverride;
}
