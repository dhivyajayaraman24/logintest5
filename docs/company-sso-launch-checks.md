# Company SSO Launch Checks

Feature/run: `4ab00993751a48aea3d12ff7e731b0d5`  
Task: `TASK-006`  
Status: **blocked for launch until real staging provider evidence is added**

This checklist records what can be verified automatically and what must be
observed in staging with the real company OIDC registration. Unit tests and
mocks are useful regression evidence, but they are not launch evidence for
provider assignment enforcement, account chooser behavior, outage handling, or
Company IT registration settings.

## Automated Evidence

| Gate | Evidence | Current result |
| --- | --- | --- |
| Provider outcome mapping | `backend/tests/test_oidc_login.py` verifies trusted assignment denial only when the configured provider error and description match; ambiguous `access_denied` and unknown errors fail closed. | Covered by automated tests. |
| Callback transaction contract | `backend/tests/test_oidc_login.py` verifies browser-bound state is consumed before callback handling, invalid, repeated, and expired callbacks do not exchange codes, provider failures create no session, and Redis/store failures are separate from provider failures. | Covered by automated tests. |
| Cookie protections | `backend/tests/test_oidc_login.py` verifies browser-binding and session cookies are `HttpOnly`, `Secure`, `SameSite=lax`, and scoped to the intended paths. | Covered by automated tests. |
| Protected access | `backend/tests/test_session_access.py` verifies unauthenticated page requests redirect to Login, unauthenticated data requests return `401`, valid sessions reach same Home, session-store outages return `503`, and expiry boundaries deny access. | Covered by automated tests. |
| Login rendering | `frontend/src/pages/Login.test.jsx` verifies app-owned login actions, retry/different-account intents, keyboard-reachable sign-in entry, recovery announcer markup, and rejection of query-string spoofing. | Covered by automated tests. |

## Staging Provider Evidence Required

Record each item with date, environment, tester, account type, observed result,
and relevant request or provider correlation ID. Do not use personal identity
values in this document.

| Gate | Required observation | Result |
| --- | --- | --- |
| Provider registration | Company IT confirms the staging redirect URI, response mode, client authentication, token endpoint, JWKS URI, assignment restriction, and configured denial/cancel signals match the application configuration. | Blocking: not yet recorded. |
| Same-home admission | An assigned employee and an assigned administrator both complete sign-in and land on the same Home experience without role-specific routing. | Blocking: not yet recorded. |
| Assignment denial | An unassigned company account is denied by the provider or trusted registration behavior; the application shows app-owned denial recovery and creates no session. | Blocking: not yet recorded. |
| Account chooser | Different-account recovery opens the provider-supported account selection behavior and allows switching from denied/unwanted accounts. | Blocking: not yet recorded. |
| Cancellation and retry | Provider cancellation or incomplete sign-in returns to Login with retry guidance, and retry starts a fresh provider transaction. | Blocking: not yet recorded. |
| Direct denied access | Direct unauthenticated `/home` requests return to Login, and direct unauthenticated protected data requests return `401` without protected content. | Blocking: not yet recorded. |
| Provider outage | Provider-origin initiation or token-exchange failure returns safe retry guidance, creates no session, and recovers after provider restoration. | Blocking: not yet recorded. |
| Redis outage | Existing valid session, fresh login, and direct protected requests are tested during store outage and after restoration; protected content is never returned when verification is unavailable. | Blocking: not yet recorded. |
| Multi-instance callback | Where staging has multiple instances, start on one instance and callback on another to prove shared transaction/session storage. | Blocking unless staging is single-instance. |
| Accessibility checks | Keyboard reach and activation are verified for sign-in, retry, and different-account actions; visible focus is confirmed; screen reader identifies sign-in and reads incomplete and denied messages. | Blocking: not yet recorded. |
| Timing capture | Capture initiation, callback, session verification, and end-to-end sign-in timing, separating provider/human interaction from app processing. Do not invent targets here. | Blocking: not yet recorded. |
| Alerts and rollback | Staging alert delivery for provider and Redis failures is verified, and rollback steps are rehearsed or linked to the approved runbook. | Blocking: not yet recorded. |
| Builds, lint, coverage, scans, SBOM | React and FastAPI builds pass; applicable lint and repository coverage policy pass or policy absence is recorded; frontend/backend dependency scans show no High/Critical findings; SBOM covers both apps. | Blocking: not yet recorded by harness/release owner. |

## Launch Decision

Launch to all assigned users only after every Must requirement and agreed
staging check above is recorded as passing. Any unverified provider behavior,
ambiguous denial signal, unsupported account selection behavior, failed outage
recovery, missing alert delivery, High/Critical dependency finding, missing SBOM,
or unknown coverage policy blocks launch.
