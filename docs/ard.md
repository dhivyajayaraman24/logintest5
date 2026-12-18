# Architecture Requirements Document (ARD)

## Document Metadata

- **Product/Application:** New internal application (name TBD; ARC-OQ-007)
- **Document ID:** ARD-LOGIN
- **Version:** TBD (ARC-OQ-007)
- **Status:** Draft
- **Architecture Owner:** TBD (ARC-OQ-007)
- **Contributors:** TBD (ARC-OQ-007)
- **Last Updated:** TBD (ARC-OQ-007)
- **Reference PRD:** `PRD.md` (PRD-LOGIN)

---

## 1. Architecture Summary

The small business’s new internal application uses one React login page and the existing company identity provider’s hosted OpenID Connect (OIDC) flow. FastAPI handles the callback, validates the result for an assignment-restricted OIDC client, and creates an application session in managed Redis. React and FastAPI run behind one HTTPS origin. Assigned employees and administrators reach the same protected home page. Incomplete sign-in and confirmed assignment denial return users to distinct, accessible recovery states on the login page.

One feature specification, `specs/FEAT-001-company-sso-login-page.spec.md`, covers the integration and login experience. Release to all assigned employees and administrators is gated on the agreed checks. Company IT has not yet verified that the provider can communicate assignment denial to FastAPI and let users choose another account; both behaviors must be demonstrated before launch.

## 2. Architecture Drivers

- PRD-FR-001 — Start company sign-in on the existing provider’s hosted page without collecting credentials in the application.
- PRD-FR-002 — Admit only assigned accounts and send both roles to the same protected home page.
- PRD-FR-003 — Explain incomplete sign-in and let users start a fresh attempt.
- PRD-FR-004 — Explain confirmed assignment denial and let users try a different company account.
- PRD-NFR-001 — Support keyboard navigation and activation, visible focus, and screen-reader access to controls and status messages.
- CON-001 — Reuse the existing company sign-in service and hosted page.
- CON-002 — Deliver one feature specification and pass the agreed sign-in checks before launch.

## 3. Architecture Principles

1. Keep credential entry and application assignment with Company IT’s existing identity provider.
2. Keep application access decisions server-side; deny access when the session cannot be verified without making valid sessions depend on live provider availability.
3. Reuse established repository and platform patterns where appropriate.
4. Keep presentation, orchestration, domain, integration, and persistence concerns separated.

## 4. System Context

### 4.1 Actors

- **Assigned employee and assigned administrator** — Sign in through the company provider and reach the same application home page.
- **Unassigned company account holder** — Receives no application access and can try a different account after confirmed assignment denial.
- **Company IT** — Owns the provider registration, assignment restrictions, account assignments, and provider audit records.
- **Application team** — Owns the React and FastAPI integration, application sessions, release verification, and operational response.

### 4.2 External Systems

| ID | System | Purpose | Interface | Owner |
|---|---|---|---|---|
| EXT-001 | Existing company identity provider | Hosted company sign-in and assignment enforcement for this application | OIDC browser redirects and HTTPS back-channel requests | Company IT |
| EXT-002 | Managed Redis-compatible store | Expiring application sessions and temporary sign-in transactions | Redis-compatible protocol over TLS | Application team for configuration (assumption); managed service operator for service operation (assumption) |
| EXT-003 | Managed application platform | Serves React and routes requests to FastAPI behind one HTTPS origin | HTTPS ingress and platform configuration interface | Application team for deployment (assumption); platform selection TBD (ARC-OQ-004) |
| EXT-004 | Restricted company logging and monitoring | Receives sanitized events and metrics; supports the sign-in dashboard and dependency alerts | Platform-supported ingestion; exact interface TBD (ARC-OQ-005) | Application team for login instrumentation and alerts (assumption); logging service owner TBD (ARC-OQ-005) |

## 5. Technology Stack

| Layer | Technology | Version/Constraint | Rationale |
|---|---|---|---|
| Frontend | React | Use the repository-supported React stack | Standard frontend technology stack for generated applications. |
| Backend | FastAPI | Use the repository-supported FastAPI stack | Standard backend API technology stack for generated applications. |
| Data | Managed Redis-compatible store | Expiring records; service and supported version TBD (ARC-OQ-004) | Keeps temporary sign-in state and sessions server-side across application instances. |
| Hosting | Managed application platform | One HTTPS origin per hosted environment; platform and runtime configuration TBD (ARC-OQ-004) | Keeps the browser-facing login and application on one origin while using managed hosting. |

