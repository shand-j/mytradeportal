# Data Processing Agreement (UK GDPR Article 28)

> DRAFT v1 — 2026-11-20 — prepared for review by a qualified UK commercial/technology solicitor. Not legal advice.

---

## 1. Parties, Background and Incorporation

**1.1** This Data Processing Agreement (this "**DPA**") is entered into between:

**(a)** **MY TRADE PORTAL LIMITED**, a private limited company registered in England and Wales with Companies House number [COMPANY_NUMBER], whose registered office is at [REGISTERED_ADDRESS], trading as "MyTradePortal" (the "**Provider**"); and

**(b)** the tradesperson or trade business (whether a sole trader or a limited company) that has subscribed to the Services under the Subscription Agreement (the "**Tradesperson**"),

each a "**Party**" and together the "**Parties**".

**1.2** **Background.** The Provider operates MyTradePortal, a business-to-business-to-consumer software-as-a-service platform for UK tradespeople (the "**Platform**"). Under the B2B SaaS Subscription Agreement between the Parties (the "**Subscription Agreement**"), the Provider supplies the Platform and related services (the "**Services**") to the Tradesperson. In the course of supplying the Services, the Provider processes personal data relating to the Tradesperson's own customers — typically homeowners (the "**Customers**") — on behalf of the Tradesperson.

**1.3** **Roles.** The Parties acknowledge and agree that, in respect of the personal data described in this DPA: (a) the Tradesperson is the **controller**; and (b) the Provider is the **processor**, in each case for the purposes of the UK GDPR and the Data Protection Act 2018.

**1.4** **Incorporation.** This DPA is incorporated into and forms part of the Subscription Agreement. In the event of any conflict or inconsistency between this DPA and the Subscription Agreement in relation to the processing of personal data, this DPA shall prevail. Capitalised terms not defined in this DPA have the meanings given to them in the Subscription Agreement.

---

## 2. Definitions

**2.1** In this DPA, unless the context otherwise requires:

- "**Customer Data**" means all data, including personal data, relating to Customers that is uploaded to, entered into, generated within, or otherwise processed through the Platform by or on behalf of the Tradesperson, including names, addresses, telephone numbers, email addresses, job notes, property and access notes, photographs, quotes, invoices, payment status, and message threads.

- "**Data Protection Laws**" means the UK GDPR, the Data Protection Act 2018, the Privacy and Electronic Communications Regulations 2003 ("**PECR**"), and all other applicable laws of the United Kingdom relating to privacy and the processing of personal data, in each case as amended, replaced or supplemented from time to time.

- "**IDTA**" means the UK's International Data Transfer Addendum to the European Commission's Standard Contractual Clauses for international data transfers, as issued by the Information Commissioner under section 119A of the Data Protection Act 2018 and in force from time to time, and references to the IDTA include, where applicable, the UK's International Data Transfer Agreement.

- "**Personal Data Breach**" means a breach of security leading to the accidental or unlawful destruction, loss, alteration, unauthorised disclosure of, or access to, personal data transmitted, stored or otherwise processed.

- "**Services**" means the Platform and the related services supplied by the Provider to the Tradesperson under the Subscription Agreement, including quoting (including optional AI-drafted guide-price quotes reviewed by the Tradesperson), scheduling and calendar, invoicing, automated reminder emails, customer relationship management, reviews, and hosting of the Customer web portal (through which Customers may view and accept quotes, make bookings, exchange messages and make card payments).

- "**Sub-processor**" means any third party engaged by the Provider to process personal data in connection with the Services.

- "**UK GDPR**" means Regulation (EU) 2016/679 of the European Parliament and of the Council of 27 April 2016 as it forms part of the law of England and Wales, Scotland and Northern Ireland by virtue of section 3 of the European Union (Withdrawal) Act 2018 and as amended by the Data Protection, Privacy and Electronic Communications (Amendments etc) (EU Exit) Regulations 2019.

**2.2** The terms "controller", "processor", "data subject", "personal data", "processing" (and cognate expressions) and "supervisory authority" have the meanings given to them in the UK GDPR.

---

## 3. Subject Matter, Duration, Nature and Purpose of Processing

**3.1** **Subject matter.** The subject matter of the processing is the provision of the Services to the Tradesperson via the Platform, involving the processing of Customer Data by the Provider on behalf of the Tradesperson.

