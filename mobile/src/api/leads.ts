import { api } from "../lib/apiClient";

/** Consent wording version shown on the pre-signup email capture screen. */
export const APP_LEAD_CONSENT_VERSION = "app-download-v1";

/**
 * Capture a consented email before native registration, so downloaders who
 * do not finish signing up can be contacted about getting started
 * (John's decision, 2027-01-02). Server stores source + timestamp and the
 * consent version; rows are deletable and marked converted at signup.
 */
export async function captureAppLead(email: string): Promise<void> {
  await api.post(
    "/leads/app-download",
    {
      email: email.trim().toLowerCase(),
      consent: true,
      consentVersion: APP_LEAD_CONSENT_VERSION,
      source: "ios_app",
    },
    { auth: false }
  );
}
