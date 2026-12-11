# Stage 3 verification

Executed on 2026-10-16 (Africa/Lagos) with Python 3.13, uv 0.6.4, PostgreSQL 17,
Redis 8 and Docker Desktop. Development ports remain API 8001, PostgreSQL 55432 and Redis 6379.
Temporary test containers and their network were removed after verification. All three development
containers remained healthy and the backend was left running.

## Executed checks

| Check | Actual result |
| --- | --- |
| Dependency sync | PASS; uv sync --frozen, 44 packages audited; no new dependency needed |
| Ruff | PASS; All checks passed |
| Formatting | PASS; 80 Python files already formatted |
| Full pytest | PASS; 200 passed, zero failures/errors/skips |
| Stage 1/2 regression | PASS; all 153 previous tests retained and passing |
| Stage 3 tests | PASS; 47 new tests |
| Unit tests | PASS; 109 |
| API/foundation tests | PASS; 33 |
| PostgreSQL/Redis integration tests | PASS; 58 |
| Migration | PASS; reviewed 3b7c91d04e62 extends 1555d647dee8; upgrade/downgrade/upgrade tested |
| Required data | PASS; nine permissions, one system role, nine memberships; repeated seed has no duplicates |
| Alembic metadata | PASS; no new upgrade operations detected in isolated test and development databases |
| Docker | PASS; image built; migration applied; API/PostgreSQL/Redis started and healthy |