## 6. Logical Architecture

### 6.1 Components

#### COMP-001 — React Login Page

- **Responsibility:** Render one login page with a company SSO action and accessible recovery states. Do not collect credentials.
- **Inputs:** Application-controlled login outcome and user activation of sign-in, retry, or different-account controls.
- **Outputs:** Same-origin navigation to FastAPI sign-in initiation; visible and screen-reader-accessible feedback.
- **Dependencies:** COMP-002 and EXT-003.
- **Repository Area:** TBD (ARC-OQ-004).

#### COMP-002 — FastAPI OIDC Orchestrator

- **Responsibility:** Start hosted sign-in, manage the sign-in transaction, validate the callback and token, interpret trusted provider outcomes, and request session creation only on validated success.
- **Inputs:** Same-origin initiation request, OIDC callback, provider configuration, and sign-in transaction state.
- **Outputs:** Provider redirect, application-controlled login outcome, or session cookie and redirect to the shared home.
- **Dependencies:** EXT-001, COMP-003, EXT-003, and EXT-004.
- **Repository Area:** TBD (ARC-OQ-004).

#### COMP-003 — FastAPI Session and Access Guard

- **Responsibility:** Create and verify opaque sessions, apply idle and absolute expiry, and enforce access at the server boundary for the protected home and its protected data.
- **Inputs:** Validated sign-in result from COMP-002 or opaque session ID from an incoming request.
- **Outputs:** Session creation result, verified application identity, or an unauthenticated or unavailable result without protected content.
- **Dependencies:** EXT-002 and EXT-004.
- **Repository Area:** TBD (ARC-OQ-004).

### 6.2 Data Flow

1. A user activates company sign-in in React. FastAPI creates a short-lived Redis transaction, binds it to the initiating browser, and redirects the browser to the hosted OIDC flow.
2. The provider handles credentials and enforces application assignment. On return, FastAPI checks the browser binding, validates and consumes the transaction, and processes the provider result. On success it exchanges the authorization code server-side and validates the ID token for the configured assignment-restricted client.
3. After validated success, FastAPI creates an expiring Redis session, sets an opaque session cookie, and redirects either role to the same home. The server verifies the session before serving protected content; a React route guard alone is not sufficient.
4. Cancellation or provider sign-in failure that returns to the application leads to an incomplete-sign-in message and a fresh retry. A trusted, distinct assignment-denial outcome leads to an access-denied message and a provider-supported different-account flow. A generic or unverifiable error is not treated as proof of assignment denial. Neither failure path creates a session.
5. FastAPI sends sanitized outcomes, operational failures, and timing data to restricted company logging and monitoring. Company IT retains provider-side records separately.

## 7. Architecture Decisions

### ARD-DEC-001 — Hosted OIDC and Provider-Enforced Assignment

- **Status:** Accepted
- **Related Requirements:** PRD-FR-001, PRD-FR-002, PRD-FR-003, PRD-FR-004

**Decision**

Use the existing hosted company OIDC flow with a FastAPI callback. Company IT configures and verifies the client’s assignment restriction; only a validated sign-in for that client establishes eligibility. Use one home destination and distinguish incomplete sign-in from confirmed denial. Verify the provider’s denial and different-account behavior in staging (ARC-OQ-001).

**Rationale**

Company IT remains the source of application assignments; the application does not need a parallel access list, an assignment claim, or a separate assignment API call on sign-in.

**Consequences**

- The assignment restriction is a security prerequisite in each hosted environment. Successful authentication against an unrestricted client is not acceptable evidence of eligibility.
- An account switch must let the user choose or enter another company account instead of silently reusing the denied one.

**Alternatives Considered**

- SAML and a managed identity gateway were not selected; the agreed integration is hosted OIDC. Assignment claims and API lookups were not selected because client-level enforcement is the agreed evidence.

