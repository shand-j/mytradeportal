@platform @p0 @launch
Feature: Offline mode for field work
  The launch slice keeps recent job information available on-site and preserves
  job edits until connectivity returns. AI generation, payments, uploads and
  account/security changes still require a connection.

  Scenario: Recent jobs are available without connectivity
    Given a tradesperson has previously loaded their jobs while signed in
    When the device loses network connectivity
    Then the tradesperson can open the jobs list and recent job details from the cached tenant data
    And the app identifies the data as offline rather than presenting it as freshly synchronised

  Scenario: Job edits queue and synchronise after reconnection
    Given a tradesperson is viewing a cached job without network connectivity
    When they edit job notes, measurements, assignment or schedule
    Then the edit is stored locally with a visible pending-sync state
    And the app retries it in order when connectivity returns
    And a rejected edit remains visible for retry instead of disappearing

  Scenario: Offline data remains tenant and session scoped
    Given cached jobs or queued edits exist for one tenant and signed-in user
    When the user signs out or signs into another account
    Then that account cannot read or submit the previous account's cached data or queued edits
