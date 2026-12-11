# Stage 2 verification

Executed on 2026-09-21 with Python 3.13.3, uv 0.6.4, PostgreSQL 17, Redis 8 and Docker Desktop.
The development API remains on 8001, PostgreSQL on 55432 and Redis on 6379.

Follow-up check on 2026-09-22: all three development containers remained healthy,
`/health/ready` returned PostgreSQL and Redis `ok`, and the running API reported
Alembic revision `1555d647dee8 (head)`. An earlier Docker stop operation timed out;
the temporary test containers were confirmed stopped and successfully removed with
`docker compose -f backend/compose.test.yaml down`. Development services stayed running.

## Executed results

| Verification | Actual result |
| --- | --- |
| Dependency sync | PASS; uv sync installed PyJWT, pwdlib/Argon2 and email-validator and updated uv.lock |
| Ruff lint | PASS; All checks passed |
| Ruff format check | PASS; 59 Python files already formatted |
| Full pytest suite | PASS; 153 passed, zero failures/errors/skips |
| Unit tests | PASS; 86 |
| API contract/foundation tests | PASS; 31 |
| PostgreSQL/Redis integration tests | PASS; 36 |
| Stage 1 regression suite | PASS; all 52 cases retained |
| Redis login throttling | PASS; per-account and per-IP limits, atomic concurrent attempts, expiry, Retry-After, fail-closed unavailability |
| Migration | PASS; 1555d647dee8 generated, manually reviewed, upgrade/downgrade/upgrade tested on isolated test infrastructure |
| Alembic metadata check | PASS; No new upgrade operations detected, both test and development databases |
| Docker build/start | PASS; image rebuilt, reviewed migration applied, Compose --wait succeeded |
| PostgreSQL and Redis readiness | PASS; deployed /health/ready reports both ok |
| OpenAPI/Swagger | PASS; deployed seven auth routes, real HTTP Bearer scheme, /docs 200, no signup route |

