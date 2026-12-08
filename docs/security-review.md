# Prototype security and reliability review

Implemented and exercised: authentication before protected routes; production HTTPS and Qwen configuration gates; strict introspection identity shape; tenant/owner-scoped draft queries; fresh create-permission checks before save; allowlisted server-owned paths/mutations; no model SQL or arbitrary tools; strict typed validation and unknown-field blocking; finite numeric/bounded fields; token-free persisted state; browser tokens in memory; same-origin write checks and iframe message checks; restrictive CSP and text-only rendering; request size/token/rate budgets; atomic versioned claims; single write attempt with stable idempotency key; ambiguous outcomes held for reconciliation; cancellation before execution; offline interrupted-write recovery.

Security test coverage is in the JUnit report and browser report. This is not a penetration-test certification or proof of production readiness. Actual ERP trust boundaries and auth semantics still require client review.

Limitations and release gates:

- Demo mode issues one shared ephemeral session with access to the demo workspace. It is for local demonstration only, not multi-user identity isolation. Production disables this route and requires ERP introspection.
- Real tenant/user ownership is enforced in the database and covered by tests; the actual client IdP and field-level access policy are unknown.
- Draft fields, instructions and traces contain PII. Private file permissions are implemented; encryption at rest, retention/purge policy and audited operator access remain deployment responsibilities.
- Application middleware checks a 20KB body limit, but reverse-proxy transport limits are still required before public ingress. The prototype has not undergone a public adversarial load test.
- External exactly-once writes require ERP idempotency and reconciliation support. No automatic retries are used. There is no automatic reversal of an ERP-side write.
- SQLite is intentionally limited to one instance/worker. A distributed production rollout needs a shared database and reviewed locking/state guarantees.
- Model endpoint authentication and network policy must be mapped to actual infrastructure; generation is not exposed by this repository.
- Container build/run could not be verified because of host runc restrictions. No image security scan is claimed.
- Automated accessibility and browser tests cover selected states; full assistive-technology/user testing is not claimed.

No credentials, private ERP records or external messages were sent. Only synthetic strings were sent to the local Gemma judge.