### ARD-DEC-002 — Server-Side Sessions and Dependency Failure Behavior

- **Status:** Accepted
- **Related Requirements:** PRD-FR-002, PRD-FR-003

**Decision**

Store temporary sign-in state and application sessions as expiring Redis records. Keep only opaque identifiers in application cookies. Apply company idle and absolute session limits. If FastAPI cannot verify an application session, do not grant access. If only the provider is unavailable, continue serving independently verifiable sessions and show retry guidance for failed new sign-ins where the application controls the response.

**Rationale**

Server-side expiry and verification keep application authorization independent of browser-held identity tokens and let valid sessions survive a provider-only outage.

**Consequences**

- Redis is required for session verification and new sign-in transactions. A Redis failure must not result in a redirect loop or protected response.
- Application access after a provider assignment change depends on the agreed session lifecycle; confirm any earlier revocation requirement with Company IT (ARC-OQ-002).

**Alternatives Considered**

- A relational database and encrypted browser-side state were not selected; managed Redis with opaque browser identifiers is the agreed model. Denying all sessions during a provider-only outage was rejected.

### ARD-DEC-003 — Managed, Same-Origin Deployment and Rollback

- **Status:** Accepted
- **Related Requirements:** PRD-FR-001, PRD-FR-002

**Decision**

Run React and FastAPI on a managed platform behind one HTTPS origin per hosted environment. Use local development, dedicated staging, and production, with separate staging and production OIDC registrations. Prefer repository infrastructure as code; otherwise use the platform’s declarative configuration. Roll back to the last known-good application version; preserve compatible sessions, or require sign-in again if compatibility cannot be guaranteed.

**Rationale**

A single origin simplifies browser navigation and session handling. Separate hosted registrations allow verification without sharing production credentials or callback configuration.

**Consequences**

- Configuration must keep environment registrations, secrets, and session data isolated. Verify rollback behavior against the session format before release.

**Alternatives Considered**

- Separate browser origins, manual-only infrastructure setup, and invalidating every session on every rollback were not selected.

### ARD-DEC-004 — Restricted Observability and Verification Gates

- **Status:** Accepted
- **Related Requirements:** PRD-FR-001, PRD-FR-002, PRD-FR-003, PRD-FR-004, PRD-NFR-001

**Decision**

Use restricted company logging, sanitized FastAPI events, correlation IDs, an outcomes and latency dashboard, and alerts for sustained provider or Redis failures. Do not add distributed tracing at launch. Require the agreed engineering, end-to-end, and outage checks before release. Use staging measurements to establish numerical availability and response-time targets separately.

**Rationale**

Launch verification focuses on demonstrable access, recovery, and outage behavior rather than numerical targets without a baseline.

**Consequences**

- The application team needs dashboard and alert verification in staging. Alert thresholds and numerical service targets remain open (ARC-OQ-005 and ARC-OQ-006).

**Alternatives Considered**

- Platform-default health alerts alone do not provide sign-in-specific visibility. Distributed tracing and preset numerical service targets were not selected for this release.

## 8. API and Integration Architecture

The operations below define logical contracts. Exact application paths and provider callback settings are TBD (ARC-OQ-004 and ARC-OQ-001).

### ARD-API-001 — Start Hosted Company Sign-In

- **Type:** REST (browser redirect)
- **Operation/Topic:** Same-origin sign-in initiation endpoint; exact method and path TBD (ARC-OQ-004).
- **Provider:** COMP-002.
- **Consumers:** COMP-001 via browser navigation.
- **Authentication:** No existing application session required; FastAPI binds the new transaction to the browser.
- **Versioning:** Application-private contract; deploy React and FastAPI changes compatibly.

**Request/Input Contract**

An application-defined intent to start sign-in, retry, or choose another account. No credentials, arbitrary provider URL, or arbitrary post-login destination are accepted. A different-account attempt requests the verified provider-supported account selection behavior.

**Response/Output Contract**

Redirect to the configured provider with authorization code flow parameters and transaction binding. Each initiation creates a fresh transaction.

**Error Handling**

If initiation fails, return to the login page with safe retry guidance where the application can respond. Do not proceed without a persisted transaction. A retry creates a new transaction rather than reusing one.

