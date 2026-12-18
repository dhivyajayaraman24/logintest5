Feature: FEAT-001 Company SSO Login Page
  Company users sign in through hosted company SSO and the application handles
  completion, denial, retry, and dependency failure outcomes without collecting
  local credentials.

  @FEAT-001 @FAC-001
  Scenario: Login offers only company SSO and starts hosted sign-in
    Given a visitor has no application session
    When the visitor opens the login page
    Then the page offers Sign in with company SSO as the only sign-in method
    And the page shows no username, password, or local credential entry fields
    When the visitor chooses Sign in with company SSO
    Then hosted company sign-in opens for a new sign-in attempt

  @FEAT-001 @FAC-002
  Scenario: Assigned employee reaches the shared Home
    Given an assigned employee has no application session
    When the employee completes hosted company sign-in
    Then the employee reaches Home
    And Home is the shared destination for signed-in company users

  @FEAT-001 @FAC-002
  Scenario: Assigned administrator reaches the same shared Home
    Given an assigned administrator has no application session
    When the administrator completes hosted company sign-in
    Then the administrator reaches Home
    And Home is the same destination used by the assigned employee

  @FEAT-001 @FAC-003
  Scenario: Returned cancellation explains the incomplete sign-in and allows retry
    Given a visitor has no application session
    When hosted company sign-in returns a cancellation
    Then the login page explains that sign-in did not complete
    And Home does not open
    And Retry sign-in is available
    When the visitor chooses Retry sign-in
    Then a fresh hosted sign-in attempt starts
    When an assigned employee completes the fresh hosted sign-in attempt
    Then the employee reaches Home

  @FEAT-001 @FAC-003
  Scenario: Provider failure explains the incomplete sign-in and allows retry
    Given a visitor has no application session
    When hosted company sign-in returns a provider failure
    Then the login page explains that sign-in did not complete
    And Home does not open
    And Retry sign-in is available
    When the visitor chooses Retry sign-in
    Then a fresh hosted sign-in attempt starts
    When an assigned administrator completes the fresh hosted sign-in attempt
    Then the administrator reaches Home

  @FEAT-001 @FAC-004
  Scenario: Unassigned company account is denied and a different assigned account succeeds
    Given an unassigned company account has no application session
    When the unassigned company account completes hosted company sign-in
    Then Access denied is shown instead of Home
    And Try a different account is available
    When the user chooses Try a different account
    Then hosted account selection or entry opens
    When an assigned employee completes hosted company sign-in
    Then the employee reaches Home
    And Home is the shared destination for signed-in company users

  @FEAT-001 @FAC-005
  Scenario: Direct Home access before login does not return protected content
    Given a visitor has no application session
    When the visitor opens Home directly
    Then protected Home content is not returned
    And the visitor is sent to the login page
    When the visitor requests protected Home data
    Then protected data is not returned
    And the request is rejected as unauthenticated

  @FEAT-001 @FAC-005
  Scenario: Direct Home access after denial still does not return protected content
    Given an unassigned company account was denied access
    When the denied user opens Home directly
    Then protected Home content is not returned
    And the denied user remains outside the application session
    When the denied user requests protected Home data
    Then protected data is not returned
    And the request is rejected as unauthenticated

  @FEAT-001 @FAC-006
  Scenario: Provider outage preserves existing sessions and new sign-in can retry
    Given an assigned employee has a verifiable application session
    And only hosted company sign-in is unavailable
    When the employee opens Home
    Then Home opens with protected content
    When a new visitor starts company SSO sign-in
    Then the login page explains that sign-in did not complete
    And Retry sign-in is available

  @FEAT-001 @FAC-006
  Scenario: Session store outage blocks new and protected access until restoration
    Given the session store is unavailable
    When a new visitor starts company SSO sign-in
    Then the login page explains that sign-in did not complete
    And Retry sign-in is available
    When the visitor requests protected Home data
    Then protected data is not returned
    And the request reports that the service is unavailable
    And sign-in is not restarted automatically
    When the session store is restored
    And an assigned administrator completes a fresh hosted sign-in attempt
    Then the administrator reaches Home
