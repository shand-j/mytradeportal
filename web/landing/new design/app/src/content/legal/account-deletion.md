### How to delete your account

You can delete your account from inside the app. Do not uninstall the app first — deletion must be requested while you are still able to sign in.

- **Business account (the electrician or admin):** open **Settings → Account → Delete account**. You will need your current password and every acknowledgement shown on screen. If you are the admin, this offboards the whole business and every team member.
- **Customer account (homeowner):** from your electrician's branded customer portal, open **Account → Delete account** and confirm your email address. If your customer account was created without a password, we will email you a one-time verification code to confirm the request.

If you cannot sign in, or need us to start the process for you, email [compliance@mytradeportal.co.uk](mailto:compliance@mytradeportal.co.uk) from the email address on the account.

### What is deleted

When you confirm deletion:

- Your login is deactivated and every active token is revoked immediately. You can no longer access the account.
- Staff users: email, name, phone and credentials are cleared or replaced with an anonymised placeholder.
- Customer accounts: email, name, phone, address and property profile are cleared or replaced.
- CRM contacts, properties, communications content, quote-request free text and AI summaries are cleared.
- Document access tokens, magic-link tokens, invite tokens and password-reset tokens are revoked.
- The tenant subdomain, public business pages and all API access stop working.

### What is kept, and why

| Data | Retention | Reason |
|---|---|---|
| Invoices, invoice line items and payments | 6 years from the end of the financial year they relate to | HMRC record-keeping requirement |
| Accepted quotes and quote line items | 6 years, as supporting evidence for invoices | HMRC |
| Audit logs | 6 years | SOC2 / dispute evidence |
| Anonymised operational rows | Until the financial records are hard-deleted | Referential integrity |

### Export your data first

The app includes an export facility for business accounts. We strongly recommend downloading your records before you delete the account. Once deletion is confirmed, live access is gone and personal data is anonymised immediately.

Our Terms & Conditions give a 30-day export window after a normal subscription cancellation. The account-deletion flow is different: it is immediate, so use the export step before you confirm.

### Completion timeline

- **Immediately:** account access stops and tokens are revoked; personal data is anonymised in place.
- **During deletion:** non-financial customer media and messages that are not tied to a retained invoice or quote are deleted.
- **Within 90 days:** encrypted backups containing pre-deletion data age out on a rolling schedule.
- **6 years:** financial records are retained as required by UK tax law, then hard-deleted.

### Billing cancellations

- **Paddle web subscriptions:** the server asks Paddle to cancel immediately. If Paddle cannot process the request, local access is still revoked and the cancellation is left pending for our support team to reconcile.
- **App Store subscriptions:** deleting your account does not cancel or refund an Apple subscription. You must cancel separately in iOS Settings or StoreKit. The subscription remains with Apple until it expires.
- **Stripe Connect:** the connected account is closed as part of business offboarding.

### Questions?

Email [compliance@mytradeportal.co.uk](mailto:compliance@mytradeportal.co.uk).