### ARD-API-002 — OIDC Callback and Token Exchange

- **Type:** REST (OIDC over HTTPS)
- **Operation/Topic:** Registered browser callback and provider token endpoint; exact paths and response mode TBD (ARC-OQ-001 and ARC-OQ-004).
- **Provider:** COMP-002 for the callback; EXT-001 for the token endpoint.
- **Consumers:** Browser returning from EXT-001; COMP-002 for the back-channel exchange.
- **Authentication:** Browser-bound, single-use OIDC transaction; registered confidential client authentication at the provider token endpoint.
- **Versioning:** OIDC protocol and provider registration contract. Verify provider-specific outcome mappings in staging.

**Request/Input Contract**

Callback carries an authorization code or provider error plus transaction state as defined by the registered flow. FastAPI exchanges a valid code with the provider using the registered redirect URI and the transaction’s PKCE verifier.

**Response/Output Contract**

Validated success creates a server-side session and redirects to the shared home. A confirmed assignment denial maps to the application’s access-denied state. Cancellation or other provider sign-in failure maps to incomplete sign-in when the application receives and can process the outcome.

**Error Handling**

Invalid, expired, or already consumed transactions do not create sessions. Do not automatically replay a callback or retry a consumed authorization code; offer a fresh attempt. Do not display raw provider errors or infer assignment denial from an ambiguous result.

### ARD-API-003 — Protected Home and Data Access

- **Type:** REST (same-origin application routes)
- **Operation/Topic:** `GET` shared home and requests for its protected data; exact paths TBD (ARC-OQ-004).
- **Provider:** COMP-003 at the FastAPI access boundary.
- **Consumers:** Browser and the application frontend.
- **Authentication:** Opaque application session cookie verified against Redis, including both expiry limits.
- **Versioning:** Application-private contract; preserve compatible access and session behavior across rollback.

**Request/Input Contract**

In-scope protected requests carry the application session cookie; no browser-supplied role or identity assertion is trusted.

**Response/Output Contract**

A verified session permits the shared home and its protected data, subject to existing application permissions. No role-specific redirect is introduced.

**Error Handling**

Missing or expired sessions receive the application’s unauthenticated response. If verification is unavailable, return an unavailable response without protected content. Do not repeatedly restart sign-in as a substitute for verifying a session.

## 9. Data Architecture

### DATA-001 — Company Identity and Application Assignment

- **Purpose:** Determine eligibility to enter the application.
- **System of Record:** EXT-001, managed by Company IT.
- **Classification:** Confidential (assumption; ARC-OQ-003).
- **Retention:** Provider-managed under company policy; exact schedule TBD (ARC-OQ-003). Do not create a local assignment directory.
- **Key Relationships:** Validated issuer and subject identify the account associated with DATA-003; eligibility comes from the assignment-restricted client.

### DATA-002 — Temporary OIDC Transaction

- **Purpose:** Bind the callback to the initiating browser and protect a fresh sign-in attempt. Holds only the necessary transaction material, including state, nonce, and PKCE verifier.
- **System of Record:** EXT-002.
- **Classification:** Restricted (assumption; ARC-OQ-003).
- **Retention:** Consume once on a valid return; otherwise expire after a short configured interval, with the exact interval TBD (ARC-OQ-002).
- **Key Relationships:** A validated transaction can result in creation of DATA-003. It confers no application access on its own.

### DATA-003 — Application Session

- **Purpose:** Represent authenticated application access and enforce idle and absolute expiry without querying EXT-001 on each request.
- **System of Record:** EXT-002.
- **Classification:** Restricted (assumption; ARC-OQ-003).
- **Retention:** Company idle and absolute session limits; exact values TBD (ARC-OQ-002). Idle renewal must not extend the absolute deadline.
- **Key Relationships:** An opaque browser identifier references the server-side session, which retains the minimum validated identity and lifecycle data needed for access. Provider tokens are not session records.

### DATA-004 — Sign-In Audit and Operational Events

- **Purpose:** Diagnose sign-in outcomes and dependency failures without logging credential or transaction material.
- **System of Record:** EXT-004 for application events; EXT-001 for provider records.
- **Classification:** Internal, with restricted access (assumption; ARC-OQ-003).
- **Retention:** Company retention policy; exact schedules TBD (ARC-OQ-003).
- **Key Relationships:** Correlation IDs link application events for a request or sign-in attempt without using an account or session identifier as the correlation key.

