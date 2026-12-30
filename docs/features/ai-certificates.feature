@tradie @p0
Feature: AI-assisted Amendment 4 EICR drafts and C1/C2 remedial quotes
  A competent electrician dictates inspection findings (and optionally attaches
  a consumer-unit photo) against a completed job. The AI drafts a structured
  BS 7671:2018+A4:2026 EICR with explicit gaps and source evidence, creates a
  linked draft remedial quote for every C1/C2 observation, and lets the
  electrician review, edit, retry and issue a tenant-branded A4 report. AI
  assistance is exactly that — it never establishes compliance, invents test
  measurements, auto-issues the report or auto-sends the remedial quote.

  Spec: issue #49. Screens: mobile/src/screens/trade/CertificateIntakeScreen,
  CertificateReviewScreen, JobDetailScreen. Endpoints: POST /certificates/draft,
  PATCH /certificates/{id}, POST /certificates/{id}/remedial-quote,
  POST /certificates/{id}/issue, GET /certificates/{id}/pdf.

  Background:
    Given an onboarded Pro or Team-tier tradesperson with a completed job

  @automated-integration
  Scenario: Draft an EICR from dictated findings
    When the tradesperson dictates inspection findings and taps generate
    Then POST /certificates/draft returns a draft EICR with status "draft"
    And the payload records the source transcript in ai_metadata.source_transcript
    And unknown measurements, dates and qualification references are empty or null
    And overall_assessment starts as "needs_review" unless C1/C2 observations
      force "unsatisfactory"

  @automated-integration
  Scenario: Attach a consumer-unit photo for observation context
    Given a photo has been uploaded against the job
    When the tradesperson selects it before generating the EICR
    Then the photo is captioned server-side and the observations are stored in
      ai_metadata.photo_observations
    And the draft observations must not contradict the confirmed photo facts

  @automated-integration
  Scenario: Auto-create a draft remedial quote for C1/C2 observations
    Given an EICR draft contains C1 or C2 observations
    When the draft is saved
    Then a draft quote is created with at least one line per C1/C2 observation
    And the quote status is "draft" and it is not sent
    And the quote links back to the certificate via extra_data.certificate_id

  @automated-integration
  Scenario: Retry remedial-quote generation after a failure
    Given an EICR draft has a remedial_quote_error and no remedial_quote_id
    When the tradesperson taps retry
    Then POST /certificates/{id}/remedial-quote creates the linked quote without
      duplicates

  @automated-integration
  Scenario: Manual review and edit before issue
    Given an EICR draft with missing or uncertain fields
    When the tradesperson completes the inspection date, client details,
      extent, limitations, supply details, at least one circuit and the overall
      assessment
    Then PATCH /certificates/{id} persists the payload
    And a remedial quote is created or updated for any C1/C2 observations
    And issued certificates are rejected from further edits

  @automated-integration
  Scenario: Issue requires competent-person attestation
    Given a complete EICR draft with C1/C2 observations and a linked remedial quote
    When the tradesperson enters their name and signs the attestation
    Then POST /certificates/{id}/issue returns status "issued"
    And certificate_number starts with "EICR-"
    And the record becomes immutable
    And the linked remedial quote remains a draft

  @automated-integration
  Scenario: Preview the tenant-branded A4 report
    Given an EICR draft or issued certificate
    When the tradesperson requests GET /certificates/{id}/pdf
    Then a branded A4 PDF is returned
    And it contains the installation details, extent, limitations, circuit
      schedule, observations, remedial actions and signature record
    And drafts are clearly marked "competent-person review required"

  @automated-integration
  Scenario: Enforce tenant isolation
    Given a certificate exists in one tenant
    When another authenticated tenant requests the same certificate
    Then the response is 404

  @automated-integration
  Scenario: Pro/Team tier enforcement
    Given a sole-trader tenant
    When the tradesperson attempts to create a certificate
    Then the response is 403 with feature "certificates" and an upgrade hint