**3.2** **Duration.** The processing shall continue for the term of the Subscription Agreement, and thereafter in accordance with clause 9 (Return and Deletion) of this DPA.

**3.3** **Nature and purpose of processing.** The Provider processes Customer Data solely to provide the Services, namely:

- (a) **Quoting** — creating, storing and managing quotes, including optional AI-drafted guide-price quotes generated from job descriptions supplied by the Tradesperson and in every case reviewed and approved by the Tradesperson before issue to a Customer;
- (b) **Scheduling and calendar** — managing appointments, job scheduling and availability;
- (c) **Invoicing** — creating, storing and managing invoices and recording payment status;
- (d) **Reminder dispatch** — sending automated quote and invoice reminder emails and related notifications in accordance with the Tradesperson's configured settings;
- (e) **CRM and reviews** — maintaining customer records and facilitating customer reviews;
- (f) **Portal hosting** — hosting the tenant-branded Customer web portal through which Customers view and accept or decline quotes, make and manage bookings, exchange messages with the Tradesperson, and make card payments; and
- (g) **AI draft generation** — transmitting job descriptions to a large language model provider via an OpenAI-compatible API for the sole purpose of generating draft guide-price line items, as further described in Schedule 1.

**3.4** **Categories of data subjects.** Homeowners and other end customers of the Tradesperson (Customers), including prospective customers who request or receive quotes.

**3.5** **Categories of personal data.** Identity and contact data (names, postal addresses, telephone numbers, email addresses); property and access notes; job descriptions and job notes; photographs of properties and works; quotes, invoices and line items; payment status and transaction metadata; and message threads between the Tradesperson and the Customer.

**3.6** **Payment card data.** Customer payment card data is collected and processed directly by Stripe (see Schedule 1) as payment processor and is never stored by, or pass through the systems of, the Provider in unprocessed form. The Provider processes only payment status and limited transaction metadata (for example last-four digits or payment references) necessary to display payment state to the Tradesperson.

