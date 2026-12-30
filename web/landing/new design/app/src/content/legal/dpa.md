This schedule is the Article 28 UK GDPR data processing agreement between you (controller) and us (processor) for homeowner and job data. It is incorporated automatically when you subscribe.

### S1. Roles and scope

**S1.1** You are the controller of homeowner, landlord, tenant, site-contact and your staff/subcontractor personal data in Customer Data. We are your processor. For account, billing and usage data about you and your users, we act as controller under the Privacy Notice.

**S1.2** Annex A describes the processing. If this schedule conflicts with the main terms about personal data, this schedule prevails.

### S2. Processor commitments

**S2.1 Documented instructions.** We will process personal data only on your documented instructions, including your actions in the app and these terms, unless UK law requires otherwise — in which case we will tell you first, unless the law prohibits it. We will tell you if we believe an instruction infringes UK GDPR.

**S2.2 Confidentiality.** People authorised to process personal data for us are bound by confidentiality duties.

**S2.3 Security.** We maintain appropriate technical and organisational measures as described in Annex C, including encryption in transit and at rest, access controls, and API configuration so that AI providers do not train on Customer Data.

**S2.4 Assistance.** Taking into account the nature of processing, we will assist you by appropriate technical and organisational measures, as far as possible, with data subject rights requests, and with your security, breach-notification, data protection impact assessment and prior-consultation obligations. If a request is manifestly excessive we may charge a reasonable fee, agreed in advance.

**S2.5 Breach notification.** We will notify you without undue delay after becoming aware of a personal data breach affecting Customer Data, and in any event target notification within 48 hours, with the information we have about its nature, likely consequences and measures taken.

**S2.6 Return and deletion.** At the end of the contract we will, at your choice exercised through the export facility, return Customer Data during the 30-day export window and then delete it as clause 16.2 describes, unless UK law requires storage.

**S2.7 Audit.** We will make available information reasonably necessary to demonstrate compliance — starting with our security summary and any third-party certifications — and allow audits, including inspections, only where that information is insufficient, on reasonable notice, during business hours, under confidentiality, no more than once a year except after a breach, and at your cost unless the audit finds material non-compliance.

### S3. Sub-processors

**S3.1 General authorisation.** You authorise us to use the sub-processors listed in Annex B and on our live sub-processor page at https://www.mytradeportal.co.uk/subprocessors, covering cloud hosting, email/SMS delivery, payments, analytics/support and AI API providers.

**S3.2 Changes.** We will give at least 30 days' advance notice of additions or replacements by email or in-app notice. You may object on reasonable data protection grounds; if we cannot reasonably accommodate the objection, you may cancel the affected service before the change takes effect and clause 16.1 will apply. Emergency replacements to maintain security or availability may take effect sooner, with notice as soon as practicable.

**S3.3 Flow-down.** We will impose data protection obligations on sub-processors no less protective than this schedule, and we remain liable for their performance as for our own.

### S4. International transfers

**S4.1** Personal data may be processed outside the UK only where a UK GDPR transfer mechanism is in place: UK adequacy regulations, the UK International Data Transfer Agreement (IDTA), the UK Addendum to the EU Standard Contractual Clauses, or the UK Extension to the EU–US Data Privacy Framework where the recipient is certified for the relevant data. Annex B states the mechanism for each sub-processor.

### S5. Liability

**S5.1** Liability under this schedule is subject to clause 13 of the main terms, to the extent permitted by law. Each party remains responsible for its own UK GDPR fines and regulatory consequences arising from its own breaches.

### Annex A — Processing details