### Data Migration

- **Required:** No (assumption, consistent with ASM-001).
- **Approach:** No login-account migration is planned. Company IT manages application assignments in the existing provider.

## 10. Security Architecture

### ARD-SEC-001 — Verified Identity and Assignment Boundary

- **Related Requirements:** PRD-FR-001, PRD-FR-002, PRD-FR-003, PRD-FR-004

The implementation must:

- Use authorization code flow with PKCE and validate browser binding, state, and nonce. Validate ID token signature, issuer, audience, and validity before trusting the identity. Use only the configured provider and exact registered redirect URIs.
- Admit a user only after validated sign-in for the confirmed assignment-restricted client and successful server-side session creation. Enforce session checks on protected routes and data, including direct requests.
- Use an opaque, newly issued session ID with a `Secure`, `HttpOnly` cookie. Select the `SameSite` setting to match the verified callback mode and avoid widening cookie scope beyond the application’s needs.

The implementation must not:

- Collect company credentials locally, expose provider tokens to React, or use callback query parameters, frontend route state, or browser-supplied identity as authorization evidence.
- Create a session after failed or unverifiable sign-in, grant access when session verification fails, or let a request specify an arbitrary redirect destination.

### ARD-SEC-002 — Protect Authentication Data and Release Artifacts

- **Related Requirements:** PRD-FR-001, PRD-FR-002

The implementation must:

- Keep provider and store secrets in approved secret storage outside the repository, restrict access, and separate hosted environments. Encrypt authentication data in transit and persisted session, transaction, and audit data at rest.
- Send sanitized application events to restricted company logging. Company IT keeps provider records under company retention policy. Require dependency scanning and an SBOM as release evidence.

The implementation must not:

- Write credentials, tokens, authorization codes, raw callback URLs or provider errors, session identifiers, or OIDC transaction secrets to logs. Do not emit account identifiers as metric labels.
- Release with High or Critical dependency findings or without an SBOM.

### Security Controls

- **Authentication:** Hosted OIDC with server-side token exchange and validation under ARD-SEC-001.
- **Authorization:** Company IT enforces assignment at the provider; FastAPI enforces a valid application session at the application boundary. Role permissions within the application are unchanged.
- **Secrets Management:** Managed secret storage, limited access, and isolated credentials per hosted environment; exact service and setup TBD (ARC-OQ-004).
- **Encryption:** HTTPS for browser and OIDC traffic, TLS for Redis and log transport, and managed encryption at rest for persisted authentication state and audit records.
- **Audit Logging:** FastAPI records sanitized outcomes and operational failures; Company IT manages provider records. See Section 12 and DATA-004.
- **Dependency/CVE Scanning:** Scan frontend and backend dependencies; High and Critical findings block release.
- **SBOM:** Required for the release, covering frontend and backend dependencies.

## 11. Reliability, Performance, and Scalability

### ARD-OPS-001 — Launch Acceptance

- **Target:** All agreed sign-in checks pass before launch, including assigned employee and administrator access, unassigned-account denial, both recovery paths, and the specified accessibility checks. There is no prior application baseline (KPI-001).
- **Validation Method:** In staging, run and record the acceptance checks using assigned employee and administrator accounts and an unassigned company account. Exercise keyboard-only and screen-reader use on the application login page.

### ARD-OPS-002 — Dependency Outage Behavior

- **Target:** All agreed outage checks pass. A provider-only outage preserves verifiable sessions and provides retry guidance on new sign-in failures the application handles. If session verification is unavailable, no protected content is served.
- **Validation Method:** In staging, independently simulate provider and Redis unavailability. Verify a valid existing session, fresh sign-in, and direct protected requests as applicable; verify recovery after service restoration. Do not assume the application can replace an error page on the provider’s origin (ARC-OQ-001).

### ARD-OPS-003 — Performance and Scaling Baseline

