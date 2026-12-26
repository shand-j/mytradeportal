import * as WebBrowser from "expo-web-browser";

/** In-app browser helper for customer payment and permitted subscription pages. */

/**
 * Open a payment page that confirms in-page (e.g. the Stripe /pay page, whose
 * return flow is ?paid=1 on the same https URL — no mtp:// redirect) in a
 * plain in-app browser. There is no redirect to listen for, so the user
 * closes the sheet manually after paying.
 */
export async function openInAppBrowser(url: string): Promise<void> {
  await WebBrowser.openBrowserAsync(url);
}