| Item | Detail |
|---|---|
| Subject matter | Hosted quoting, invoicing, AI drafting and job administration |
| Duration | Subscription term plus the 30-day export window, then deletion under clause 16.2 |
| Nature and purpose | Storage, formatting, PDF generation, email/SMS delivery, and zero-training AI draft generation on your instructions |
| Data subjects | Homeowners, landlords, tenants, site contacts, and your staff and subcontractors |
| Personal data | Names, property and billing addresses, emails, phone numbers, gate/access notes, quote and invoice records, job notes and site photos |
| Excluded data | Special category data is expressly excluded and must not be uploaded (clause 6.2) |
| Controller duties | You must have a lawful basis for the data, give homeowners required privacy information, and only instruct processing you are entitled to instruct |

### Annex B — Sub-processors

The live register at [mytradeportal.co.uk/subprocessors](https://www.mytradeportal.co.uk/subprocessors) is authoritative. The current providers are:

| Provider | Purpose and data | Location, retention and transfer safeguard |
|---|---|---|
| Moonshot AI PTE. LTD. (Kimi) | AI drafting using redacted job notes and outputs; customer photos are excluded from first-party Moonshot vision and optional photo analysis requires a separately listed UK/EEA-hosted provider. Written zero-training terms apply | Written enterprise terms govern processing location, retention and UK transfer safeguards. Singapore is the default API location. Contact compliance@mytradeportal.co.uk for the agreement safeguards. |
| OpenAI OpCo, LLC | AI drafting using prompts, job notes, photos and outputs; no API training or data-sharing opt-in | US by default; eligible data-residency settings may apply. Abuse-monitoring logs up to 30 days unless zero retention applies. EU SCCs with UK Addendum. |
| OVHcloud AI Endpoints | Optional photo-AI inference using Qwen vision models; activated only after Art. 28 DPA verification and separate UK/EEA endpoint configuration; real-time processing only, zero data retention under the DPA | EU datacentres (OVHcloud does not guarantee France and does not offer region choice); UK adequacy regulations apply to EEA processing |
| Resend — Plus Five Five, Inc. | Transactional email content, recipient address and delivery records | Customer data stored in the US; selected sending region controls send origin only. Email/log data up to 30 days on current standard plans. EU SCCs/UK Addendum or applicable UK-US Data Privacy Framework extension. |
| The SMS Works Ltd (company 10663067) | SMS recipient number, message content and delivery records | UK AWS processing. Delivery reports 90 days; archived records up to 7 years where applicable. AI Optimisation is disabled. No UK international transfer for UK processing. |
| Railway Corporation | Application hosting, databases, object storage, logs and backups | Selected service region plus US West for operational logs. Retention follows the service plan; backup expiry can be up to 90 days. EU SCCs with UK Addendum. |
| Stripe Payments UK, Ltd and Stripe, LLC | Homeowner card payments, payment metadata, fraud/AML checks and reconciliation | UK/Ireland primary processing with US/global affiliates. Financial records retained as required by law. UK Extension to the EU-US Data Privacy Framework where certified, with UK International Data Transfer Addendum fallback. |
| Paddle.com Market Limited / Paddle.com Inc. | Subscription merchant of record, billing, tax and payment records | UK-established merchant of record with processing under the Paddle DPA. Financial/tax retention as required by law. EU SCCs with UK Approved Addendum. |
| Apple Distribution International Ltd / Apple Inc. | App Store distribution, IAP subscription and transaction records | Ireland with US onward processing under Apple SCCs. Apple is an independent controller for App Store account/payment data. UK adequacy applies to Ireland; onward safeguards use Apple SCCs. |
### Annex C — Security measures

- Encryption of personal data in transit (TLS) and at rest.
- Access controls on a least-privilege basis; named accounts for our personnel; prompt removal of access for leavers.
- Password and single-use-link authentication controls for customer accounts. Customer MFA is not currently offered.
- API configuration with AI providers so Customer Data is not used for model training, with data-sharing opt-ins disabled.
- Logging and monitoring for security events; vulnerability and patch management.
- Encrypted backups with tested restoration; deletion from backups in the ordinary cycle (clause 16.2).
- Confidentiality duties and data protection training for authorised personnel.
- Incident response process, including breach notification under S2.5.