**3.7** **Special category data.** The Services are not designed to process special category personal data, and the Tradesperson shall not upload special category data to the Platform except where strictly unavoidable (for example, incidental health-related access notes concerning a Customer's property), in which case the Tradesperson warrants it has a valid Article 9 UK GDPR condition for such processing.

---

## 4. Processor Obligations (Article 28(3) UK GDPR)

The Provider shall:

**4.1 Documented instructions (Art 28(3)(a)).** Process Customer Data only on the documented instructions of the Tradesperson, including with regard to transfers of personal data to a third country, unless required to do so by applicable law, in which case the Provider shall inform the Tradesperson of that legal requirement before processing, unless that law prohibits such information on important grounds of public interest. The Tradesperson's configuration and use of the Platform (including enabling AI-drafted quotes, reminder dispatch and the Customer portal) constitutes its documented instructions for the purposes of this clause. The Provider shall promptly inform the Tradesperson if, in its opinion, an instruction infringes Data Protection Laws.

**4.2 Confidentiality (Art 28(3)(b)).** Ensure that persons authorised to process Customer Data have committed themselves to confidentiality or are under an appropriate statutory obligation of confidentiality.

**4.3 Security (Art 28(3)(c) and Article 32).** Implement and maintain appropriate technical and organisational measures to ensure a level of security appropriate to the risk, including as a minimum the measures summarised in Schedule 2, which include encryption of personal data in transit and at rest, tenant isolation enforced by row-level security in the application database, role-based access controls, and audit logging.

**4.4 Sub-processors (Art 28(2) and 28(4)).**

- (a) The Tradesperson gives the Provider **general written authorisation** to engage the Sub-processors listed in Schedule 1, and to engage replacement or additional Sub-processors in accordance with this clause 4.4.
- (b) The Provider shall inform the Tradesperson in advance (by email or in-app notice) of any intended addition or replacement of a Sub-processor, giving the Tradesperson a reasonable period (being not less than 14 days) to object on reasonable data protection grounds. If the Tradesperson objects and the Parties cannot resolve the objection within 30 days, the Tradesperson may terminate the affected Services on written notice.
- (c) The Provider shall impose on each Sub-processor data protection obligations no less protective than those in this DPA, by way of a written contract.
- (d) The Provider remains fully liable to the Tradesperson for the performance of each Sub-processor's data protection obligations.

**4.5 Data subject rights assistance (Art 28(3)(e)).** Taking into account the nature of the processing, assist the Tradesperson by appropriate technical and organisational measures, insofar as this is possible, with the fulfilment of the Tradesperson's obligation to respond to requests from Customers exercising their rights under Chapter III of the UK GDPR (including access, rectification, erasure, restriction, portability and objection), including by making available the self-service export, editing and deletion functionality of the Platform.

**4.6 Compliance assistance (Art 28(3)(f)).** Taking into account the nature of the processing and the information available to the Provider, assist the Tradesperson in ensuring compliance with the obligations in Articles 32 to 36 UK GDPR, including security of processing, notification of Personal Data Breaches, data protection impact assessments ("**DPIAs**") and prior consultation with the Information Commissioner's Office ("**ICO**"), in each case to the extent the Tradesperson reasonably requires such assistance and cannot fulfil the obligation using the Platform's own functionality.

**4.7 Deletion or return (Art 28(3)(g)).** At the choice of the Tradesperson, delete or return all Customer Data to the Tradesperson at the end of the provision of the Services, and delete existing copies, in accordance with clause 9, unless applicable law requires storage of the personal data.

**4.8 Audits and information (Art 28(3)(h)).** Make available to the Tradesperson all information reasonably necessary to demonstrate compliance with this Article 28 obligation, and allow for and contribute to audits, including inspections, conducted by the Tradesperson or another auditor mandated by the Tradesperson, subject to clause 10. The Provider shall immediately inform the Tradesperson if, in its opinion, an instruction infringes the UK GDPR or other Data Protection Laws.

---

## 5. Controller Obligations and Warranties

The Tradesperson warrants, represents and undertakes that:

- **5.1 Lawful basis.** It has and will maintain a valid lawful basis under Article 6 UK GDPR (and, where clause 3.7 applies, Article 9 UK GDPR) for all processing of Customer Data carried out via the Platform.
- **5.2 Transparency.** It has provided, and will continue to provide, Customers with all transparency information required by Articles 13 and 14 UK GDPR, including disclosure that the Tradesperson uses MyTradePortal (and the Provider's Sub-processors) to process their personal data.
- **5.3 Instructions.** Its instructions to the Provider comply with Data Protection Laws, and it shall not instruct the Provider to process Customer Data in any manner that is unlawful.
- **5.4 PECR compliance.** Where it uses the Platform to send or instruct the sending of electronic communications to Customers (including reminder emails and SMS), it is responsible for ensuring such communications comply with PECR, including consent and soft opt-in requirements, and that the reminder and messaging settings it configures in the Platform are lawful.
- **5.5 Accuracy.** Customer Data uploaded to the Platform is accurate and, where necessary, kept up to date.
- **5.6 AI-drafted quotes.** Where it uses AI-drafted guide-price quotes, it reviews each draft before issuing it to a Customer and remains solely responsible for the content of quotes issued.

---

## 6. Personal Data Breach Notification

**6.1** The Provider shall notify the Tradesperson without undue delay, and in any event within **48 hours**, after becoming aware of a Personal Data Breach affecting Customer Data. This window is intended to give the Tradesperson sufficient time to assess and, where required, meet its own 72-hour notification obligation to the ICO under Article 33 UK GDPR.

**6.2** The notification shall, so far as the information is then available (and may be provided in phases), describe: (a) the nature of the Personal Data Breach, including, where possible, the categories and approximate number of data subjects and records concerned; (b) the name and contact details of the Provider's contact point; (c) the likely consequences of the breach; and (d) the measures taken or proposed to address the breach and mitigate its possible adverse effects.

**6.3** The Provider shall document all Personal Data Breaches, including the facts, effects and remedial action taken, and shall cooperate with the Tradesperson and take such reasonable commercial steps as are directed by the Tradesperson to assist in the investigation, mitigation and remediation of each Personal Data Breach.

**6.4** The Provider shall not notify any Customer or the ICO of a Personal Data Breach affecting Customer Data in the Provider's own capacity except as required by law or instructed by the Tradesperson.

---

## 7. International Transfers

**7.1** The Provider shall not transfer Customer Data outside the United Kingdom except as permitted by this clause 7 and Chapter V UK GDPR.

**7.2** The Parties acknowledge that certain Sub-processors listed in Schedule 1 are headquartered in, or process data in, the United States of America. In respect of such transfers, the Provider shall ensure that each transfer is made subject to an appropriate safeguard, being one or more of:

- (a) the **UK-US Data Bridge** (the UK extension to the EU-US Data Privacy Framework), where the relevant Sub-processor holds a current and valid certification covering the transfer;
- (b) the **IDTA** (the UK International Data Transfer Addendum to the EU Standard Contractual Clauses) executed between the Provider (or the relevant exporting entity) and the Sub-processor; or
- (c) any other transfer mechanism permitted under Chapter V UK GDPR, including a UK adequacy regulation in respect of the destination.

**7.3** Hosting of the primary application database in the Amsterdam (EU/EEA) region is a transfer covered by the UK's adequacy regulations in respect of the EEA.

**7.4** The Provider shall maintain and, on request, make available to the Tradesperson a record of the transfer mechanisms relied upon for each Sub-processor listed in Schedule 1.

---

## 8. Liability

**8.1** Nothing in this DPA limits or excludes either Party's liability where such limitation or exclusion is prohibited by law, including liability arising under Article 82 UK GDPR.

**8.2** Subject to clause 8.1, each Party's liability under or in connection with this DPA is subject to the limitations and exclusions of liability set out in the Subscription Agreement, and any liability cap in the Subscription Agreement applies to the aggregate of claims under the Subscription Agreement and this DPA, unless the Subscription Agreement expressly provides otherwise.

**8.3** As between the Parties, the Tradesperson is responsible for the lawfulness of its instructions and for its compliance with its obligations as controller, and the Provider is responsible for its compliance with its obligations as processor under this DPA and Article 28 UK GDPR.

---

## 9. Term, Termination, Return and Deletion

**9.1** **Term.** This DPA takes effect on the date the Tradesperson accepts the Subscription Agreement (or, for existing subscribers, the date this DPA is incorporated) and continues for so long as the Provider processes Customer Data on the Tradesperson's behalf.

**9.2** **Export window.** Upon termination or expiry of the Subscription Agreement for any reason, the Tradesperson shall have a period of **30 days** (the "**Export Window**") in which to export Customer Data from the Platform using the Platform's export functionality or by written request to the Provider.

**9.3** **Deletion.** Promptly following the expiry of the Export Window, the Provider shall delete all Customer Data from its production systems, and shall procure that its Sub-processors do likewise, except to the extent retention is required by applicable law (in which case the Provider shall continue to protect such data in accordance with this DPA and shall delete it as soon as the legal requirement lapses). Deletion from encrypted backups shall occur in the ordinary course of backup rotation.

**9.4** **Certification.** On written request, the Provider shall provide written confirmation that deletion has been completed in accordance with clause 9.3.

**9.5** **Survival.** Clauses 4.7, 6, 8, 9 and 10 survive termination or expiry of this DPA.

---

## 10. Audit and Inspection

**10.1** **Reports first.** Audit rights under clause 4.8 shall be satisfied in the first instance by the Provider making available relevant third-party reports, certifications, penetration test summaries, and written responses to reasonable security and compliance questionnaires.

**10.2** **On-site or deeper inspection.** Only where the information provided under clause 10.1 is insufficient to demonstrate compliance, and where reasonably necessary (including following a Personal Data Breach or at the reasoned request of the ICO), the Tradesperson may, on not less than 30 days' written notice and not more than once in any 12-month period (save following a Personal Data Breach), conduct or mandate an independent auditor to conduct an inspection of the Provider's relevant systems and records, subject to reasonable confidentiality, security and operational restrictions, at the Tradesperson's reasonable cost.

**10.3** The Tradesperson shall not exercise audit rights in a manner that unreasonably disrupts the Provider's business or compromises the data of other customers of the Provider.

---

## 11. General

**11.1** This DPA and any dispute or claim arising out of or in connection with it shall be governed by, and construed in accordance with, the law of **England and Wales**, and the Parties submit to the exclusive jurisdiction of the courts of England and Wales.

**11.2** Notices under this DPA shall be given in accordance with the Subscription Agreement; the Provider's contact address for data protection matters is hello@mytradeportal.co.uk.

**11.3** In the event of changes to Data Protection Laws that require amendment of this DPA, the Provider may update this DPA on reasonable written notice, and the updated version shall apply to the processing from the date stated in the notice.

---

## Schedule 1 — Approved Sub-processors

| Entity | Function | Location / region | Transfer mechanism |
|---|---|---|---|
| Apple / App Store | In-app Subscription billing for Tradesperson accounts; processes Apple Account, purchase and payment data as an independent controller under Apple's terms | Global processing under Apple's terms | Apple's applicable terms and transfer safeguards — [SOLICITOR TO CONFIRM: exact Apple contracting entity and transfer wording] |
| Paddle (Merchant of Record) | Web Subscription billing for Tradesperson accounts; processes Tradesperson billing data | US-headquartered; global processing | UK-US Data Bridge and/or IDTA — [SOLICITOR TO CONFIRM: exact Paddle contracting entity and mechanism] |
| Stripe Payments UK Ltd / Stripe Connect | Customer card payments to Tradesperson; payment card data processed directly by Stripe, never stored by the Provider | UK/EU with US-headquartered parent | UK-US Data Bridge and/or IDTA |
| Telnyx | SMS delivery (reminders and notifications) | US-headquartered | UK-US Data Bridge and/or IDTA — [SOLICITOR TO CONFIRM] |
| Resend | Transactional email delivery (reminders, notifications) | US-headquartered | UK-US Data Bridge and/or IDTA — [SOLICITOR TO CONFIRM] |
| Railway | Cloud hosting and managed database (primary region: Amsterdam, EU/EEA) | EU/EEA (Amsterdam); US-headquartered provider | UK adequacy regulations (EEA hosting); IDTA for any US support access |
| LLM provider (Kimi/Moonshot via OpenAI-compatible API) | AI-drafted guide-price quote generation from job descriptions; drafts reviewed by the Tradesperson before issue | [SOLICITOR TO CONFIRM: exact LLM sub-processor entity and transfer mechanism] | [SOLICITOR TO CONFIRM: exact LLM sub-processor entity and transfer mechanism] |

*Notes for the solicitor: (1) confirm whether the LLM provider receives personal data or only pseudonymised/redacted job descriptions, as this affects whether it is a sub-processor at all; (2) confirm each entity's current UK-US Data Bridge certification status and, where not certified, that an IDTA is in place; (3) confirm that Apple and Paddle are correctly characterised as independent controllers for their own App Store and web billing purposes, with corresponding controller-to-controller wording rather than sub-processor treatment.*

---

## Schedule 2 — Technical and Organisational Measures (Summary)

The Provider implements and maintains, as a minimum, the following technical and organisational measures, taking into account the state of the art, the costs of implementation and the nature, scope, context and purposes of processing:

**1. Encryption**
- Encryption of personal data in transit using TLS 1.2 or higher on all public endpoints.
- Encryption of personal data at rest, including application databases, object storage (photos and documents) and backups.

**2. Tenant isolation and access control**
- Multi-tenant data isolation enforced by row-level security policies in the application database, so that Customer Data of one Tradesperson is not accessible to another tenant.
- Role-based access control within each tenant account.
- Bearer-token authentication for API access; secure credential storage (keychain/secure storage on mobile; cookie-based sessions on web).
- Principle of least privilege for Provider personnel; access to production systems restricted to named, authorised individuals subject to confidentiality obligations.

**3. Logging and monitoring**
- Audit logging of security-relevant events, including authentication events and administrative actions.
- Application and infrastructure logging to support detection and investigation of Personal Data Breaches.

**4. Resilience and availability**
- Regular encrypted backups with defined rotation, hosted in the EU/EEA region.
- Infrastructure hosted with a reputable cloud provider (see Schedule 1) with documented availability and recovery measures.

**5. Software security**
- Dependency vulnerability auditing of application codebases.
- Security testing harness covering multi-tenancy isolation and OWASP risks against the API.
- Secure development practices, including separation of development and production environments.

**6. Organisational measures**
- Confidentiality undertakings for all personnel and contractors with access to Customer Data.
- A documented Personal Data Breach response procedure supporting the 48-hour notification commitment in clause 6.
- Sub-processor due diligence and contractual flow-down of data protection obligations in accordance with clause 4.4.

[SOLICITOR TO CONFIRM: whether certifications (e.g. Cyber Essentials, ISO 27001) should be committed to by name, and whether SOC2-type reporting commitments should be added to Schedule 2 once obtained.]