- **Target:** Capture staging measurements for sign-in initiation, callback processing, session verification, and end-to-end sign-in, distinguishing provider and human interaction time from application processing. Numerical response-time, availability, and capacity targets are not launch gates and remain TBD (ARC-OQ-006).
- **Validation Method:** Run representative staging sign-ins, record timings and outcomes, and verify that a sign-in can start on one FastAPI instance and finish on another where multiple instances are available. Use the results to set numerical targets separately.

## 12. Observability

- **Logging:** FastAPI records sanitized sign-in outcomes and operational failures in restricted company logging. Use correlation IDs for investigation; do not use raw provider errors as outcome labels.
- **Metrics:** Dashboard shows counts and latency for sign-in outcomes and surfaces provider and Redis failures separately. Distinguish success, incomplete sign-in, and confirmed denial where the provider supplies trustworthy evidence.
- **Tracing:** Use correlation IDs across application-owned events; no distributed tracing at launch.
- **Alerting:** Alert on sustained provider or session-store failures. Verify delivery in staging; windows, thresholds, and routing are TBD (ARC-OQ-005).
- **Sensitive Data Restrictions:** Apply ARD-SEC-002 to application, ingress, and monitoring configuration. Restrict access to audit records and apply company retention policy.

## 13. Deployment Architecture

- **Environments:** Local development, dedicated staging, and production. Staging and production use separate OIDC registrations, exact environment-specific callback URLs, secrets, and isolated session data.
- **Deployment Model:** Deploy React and FastAPI to a managed application platform behind one HTTPS origin per hosted environment. Release to all assigned employees and administrators once the agreed checks pass.
- **Configuration Management:** Company IT owns registration and assignments; the application team owns integration configuration. Keep secrets outside the repository and document environment-specific configuration without exposing secret values.
- **Rollback:** Redeploy the last known-good application version. Preserve compatible sessions; invalidate incompatible sessions and require sign-in again when compatibility cannot be guaranteed. Verify callback configuration and protected access after rollback.
- **Infrastructure as Code:** Use the repository’s existing standard if present; otherwise use the managed platform’s declarative configuration. Tool and platform details are TBD (ARC-OQ-004).

## 14. Testing Architecture

Required test levels:

- **Unit tests:** Outcome mapping, expiry boundaries, session denial, and login state rendering.
- **Integration tests:** FastAPI callback and Redis lifecycle, single-use transactions, protected route checks, and dependency failure behavior.
- **Contract tests:** Provider callback, assignment restriction, distinct denial, and account selection against the actual staging registration. Simulated responses alone do not verify provider behavior.
- **End-to-end tests:** Assigned employee and administrator reach the same home; unassigned and unauthenticated accounts receive no protected content; incomplete sign-in can be retried; confirmed denial supports another account; keyboard activation, visible focus, and screen-reader access work on the login page.
- **Security tests:** Verify invalid, expired, or repeated callbacks cannot establish sessions; check session cookie protections, direct protected access, and log redaction.
- **Performance tests, where applicable:** Collect staging timings under ARD-OPS-003 and validate the agreed outage and rollback behavior in staging.

Minimum quality expectations:

- **Coverage Threshold:** Apply the repository’s coverage policy; no percentage is assumed. Confirm the applicable policy or record its absence before release (ARC-OQ-006).
- **Blocking Security Severity:** High and Critical dependency findings; SBOM required.
- **Required Build/Lint Checks:** Passing React and FastAPI builds and all applicable repository lint checks. All agreed login acceptance and outage checks must pass before launch.

## 15. Architecture Constraints

- ARC-CON-001 — Use React for the frontend and FastAPI for the backend, following the repository-supported stacks.
- ARC-CON-002 — Use the existing hosted company OIDC provider and assignment-restricted client. Do not add customer login, registration, local passwords, alternate sign-in methods, provider-page redesign, or changes to in-app role permissions.
- ARC-CON-003 — Use one HTTPS origin per hosted environment, managed Redis for expiring session and transaction state, and separate staging and production OIDC registrations.
- ARC-CON-004 — Deliver one FEAT-001 specification. The product acceptance, outage, build, lint, coverage-policy, dependency scanning, and SBOM gates apply before release.
- ARC-CON-005 — Follow company session and retention policies, keep secrets outside the repository, and restrict authentication log access. No additional compliance obligations were identified in the approved requirements.

