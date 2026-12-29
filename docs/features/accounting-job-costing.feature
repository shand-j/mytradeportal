@platform @p0 @accounting
Feature: Idempotent accounting sync and live job margins
  Issue #24 owns the Xero-first launch scope. QuickBooks and Sage adopt the
  same provider contract after the Xero acceptance gates pass.

  Scenario: Retry an ambiguous Xero mutation without duplication
    Given a tenant invoice has a persisted Xero idempotency key and payload hash
    When the same mutation is retried after a timeout
    Then Xero receives the same key and payload during its validity window
    And the local and remote mapping remains singular

  Scenario: Import a Xero change without an echo loop
    Given a mapped Xero invoice changed remotely while its local record stayed unchanged
    When two-way sync runs
    Then the remote financial values are applied locally
    And the resulting local change is not pushed back unnecessarily

  Scenario: Surface concurrent local and remote edits
    Given both sides of a mapped record changed since the last successful sync
    When two-way sync runs
    Then the mapping is marked as a conflict
    And staff can explicitly choose the local or remote version

  Scenario: Accept only authentic replay-safe Xero webhooks
    Given a configured Xero webhook signing key
    When Xero delivers a correctly signed event more than once
    Then each external event is processed at most once
    And an incorrectly signed request is rejected with 401

  Scenario: Calculate live job margin from wholesaler invoices
    Given a job with an accepted quote or issued invoice and itemised supplier bills
    When staff view the job or margin report
    Then ex-VAT revenue, supplier cost, GBP margin and margin percent are shown
    And voided documents are excluded

  Scenario: Filter and export job margins
    Given jobs with different statuses, dates and margins
    When staff filter the report by status and date range or request CSV
    Then only matching jobs and their aggregate totals are returned