The full-suite command was run with explicit test URLs:

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://cmam_test:test_only_password@localhost:55433/cmam_dhrs_test"
$env:TEST_REDIS_URL = "redis://localhost:6380/0"
uv run --frozen --cache-dir .uv-cache pytest -q --tb=short --maxfail=2 --junitxml=.verification/stage2-tests.xml
uv run --frozen --cache-dir .uv-cache ruff check .
uv run --frozen --cache-dir .uv-cache ruff format --check .
```

Integration tests require a database name ending in _test, create uniquely named auth_test_*
schemas, migrate those schemas, and clean up only their own schema/Redis prefix. They never reset
the normal development database. The test fixture uses a 30-second infrastructure timeout to
accommodate Docker Desktop connection startup; the application's default remains 5 seconds.

## Live HTTP lifecycle evidence

A temporary Uvicorn process on port 8002 used the dedicated test PostgreSQL/Redis services.
The real bootstrap CLI entry point was exercised with synthetic hidden-input values. Credentials
and tokens were held in memory and omitted from this document. The temporary server was stopped.

| Executed live scenario | Result |
| --- | --- |
| migrations upgrade downgrade upgrade | PASS |
| bootstrap script | PASS |
| login | PASS |
| wrong password | PASS |
| me | PASS |
| refresh | PASS |
| rotation | PASS |
| replay revocation | PASS |
| logout | PASS |
| change password | PASS |
| logout all | PASS |
| disabled account | PASS |
| activation | PASS |
| openapi | PASS |
| no secrets in live logs | PASS |

The Docker development server was separately probed at http://localhost:8001: readiness, Swagger,
OpenAPI, all auth path registrations, absence of signup, standard unauthenticated 401, request IDs,
and Cache-Control: no-store were verified. No operator account was silently seeded into the
normal development database. Use the documented interactive bootstrap command for that account.

Additional integration cases verified pending-account rejection, case/whitespace normalization,
DB uniqueness, successful Argon2 rehash, expired/revoked/guessed refresh tokens, concurrent refresh,
password-policy rejection without partial commits, expired/consumed/reissued activation tokens,
concurrent activation, bootstrap concurrency, restrictive foreign keys and schema indexes.
Unit tests exercised malformed/tampered/wrong-key/wrong-algorithm JWTs and every required claim.

## Log inspection

Live server logs were checked against every synthetic password, access token, refresh token,
activation token and signing key used by the smoke test; none appeared. Integration tests also
check that password hashes are absent and expected AUTH_* events contain request correlation IDs.
Local raw evidence is in ignored .verification/stage2-tests.xml, stage2-live-results.json and
stage2-api.log. These local files are not required to run the committed test suite.

## Reviewed decisions and deviations

- Reused Stage 1 configuration, sessions, errors, logging and router composition. Only minimal
  shared changes were needed for error headers, trusted credentialed CORS and no-store responses.
- Retained all Stage 1 tests. Its no-tables assertion now allows exactly the three authorized
  authentication tables; the no-premature-clinical-schema guarantee remains in place.
- HS256 is explicitly pinned and reuses SECRET_KEY. No unnecessary signing-key infrastructure.
- Added X-CSRF-Guard: 1 and Origin checks for auth POSTs. SameSite is defense in depth; cookies
  are host-only, path-scoped and Secure in staging/production. No cross-site SameSite=None mode.
- Refresh expiry is absolute; concurrent replay revokes the session, including a racing winner's
  tokens. Clients must coordinate refresh. A malformed token is rejected before a database lookup;
  a well-formed wrong secret for a live session revokes that session.
- Local common-password screening is deliberately small, not comprehensive breach screening.
- Password reset confirmation/issuance, notification delivery, optional anonymous-auth dependencies
  and account administration are deferred. Only internal activation issuance exists now.
- An initial test run exposed a cleanup connection timeout and a one-second rate-window test
  that expired while concurrent clients connected. The test-only timeout was increased and the
  rate test now separates a full atomic window from deterministic expired-entry/TTL checks.
  Production throttling and timeout defaults were not relaxed.
- No roles, staff, scopes, clinical entities, inventory, audit tables, MFA or Stage 3 work was added.

## Acceptance checklist

| Criterion | Result |
| --- | --- |
| UserAccount persistence exists | PASS |
| Account emails are normalized and unique | PASS |
| No anonymous signup endpoint exists | PASS |
| Passwords use Argon2 | PASS |
| Plaintext passwords are never stored | PASS |
| Password policy is enforced | PASS |
| Active account can log in | PASS |
| Pending account cannot log in | PASS |
| Disabled account cannot log in | PASS |
| Generic credential failure prevents obvious enumeration | PASS |
| Login rate limiting works through Redis | PASS |
| Short-lived access JWTs work | PASS |
| JWT issuer/audience/type/expiry are validated | PASS |
| JWT includes unique jti | PASS |
| Persistent auth sessions exist | PASS |
| Refresh tokens are high-entropy opaque secrets | PASS |
| Refresh tokens are stored only as hashes | PASS |
| Refresh token rotation works | PASS |
| Replayed/old refresh token is rejected | PASS |
| Refresh cookie uses appropriate security attributes | PASS |
| /auth/me works | PASS |
| Revoked session prevents authenticated access | PASS |
| Disabled account prevents access with an old JWT | PASS |
| Logout works | PASS |
| Logout-all works | PASS |
| Password change works | PASS |
| Password change revokes sessions | PASS |
| Activation tokens are hashed, expiring and single-use | PASS |
| Activation flow works | PASS |
| Authentication errors use the Stage 1 format | PASS |
| Secrets/tokens/passwords do not appear in logs | PASS |
| Alembic migration exists and is verified | PASS |
| Bootstrap account mechanism exists | PASS |
| Swagger/OpenAPI reflects authentication | PASS |
| All Stage 1 tests continue passing | PASS |
| All Stage 2 tests pass | PASS |
| Ruff passes | PASS |
| Docker environment remains healthy | PASS |
| README is updated | PASS |
| STAGE2_VERIFICATION.md contains actual evidence | PASS |
| No RBAC or CMAM clinical logic was introduced | PASS |
