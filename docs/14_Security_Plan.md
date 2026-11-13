# 14. Security Plan and Threat Model: FridgeASSIST 2.0

## Part A. Assets, actors, trust boundaries

| Asset | Sensitivity | Where |
|---|---|---|
| Credentials, tokens | High | DB (hashes), memory |
| Fridge/food photos | High (household habits, presence patterns) | Object store |
| Device secrets | High (machine identity) | DB (encrypted) |
| Inventory/events | Medium | DB |
| Reference data (FoodKeeper) | Low (public) | DB |

**Actors:** household member; malicious user; external attacker; a compromised or cloned device; malicious insider/dependency.
**Trust boundaries:** Browser ↔ Gateway; Device ↔ Device gateway (machine identity, not user identity); API ↔ DB/object store; build pipeline ↔ registry.

## Part B. STRIDE threat model (FridgeASSIST-specific)

| # | Threat | STRIDE | Component | L/I | Control | Test |
|---|---|---|---|---|---|---|
| T1 | Read any user's fridge photos via public `/uploads` mount (v1 flaw) | Info disclosure | Storage | H/H | Private storage, signed short-lived URLs, no static mount of user data | ZAP + `test_uploads_not_public` |
| T2 | Cross-site requests exploit `Access-Control-Allow-Origin: *` with credentials (v1 flaw) | Spoofing/CSRF | API | H/H | Explicit CORS allow-list; cookies `SameSite=Strict`; bearer for data calls | `test_cors_denies_wildcard_with_credentials` |
| T3 | Unauthenticated POST to `/api/predict`, `/api/inventory`, `/api/iot/upload` (v1 flaw) | Spoofing/Tampering | API | H/H | JWT for user routes; HMAC gateway for device routes | `test_all_user_routes_require_auth`, HMAC suite |
| T4 | Forge an IoT upload as if from a real device | Spoofing | Device gateway | H/H | Per-device secret, HMAC-SHA256, timestamp+nonce, constant-time compare | HMAC tamper/replay/stale suite |
| T5 | Replay a captured valid device request | Spoofing | Device gateway | M/M | Nonce cache with TTL; `UNIQUE(device_id,nonce)` at DB | `test_replayed_capture_rejected` |
| T6 | Read/modify another household's items (IDOR) | Info/Elevation | API | H/H | Household-scoped repos, membership check, RLS | IDOR suite |
| T7 | Unsafe `torch.load` on an untrusted/corrupted checkpoint (v1 uses raw `torch.load`) | Tampering (RCE) | Model loading | M/H | ONNX only at serving; if PyTorch loading is ever needed, `weights_only=True`/safetensors; hash-verified registry | `test_model_hash_mismatch_refused` |
| T8 | Decompression bomb / polyglot image from phone or device | DoS/Tampering | Upload | M/M | Pixel cap, magic-byte check, re-encode, 1 MB cap for device images | Upload abuse suite |
| T9 | Inference/alert-loop flood (many devices posting fast) | DoS | Inference/Scheduler | M/M | Per-device rate limit, inference concurrency cap, scheduler advisory lock | Locust + concurrency test |
| T10 | Stored XSS via item name shown with `innerHTML` (v1 flaw) | Tampering | Web | M/M | React escaping; no `dangerouslySetInnerHTML`; CSP | Lint rule + ZAP |
| T11 | Secrets (device secrets, SMTP creds) leaked in logs or git | Info disclosure | Logging/Repo | M/H | Redaction filter, gitleaks, encrypted-at-rest device secrets | `test_logs_redact_secrets`, CI |
| T12 | Vulnerable dependency (torch/image libs) | Multiple | Supply chain | M/H | pip-audit, Renovate, Trivy, pinned locks | CI |
| T13 | Mass assignment (e.g., set item `status=consumed` bypassing events, or escalate household role) | Elevation | API | M/H | `extra="forbid"`, separate In/Out schemas, role checks server-side | Schemathesis + unit |
| T14 | Duplicate/lost inventory updates under concurrency (v1's `len+1` ID and file-based races) | Tampering | Data integrity | H/M | Postgres, UUIDs, optimistic locking (`version`) | `test_concurrent_update_conflict` |
| T15 | Fabricated freshness claim used to justify unsafe food handling | Tampering (safety) | Copy/decision | L/H | Wording layer bans safety claims; produce-only scope; conservative dates | `test_copy_no_safe_claims` |
| T16 | Household enumeration / invite token guessing | Info disclosure | Invites | L/M | Random 256-bit tokens, single-use, short TTL | Unit |
| T17 | Notification channel data leak (email/Telegram endpoint exposure) | Info disclosure | Notifications | L/M | Encrypt endpoint at rest; least-privilege access | Inspection |

## Part C. Controls specific to FridgeASSIST
1. **Machine identity is not user identity:** device routes never accept user JWTs and vice versa; separate routers and separate rate-limit buckets.
2. **Freshness output is advisory only:** enforced by the centralized wording layer (T15) and by never gating any "eat/discard" action automatically — the user always confirms.
3. **Device secret handling:** stored encrypted (envelope key from environment/KMS); rotated on suspicion; enrollment codes are single-use and short-lived.
4. **Household boundary** is the primary authorization boundary; every repository method takes `household_id` derived from the authenticated membership, never from client input alone.

## Part D. v1 vulnerabilities and closure (see 18 for full list)
Public `/uploads` (FA-01), CORS `*` + credentials (FA-02), unauthenticated API incl. IoT (FA-03), sequential/racy IDs (FA-04), unsafe `torch.load` (FA-05), stored-XSS-prone `innerHTML` (FA-06), broken imports/layout (FA-07), non-existent `api_server.py` referenced by compose (FA-08).

## Part E. Common security specification
## S1. Security objectives and principles

| Principle | What it means here | Why |
|---|---|---|
| Secure by default | Every endpoint requires auth unless explicitly listed as public (only `/health/live`, `/auth/*`, static assets) | The old code had zero auth on the API |
| Least privilege | DB user has no DDL rights at runtime; containers run non-root, read-only FS | Limits blast radius |
| Defense in depth | Validate at edge (size/type), at schema (Pydantic), at DB (constraints) | One missed check must not become a breach |
| Privacy by design | Images stay on your server; no third-party inference APIs; EXIF stripped; retention limits | Clothing and fridge photos reveal habits, health, religion, location |
| Fail closed | On auth/validation/model-load error, deny or abstain, never guess | A wrong "safe to eat" or "safe to bleach" is worse than "I don't know" |

## S2. Authentication and session specification

| Item | Specification | Reason |
|---|---|---|
| Password hashing | Argon2id via `argon2-cffi`; at least memory 19 MiB, time cost 2, parallelism 1 (tune upward until hashing takes ~100–250 ms on the server) | Current OWASP-recommended family; replaces unsalted SHA-256 (legacy `auth.py`) and removes the fragile `passlib`+`bcrypt` pin |
| Password policy | 12–128 chars, no composition rules, optional breached-password check (k-anonymity range API) | NIST-style guidance; length beats complexity |
| Access token | JWT, 15 min lifetime, claims `sub`, `iat`, `exp`, `jti`, `scope`; signed with a key from env (rotate via `kid`) | Short-lived so theft has limited value |
| Refresh token | Opaque random 256-bit value; only its SHA-256 stored in `refresh_tokens`; rotated on every use; reuse of an old token revokes the whole family | Detects stolen refresh tokens |
| Cookie flags | Refresh token in `HttpOnly; Secure; SameSite=Strict; Path=/auth` cookie; access token kept in memory only | Fixes the forged plain-username cookie (`nexus_auth=<username>`) which allowed account takeover |
| CSRF | Access token sent via `Authorization: Bearer`; refresh endpoint protected by SameSite=Strict plus an `Origin` check | Cookie-only auth is the CSRF risk; this removes it for data endpoints |
| Brute-force | 5 login attempts/min per (IP, username) with exponential back-off; generic error "Invalid credentials" | Prevents enumeration and credential stuffing |
| Logout | Revokes the refresh-token family server-side | Real logout, not just deleting a cookie |

## S3. Authorization

* Every query on user data is scoped by owner: `WHERE owner_id = :current_user_id` (or household membership for FridgeASSIST). Implemented once in a repository base class, never ad hoc in routes.
* Object identifiers are UUIDv4 (not sequential integers) to reduce enumeration, but **UUIDs are not authorization**: ownership is still checked.
* Automated **IDOR tests** for every resource: user B must get `404` on user A's resource for GET, PATCH, DELETE.

## S4. Upload hardening (images)

1. Enforce `Content-Length` ≤ 8 MB at the reverse proxy and again in the app (stream and abort).
2. Detect type by **magic bytes** (Pillow `Image.open` + `verify()`), allow JPEG/PNG/WebP/HEIC-converted only; ignore client `Content-Type` and client filename entirely.
3. Set `Image.MAX_IMAGE_PIXELS` (for example 40 MP) to defeat decompression bombs; reject animated formats.
4. Re-encode to a clean JPEG/WebP: this strips EXIF/GPS and any appended payloads.
5. Store under server-generated UUID names in a private bucket/dir; never serve from a public static mount; serve via short-lived signed URLs.
6. Virus scan is optional (ClamAV) but the re-encode step already removes polyglot risk for images.

## S5. API and web hardening

* **CORS**: explicit allowlist of the web origin(s); never `*` with credentials (the old FridgeASSIST did exactly that).
* **Headers**: `Content-Security-Policy` (default-src 'self'; no inline scripts), `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy: camera=(self), geolocation=()`.
* **XSS**: React escapes by default; forbid `dangerouslySetInnerHTML` via lint rule; never build DOM with `innerHTML` from server data (the old `script.js` did).
* **Resource consumption**: pagination max 100; request timeout 30 s; inference concurrency cap with queue and `429`/`503` + `Retry-After`.
* **Error model**: RFC 9457 `application/problem+json`; no stack traces, no internal paths.
* **Inventory of APIs**: single versioned prefix `/api/v1`; OpenAPI is the source of truth; unused routes are deleted.

## S6. Secrets and configuration

`pydantic-settings` reads env vars; `.env.example` documents keys; real `.env` is git-ignored. `gitleaks` runs as pre-commit hook and CI job. Secrets rotated on any suspicion. No hard-coded machine paths (the old `run_server.py` had `f:\onedrive backup\...`).

## S7. Supply chain and container security

| Control | Tool | Gate |
|---|---|---|
| Lock files with hashes | `uv lock` / `pip-compile --generate-hashes`, `npm ci` | CI fails if lock drifts |
| Vulnerable dependencies | `pip-audit`, `npm audit --omit=dev` | Block on High/Critical |
| Static analysis | `bandit`, `ruff` (S rules), `semgrep` (optional) | Block on High |
| Secrets | `gitleaks` | Block on any finding |
| Container scan | `trivy image` | Block on Critical |
| SBOM | CycloneDX (`cyclonedx-py`) attached to each release | Release checklist |
| Actions pinned | Pin third-party GitHub Actions to commit SHA | Review on update |
| Image | Multi-stage, digest-pinned base, non-root user, read-only root FS, no `jupyter` CMD (the old LaundryMann Dockerfile CMD launched Jupyter on `0.0.0.0` with `--allow-root`) | Trivy + hadolint |

## S8. ML-specific security

| Threat | Control |
|---|---|
| Malicious model file (pickle RCE via `torch.load` on torch 2.1.x default) | Serve **ONNX** only; training code uses `torch.load(..., weights_only=True)` or safetensors; SHA-256 of every model file recorded in `model_versions` and verified at startup |
| Adversarial or out-of-distribution image | Calibrated confidence + conformal abstention; low-confidence path asks user for a second photo or a manual choice |
| Feedback poisoning (users submit wrong corrections) | Corrections are stored but **never auto-trained**; quarantined, rate-limited per user, reviewed before entering a training manifest |
| Data provenance / licence violation | `datasets/REGISTRY.md` records source, licence, hash, and allowed use for every dataset; CI check that training manifests only reference registered datasets |
| Model extraction / abuse | Per-user rate limits; confidence scores rounded in public responses |
| Prompt injection | Not applicable in the MVP (no LLM reads OCR text). If an LLM is added later, OCR text is treated as untrusted data, never as instructions |

## S9. Privacy and legal

* **Data minimization**: store only what a feature needs; drop EXIF; no precise location.
* **Retention**: images kept 90 days by default (user-configurable, 7–365); derived records kept until deleted.
* **User rights**: `GET /me/export` (JSON + images zip) and `DELETE /me` (hard delete within 30 days, immediate soft-lock) implemented as first-class features.
* **Encryption**: TLS 1.2+ in transit; disk/bucket encryption at rest.
* **Regulation**: design follows GDPR principles and India's Digital Personal Data Protection Act, 2023 (consent, purpose limitation, erasure). This is engineering guidance, not legal advice; get a lawyer before any public launch that collects other people's data.
* **Consent**: explicit opt-in (default off) before user corrections may be used to improve models.

## S10. Logging, monitoring, audit

Structured JSON logs (`structlog`) with `request_id`, `user_id` (hashed), route, status, latency, model version. Never log passwords, tokens, image bytes, or full emails. Audit events: login success/failure, token reuse, password change, data export, delete-account, admin actions, model activation. Alerts (email/Telegram) on: 5xx rate, auth-failure spike, refresh-token reuse, model hash mismatch.

## S11. Incident response (lightweight)

1. Detect (alert or report) → 2. Contain (revoke tokens, disable feature flag) → 3. Eradicate (patch, rotate secrets) → 4. Recover (deploy, verify) → 5. Post-mortem within 5 working days (blameless, recorded in `docs/incidents/`). Severity follows the defect scale in the QAP.

## S12. Standards mapping

**OWASP API Security Top 10 (2023)**

| ID | Risk | Mitigation in this design |
|---|---|---|
| API1 | Broken object-level authorization | S3 owner scoping + IDOR tests |
| API2 | Broken authentication | S2 |
| API3 | Broken object property-level authorization | Separate Pydantic *input* and *output* schemas; `extra="forbid"`; no mass assignment |
| API4 | Unrestricted resource consumption | S5 limits, upload caps, inference concurrency cap |
| API5 | Broken function-level authorization | Role scopes (`user`, `admin`); admin routes in separate router with scope check |
| API6 | Unrestricted access to sensitive business flows | Rate limit registration, feedback, export |
| API7 | SSRF | No server-side URL fetching from user input |
| API8 | Security misconfiguration | S5, S7, secure defaults, config validation at startup |
| API9 | Improper inventory management | Single `/api/v1`, OpenAPI diff check in CI |
| API10 | Unsafe consumption of APIs | Only fixed, allow-listed outbound calls (push/email); timeouts and TLS verify |

**OWASP ASVS**: target **Level 1 fully, Level 2 for V2 (authentication), V3 (session), V4 (access control), V5 (validation), V8 (data protection)**.

## S13. Generic security test matrix

| Test | Tool | Frequency |
|---|---|---|
| SAST | bandit, ruff-S, semgrep | Every PR |
| Dependency audit | pip-audit, npm audit | Every PR + weekly |
| Secrets scan | gitleaks | Every PR |
| DAST baseline | OWASP ZAP baseline scan against staging | Every release |
| API fuzz / contract | schemathesis (from OpenAPI) | Every PR (short), nightly (long) |
| AuthZ / IDOR suite | pytest | Every PR |
| JWT tamper tests (alg=none, expired, wrong kid, replay) | pytest | Every PR |
| Upload abuse (bomb, polyglot, wrong magic, oversized) | pytest with fixtures | Every PR |
| Container scan | trivy | Every build |
| Manual pen-test checklist | ASVS L1 checklist | Before v1.0 |