Full regression command, executed from backend/:

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://cmam_test:test_only_password@localhost:55433/cmam_dhrs_test"
$env:TEST_REDIS_URL = "redis://localhost:6380/0"
uv sync --frozen --cache-dir .uv-cache
uv run --frozen --cache-dir .uv-cache ruff check .
uv run --frozen --cache-dir .uv-cache ruff format --check .
uv run --frozen --cache-dir .uv-cache pytest -q --tb=short --maxfail=2 --junitxml=.verification/stage3-tests.xml
```

Integration tests reuse the established isolated-schema fixture: only explicitly configured
databases ending in `_test` are allowed. Each case migrates a unique auth_test_* schema and cleans
up that schema and its Redis prefix. Neither normal development data nor production data is reset.

## Permission, staff and lockout evidence

- Tested every one of the 15 permission-protected administrative operations directly without
  permission: 403 with AUTHZ_PERMISSION_DENIED. All 16 access/staff operations return 401 without
  authentication and advertise real HTTP Bearer in OpenAPI. Access introspection is available to
  any authenticated account, with empty permissions when unassigned.
- Tested grant, role-permission removal, role deactivation/reactivation and assignment revocation
  using the same already-issued JWT. Permissions change immediately; no JWT permission claims.
- Tested unknown permission denial, unknown membership rejection without partial updates,
  duplicate role codes, assignment validation, inactive/location-role rejection, historical
  revocation, filtering and reassignment with a new historical record.
- Tested pending account + profile creation, normalized duplicate emails, identifier collisions,
  rollback after account flush, one-to-one DB enforcement, Unicode/apostrophe/hyphen names,
  pagination/search/email/status/identifier filters, detail and profile edits. Email/status/role
  patch fields are rejected. Job titles confer no role. No secrets or activation token are returned.
- Tested disable, immediate session/JWT/refresh/login rejection, previously activated reactivation,
  never-activated reactivation, consumed old activation links, and no restoration of old sessions.
- Tested final-admin revocation and disable rejection, including when another assigned account
  is merely pending. Removal becomes possible with another active administrator. Built-in role
  edits and permission removal are rejected.
- Two concurrent self-revocations: one succeeds, one fails with ACCESS_LAST_SYSTEM_ADMIN.
  Concurrent self-disable versus self-revocation: the same outcome, leaving one active admin.
  Separate connections share the transaction advisory lock; actor state/permission is rechecked
  inside mutations. A formerly authorized actor cannot write after their grant is revoked.
- Tested concurrent first-admin bootstrap: one winner and one rejection. Existing profiles and
  password hashes are preserved; missing/pending/disabled accounts and repeat bootstrap are refused.
- Tested migration back to Stage 2 and forward, preserving a Stage 2 account; full base round trip
  also remains covered. Direct constraint violations test uniqueness, foreign keys, role scope,
  duplicate memberships and duplicate active assignments.
- Console activation refuses staging/production before database construction, prints one token
  intentionally, uses Stage 2 issuance, invalidates older links and activates successfully.

## Live HTTP and console checks

A temporary hidden Uvicorn server on port 8002 used the dedicated test database and Redis.
Synthetic credentials were kept in memory. The real bootstrap and activation CLI entry points
were executed; the repeat bootstrap rejection was expected. The temporary server was stopped.

| Live scenario | Result |
| --- | --- |
| migrations and metadata | PASS |
| bootstrap cli and repeat rejection | PASS |
| login access me and catalogues | PASS |
| staff crud development activation and 401 403 | PASS |
| role permissions assignment and immediate revocation | PASS |
| second admin lockout protection disable reactivate | PASS |
| csrf regression and openapi | PASS |
| no secrets in live logs | PASS |

The deployed development API at http://localhost:8001 was separately checked:

| Deployment check | Result |
| --- | --- |
| docker image build | PASS |
| compose start and all three healthy | PASS |
| development revision 3b7c91d04e62 | PASS |
| development alembic metadata check | PASS |
| postgres redis readiness | PASS |
| deployed 16 operations and bearer openapi | PASS |
| deployed 401 standard errors and no store | PASS |
| swagger | PASS |

Normal development accounts were not silently created or elevated. Run the documented interactive
authentication bootstrap (if needed), then the explicit first-system-admin CLI with your account.

## Logging and security regression

Live logs were searched for every synthetic password, signing key, access token, refresh token
and activation token captured by the HTTP workflow; none appeared. Integration checks also cover
password hashes and submitted reason text. All requested STAFF_*, ROLE_*, GLOBAL_ROLE_* and
AUTHZ_DENIED events were observed; staff events include actor/target UUIDs and request IDs.
Existing Stage 2 CSRF, secure cookie, credentialed explicit-origin CORS and authentication tests
remain passing. Bearer-only administrative mutations require no CSRF header and were exercised
without it. All auth/access/staff responses are no-store.

## Decisions and deviations

- Kept UserAccount unchanged. Added staff and access feature modules; reused authentication,
  settings, sessions, standard errors, pagination and request correlation. Exposed the existing
  locked-principal helper publicly for authenticated administrative transactions.
- All administrative mutations use one PostgreSQL transaction advisory lock for correctness of
  infrequent writes. There is no authorization cache and no startup seeding.
- A constant role_scope plus composite FK enforces global-only assignments in PostgreSQL.
  Scope changes are blocked for any assignment history, including revoked history, preserving
  historical meaning. No polymorphic scope identifiers or location tables were added.
- The system administrator role and permissions are entirely code-controlled. Other roles can
  be managed; only the technical administrator is seeded.
- Disable consumes pending activation tokens as well as revoking sessions. Reactivating pending
  accounts needs a fresh activation token. Existing role assignments remain unless explicitly revoked.
- Assignment revocation reasons persist. Disable reasons are validated but not persisted as a
  business audit record; free text is not logged. Immutable audit and email delivery remain deferred.
- Updated only the exact-schema expectations in two existing tests to include the five newly
  authorized tables. No previous test was removed or weakened into an unconditional assertion.
- Initial focused collection exposed two new tests sharing a module basename; renamed the unit
  file. Lint issues were corrected before successful verification. No unresolved implementation defect.
- The first image build hit a dependency-download timeout. Added configurable build-only
  UV_HTTP_TIMEOUT=120, then rebuilt successfully without changing dependencies or runtime timeouts.
- No geographic entities, programme-specific built-in roles, clinical logic or Stage 4 work.

Local raw evidence is retained in ignored `.verification/stage3-tests.xml`,
`stage3-live-results.json`, `stage3-docker-results.json` and `stage3-api.log`. The project tests
and this report do not require the local smoke/generation scripts to run.

## Stage 3 acceptance checklist

| Criterion | Result |
| --- | --- |
| StaffProfile exists separately from UserAccount. | PASS |
| UserAccount has not been polluted with role/location fields. | PASS |
| StaffProfile → UserAccount is one-to-one. | PASS |
| permission catalogue exists. | PASS |
| role catalogue exists. | PASS |
| role-permission association exists. | PASS |
| global role assignment history exists. | PASS |
| assignments are revoked rather than normally deleted. | PASS |
| system_administrator is seeded. | PASS |
| Stage 3 permission codes are seeded. | PASS |
| system_administrator receives all Stage 3 permissions. | PASS |
| effective permission resolution works. | PASS |
| permissions are not embedded in JWTs. | PASS |
| permission changes take effect immediately. | PASS |
| reusable FastAPI permission dependency exists. | PASS |
| unauthorized unauthenticated requests return 401. | PASS |
| authenticated permission failures return 403. | PASS |
| `/api/v1/access/me` works. | PASS |
| permission catalogue endpoint works. | PASS |
| role catalogue endpoints work. | PASS |
| role-permission management is atomic. | PASS |
| global assignment works. | PASS |
| global assignment rejects location-scoped roles. | PASS |
| final system administrator cannot be removed/disabled. | PASS |
| concurrent lockout protection is addressed. | PASS |
| staff creation creates pending account + profile atomically. | PASS |
| staff creation assigns no role automatically. | PASS |
| no role is inferred from job title. | PASS |
| staff listing works. | PASS |
| staff detail works. | PASS |
| staff update works. | PASS |
| ordinary staff update cannot change email/login identity. | PASS |
| account disable revokes active sessions. | PASS |
| account reactivate follows correct activation state. | PASS |
| development activation-token process is safe. | PASS |
| system-admin bootstrap is safe and non-repeatable once established. | PASS |
| database constraints enforce key invariants. | PASS |
| Stage 3 migration is verified upgrade/downgrade/upgrade. | PASS |
| structured access-management logs contain no secrets. | PASS |
| Stage 1 and Stage 2 tests remain passing. | PASS |
| Stage 3 tests pass. | PASS |
| Ruff passes. | PASS |
| format check passes. | PASS |
| Docker services remain healthy. | PASS |
| README updated. | PASS |
| `STAGE3_VERIFICATION.md` contains actual evidence. | PASS |
| no geographic/location entities were prematurely implemented. | PASS |
| no CMAM clinical logic was introduced. | PASS |