## 16. Risks and Trade-offs

| ID | Risk/Trade-off | Impact | Mitigation |
|---|---|---|---|
| ARC-RISK-001 | The provider may not return a distinct assignment denial or support a different-account attempt. | The required denial and recovery flow may be blocked even though assignment enforcement works. | Verify early with assigned and unassigned staging accounts. Do not infer denial from generic errors or release without demonstrating the agreed flow. |
| ARC-RISK-002 | Provider registration could drift from assignment-only configuration. | Unassigned accounts could otherwise appear eligible after a successful OIDC flow. | Company IT verifies the restriction; application team records negative access-test evidence for the intended configuration before launch. |
| ARC-RISK-003 | Redis is required for session verification; provider eligibility is not queried on each request. | Redis failure blocks protected access, and provider assignment changes may not affect an already-issued session immediately. | Validate fail-closed behavior and confirm revocation expectations and expiry limits with Company IT. |
| ARC-RISK-004 | A provider-side outage may interrupt hosted sign-in without a browser callback. | The application cannot display its own retry message until the user returns to its origin. | Verify provider behavior and the return-and-retry path in staging; preserve verifiable sessions during provider-only outages. |
| ARC-RISK-005 | A deployment may change the server-side session format. | Rolling back could invalidate existing sessions. | Test compatibility; if it cannot be guaranteed, invalidate incompatible sessions and require sign-in again. |

## 17. Open Architecture Questions

| ID | Question | Owner | Status | Decision/Due Date |
|---|---|---|---|---|
| ARC-OQ-001 | What are the provider’s registration and callback settings, trusted assignment-denial signal, and supported account-switch mechanism? What happens when the hosted page fails without returning to the app? | Company IT and application team | Open | Before implementing the denial flow; validate in staging before launch |
| ARC-OQ-002 | What are the company idle and absolute session limits, the temporary transaction expiry, and the expected treatment of active sessions after assignment removal? | Company IT and application team | Open | Before finalizing session configuration |
| ARC-OQ-003 | Confirm the assumed data classifications and the applicable retention schedules for provider and application records. | Company IT and security reviewer (assumption) | Open | Before production logging and retention configuration |
| ARC-OQ-004 | Which managed platform, Redis service/version, runtimes, secret service, repository areas, route paths and methods, and declarative configuration standard apply? | Application team | Open | Before environment provisioning and interface implementation |
| ARC-OQ-005 | Who owns the company monitoring service, and what ingestion interface, alert windows, thresholds, and routing apply? | Application team and company monitoring owner (assumption) | Open | Before staging alert verification |
| ARC-OQ-006 | What repository coverage policy applies, and what numerical availability, latency, and capacity targets should be set from staging evidence? | Engineering lead (assumption) | Open | Confirm coverage policy before release verification; set numerical targets after staging measurements, separately from launch gating |
| ARC-OQ-007 | Confirm the application name, document version, named architecture owner and contributors, update date, and approval names and dates. | Solution architect (assumption) | Open | TBD; complete at document review |

## 18. Feature Mapping

| Feature | Relevant Components | Decision IDs | Interface IDs | Security IDs |
|---|---|---|---|---|
| FEAT-001 — Company SSO Login Page | COMP-001, COMP-002, COMP-003 | ARD-DEC-001, ARD-DEC-002, ARD-DEC-003, ARD-DEC-004 | ARD-API-001, ARD-API-002, ARD-API-003 | ARD-SEC-001, ARD-SEC-002 |

FEAT-001 is the only feature in scope. Its single specification is `specs/FEAT-001-company-sso-login-page.spec.md` and covers PRD-FR-001, PRD-FR-002, PRD-FR-003, PRD-FR-004, and PRD-NFR-001.

## 19. Approval

| Role | Name | Decision | Date |
|---|---|---|---|
| Solution Architect | TBD (ARC-OQ-007) | Pending | TBD (ARC-OQ-007) |
| Security Reviewer | TBD (ARC-OQ-007) | Pending | TBD (ARC-OQ-007) |
| Engineering Lead | TBD (ARC-OQ-007) | Pending | TBD (ARC-OQ-007) |