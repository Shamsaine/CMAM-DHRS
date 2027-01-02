# CMAM-DHRS backend - Shared CMAM Patient Identity

The shared FastAPI backend for the public React app, field PWA and administration app.
Stage 6 adds shared CMAM patient identity, caregivers, scoped search and duplicate review to
the verified authentication, staff, RBAC, location, audit and reference-data foundation. Clinical rules, inventory and synchronization remain outside the implemented scope. Authoritative Nigerian CMAM/IMAM documents must
be reviewed before the clinical/database model is designed.

## Prerequisites

- Python 3.13 (preserves the repository's existing version selection).
- uv 0.6.4 or newer. `uv.lock` pins direct/transitive dependencies for Windows and Linux.
- Docker Desktop with Linux containers and Docker Compose 2.24+ (or Compose v5).
- Run the following commands from `backend/`. PowerShell examples are used throughout.

## Docker development

```powershell
cd backend
Copy-Item .env.example .env # first setup only; preserve an existing configured .env
docker compose up --build -d --wait
docker compose exec api alembic upgrade head
```

Compose also works without
`.env`: `.env.example` supplies development defaults. These credentials are local examples,
not deployment credentials. All published ports bind to 127.0.0.1. Ports 8001 and 55432 avoid existing services on
this development machine:

| Service | Default host port | Override |
| --- | --- | --- |
| API | 8001 | API_PORT |
| PostgreSQL | 55432 | POSTGRES_PORT |
| Redis | 6379 | REDIS_PORT |

The API connects to Docker service names; a host-run API uses localhost. Compose overrides
DATABASE_URL and REDIS_URL using COMPOSE_DATABASE_URL and COMPOSE_REDIS_URL respectively.
If changing POSTGRES_USER/PASSWORD/DB, also change COMPOSE_DATABASE_URL to match. URL-encode
password characters in connection URLs. Existing PostgreSQL volumes retain their original
credentials; changing environment variables does not change an initialized database.

The development API mounts `src/` read-only and enables reload. Dependency changes require
another build. The Dockerfile itself runs as a non-root user without reload or development
tools, and installs from `uv.lock` with `--frozen`. PostgreSQL uses a named development volume;
Redis stores transient state only and is not configured for durable persistence.
Dependency downloads during the image build allow 120 seconds per HTTP request; override with
`docker compose build --build-arg UV_HTTP_TIMEOUT=180 api` on a slow connection. This build-only
setting does not change application infrastructure timeouts or dependency versions.

```powershell
docker compose ps
docker compose logs --tail 50 api
docker compose down
```

`down` preserves database data. Do not use `down -v` unless you intend to erase that data.
The Compose files are local development/test configurations, not hardened deployment manifests.

## Local Python development

```powershell
uv sync --frozen
Copy-Item .env.example .env # first setup only
# Start the infrastructure, then the host API:
docker compose up -d postgres redis --wait
uv run --frozen alembic upgrade head
uv run --frozen python scripts/check_database.py
uv run --frozen uvicorn cmam_dhrs.main:create_app --factory --reload --port 8001 --no-access-log
```

Stop a Compose API using port 8001 before starting the host API, or pass `--port 8002`.
Existing independently managed PostgreSQL/Redis instances are also supported by changing .env.
`uv run --frozen python main.py` is the retained compatibility entry point (no reload).
The installed `cmam_dhrs` package uses a src layout; no manual PYTHONPATH is needed locally.

## Health, API contracts and errors

```powershell
curl.exe -i http://localhost:8001/health
curl.exe -i http://localhost:8001/api/v1/health
curl.exe -i http://localhost:8001/health/ready
curl.exe -i -H "X-Request-ID: 54c71f2a-89c5-4f52-bbd7-3716ff6d5da1" http://localhost:8001/health
curl.exe -i http://localhost:8001/does-not-exist
curl.exe -i -X POST http://localhost:8001/health
```

Liveness (`/health`, `/api/v1/health`) checks the process and returns service/version/environment.
Readiness (`/health/ready`, `/api/v1/health/ready`) performs bounded concurrent PostgreSQL
`SELECT 1` and Redis `PING` checks. Required failures return 503 with `status: unavailable`.
If Redis is explicitly optional in development/test, its failure returns 200 with
`status: degraded`; a database failure always returns 503. Readiness is not cached.
Readiness uses a dedicated operational status schema, not the application error envelope.
Startup also checks dependencies and fails cleanly when a required service is unavailable.
Liveness stays up if infrastructure fails after startup; readiness reflects the outage.

Swagger: http://localhost:8001/docs; ReDoc: http://localhost:8001/redoc;
OpenAPI: http://localhost:8001/openapi.json. All three are disabled in staging/production.
Authentication endpoints are listed below. Test-only probe endpoints are never registered in
the shipped application.

Errors use `{ "error": { "code": "NOT_FOUND", "message": "Not Found", "details": {},
"request_id": "..." } }`. Validation details contain field locations and error types only,
never submitted values or validator context. Public ApplicationError messages/details must
be safe for clients. HTTP exception details and unexpected exception messages are not exposed.
Traceback responses remain disabled even if DEBUG is enabled.

Every HTTP response, including errors and CORS preflights, gets X-Request-ID. Only canonical
36-character UUIDv4 incoming values are accepted; others are replaced. The outer ASGI wrappers
cover Starlette's server-error handler, so CORS and correlation also work on 500 responses.
CORS allows credentialed requests only from explicit configured origins and exposes X-Request-ID.
Auth POSTs require X-CSRF-Guard: 1 and reject an untrusted Origin. All auth responses are no-store.

## Settings

Environment variables override `.env` in the working directory. Settings are strongly typed,
secrets are masked in representations, and unknown dotenv keys are ignored so Compose-only
variables may coexist. The default cached settings can be cleared with get_settings.cache_clear()
in tests; the factory accepts an explicit Settings instance.

| Variable | Purpose/default |
| --- | --- |
| APP_NAME | cmam-dhrs-api |
| APP_ENV | development; also test, staging, production |
| APP_VERSION | 0.1.0 |
| DEBUG | false; must remain false in staging/production |
| API_V1_PREFIX | /api/v1; absolute path, no trailing slash |
| DATABASE_URL | Required postgresql+asyncpg URL |
| REDIS_URL | Required redis/rediss URL |
| REDIS_REQUIRED | true; false permitted only in development/test |
| SECRET_KEY | Required; insecure examples rejected in staging/production |
| CORS_ORIGINS | JSON list of explicit origins; default [] |
| LOG_LEVEL | INFO; DEBUG, WARNING, ERROR, CRITICAL also accepted |
| INFRASTRUCTURE_TIMEOUT_SECONDS | 5; range (0, 30] |

Staging/production reject debug mode, missing/default database passwords, weak/example secret
keys, optional Redis, and HTTP CORS origins. TLS/network controls and managed Redis credentials
must be configured for the deployment environment. Secure refresh cookies are mandatory in
staging/production; the development example explicitly disables Secure for localhost HTTP.
Generate a deployment key locally with:

```powershell
uv run --frozen python -c "from cmam_dhrs.core.security import generate_secret_key; print(generate_secret_key())"
```

JSON logs include timestamp, level, logger, message and request_id. Request records also contain
method, route template, status_code and duration_ms. Unknown paths are logged as `<unmatched>`;
query strings, request bodies and headers are not logged. Exceptions log class names, not their
messages/tracebacks. SQL parameters are hidden; SQL echo and duplicate Uvicorn/httpx access logs
are disabled. Future code must use safe static log messages and avoid sensitive identifiers.

## Tests and code quality

```powershell
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest -q
# To apply formatting:
uv run --frozen ruff format .
```

The default suite uses explicit test settings, exercises app lifespans, and needs no services.
Integration tests skip unless both test URLs are set and require a database name ending in `_test`.
Stage 1 retains its connectivity/temporary-table rollback check. Each Stage 2/3 integration test migrates a
randomly named auth_test_* schema and drops only that owned schema afterward. Redis keys use
a unique per-test prefix. Tests never reset the public schema or call metadata.create_all().
Start dedicated ephemeral services on ports 55433 and 6380:

```powershell
docker compose -f compose.test.yaml up -d --wait
$env:TEST_DATABASE_URL = "postgresql+asyncpg://cmam_test:test_only_password@127.0.0.1:55433/cmam_dhrs_test"
$env:TEST_REDIS_URL = "redis://127.0.0.1:6380/0"
uv run --frozen pytest -q
Remove-Item Env:TEST_DATABASE_URL, Env:TEST_REDIS_URL
docker compose -f compose.test.yaml down
```

The test Compose project is separate from development, and its PostgreSQL storage is tmpfs.
Never set test URLs to production or ordinary development databases.

## Migrations

```powershell
uv run --frozen alembic revision --autogenerate -m "description"
uv run --frozen alembic upgrade head
uv run --frozen alembic downgrade -1
uv run --frozen alembic current
uv run --frozen alembic check
```

Use `docker compose exec api alembic ...` for equivalent container commands. Revision generation
is intended on the host so generated files persist in the repository. Revision 1555d647dee8 creates
the three authentication tables. Downgrading it drops those tables and their account/session data:
exercise downgrade/upgrade only on an isolated test database unless data removal is intended.
Stage 1 had no shipped revisions; its verification document is retained as historical evidence.
Autogeneration uses db/metadata.py, which imports auth, staff, access, locations, audit, reference-data and patient models. Review generated migrations.
UUID and UTC timestamp mixins are opt-in. updated_at is a SQLAlchemy update default, not a database
trigger; future direct SQL updates must set it explicitly. Constraint names are deterministic.

## Layout and architecture

```text
backend/
  pyproject.toml, uv.lock, .python-version
  Dockerfile, compose.yaml, compose.test.yaml
  .env.example, alembic.ini
  alembic/                 async environment and reviewed Stage 2-6 migrations
  scripts/check_database.py
  scripts/create_bootstrap_account.py
  scripts/bootstrap_system_admin.py
  scripts/issue_activation_token.py
  src/cmam_dhrs/
    main.py                application factory
    api/                   root and v1 router composition, health, dependencies
    core/                  settings, lifespan, errors, logging, middleware, security primitive
    db/                    engine/session factory, declarative base, mixins, metadata
    shared/                pagination, UTC helper, error contracts
    workers/queue.py       central Redis client policy; no jobs/queue protocol yet
    modules/auth/          accounts, sessions, activation, passwords, JWTs, throttling and HTTP
    modules/staff/         programme profiles and account administration
    modules/access/        permission engine, roles and global/location assignment history
    modules/locations/     hierarchy, traversal, lifecycle and scoped access
    modules/audit/         internal append-only writer and scoped read APIs
    modules/reference_data/ generic stable-code sets and values
    modules/patients/       common CMAM identity, caregivers, scoped search and duplicate review
  tests/{unit,api,integration}/
```

Empty pre-existing app/ and migrations/ scaffold directories contain no implementation and are
unused. Authentication now lives in modules/auth; integrations/ and further domain packages
remain deferred until needed. Domain capabilities belong in feature-oriented modules
(e.g. modules/patients), not giant global models/routers/schemas/crud directories.

- Routers handle HTTP; services own business workflows and important transaction boundaries.
- Repositories encapsulate queries where useful and never commit independently.
- get_db_session provides one session per request; FastAPI caches the dependency. The dependency
  never commits, rolls back on exceptions and closes (rolling back uncommitted work) on exit.
- SQLAlchemy models represent persistence; Pydantic schemas define external contracts.
- PostgreSQL is authoritative; Redis is for transient state and future queues only.
- Backend code must enforce security; frontend visibility is never an access control.
- Feature modules expose their routers through api/v1/router.py. Cross-module dependencies must
  use explicit public service/contracts; avoid reaching into another module's internals/cycles.
- This remains a modular monolith for V1. No clinical rules are invented in this stage.

## Troubleshooting

- Docker permission/pipe errors: start Docker Desktop and ensure your account can access it.
- Port already allocated: stop the conflicting local service or set the corresponding port
  override in .env; update host DATABASE_URL/REDIS_URL if their ports change.
- Startup reports infrastructure unavailable: inspect `docker compose ps` and service logs;
  verify credentials and use service names inside containers, localhost from the host.
- Invalid settings: CORS_ORIGINS must be a JSON array; PostgreSQL must use +asyncpg. A host DEBUG variable also overrides .env;
  set `$env:DEBUG="false"` if another tool has set it to a non-boolean value. Copy the
  example only on initial setup; never overwrite configured credentials to troubleshoot.
- Import errors: run `uv sync --frozen` in backend/ and invoke tools with `uv run --frozen`.
- An empty Alembic current output means migrations have not been applied; run upgrade head.
- A readiness 503 deliberately omits connection details; inspect infrastructure directly.

## Authentication architecture and lifecycle

Authentication is contained in `src/cmam_dhrs/modules/auth`. Routers handle HTTP and cookies;
services own explicit transactions; repositories execute queries without commits. Identity remains
separate from StaffProfile and database-backed authorization. There is no anonymous registration,
is_admin flag, public token-issuance route, MFA, or email delivery.

Accounts move from pending_activation to active through activation, or can be disabled through
authorized staff administration. Every protected request validates both the JWT and current
PostgreSQL account/session state. Disabling an account or revoking a session therefore rejects
subsequent requests even if the JWT has not expired. Auth mutation services recheck state under
locks. PostgreSQL remains authoritative; Redis never caches authentication decisions.

| Table | Contents and constraints |
| --- | --- |
| user_accounts | UUID; normalized lowercase email with unique index and normalization CHECK; nullable Argon2 hash while pending; explicit status CHECK; activation/login/password-change and UTC creation/update timestamps |
| auth_sessions | UUID; RESTRICT user FK; SHA-256 refresh-secret hash; creation/use/absolute expiry; revocation timestamp/reason consistency CHECK; indexes on user/revocation and expiry |
| auth_one_time_tokens | UUID; RESTRICT user FK; purpose CHECK; secret hash; creation/expiry/consumed timestamps; indexes on user and expiry |

Identifiers are primary-key indexed, so opaque-token lookup does not need a separate hash index.
Deleting an account with session/token history fails rather than silently cascading security data.

Passwords use pwdlib's recommended Argon2id hasher. Work runs in a bounded thread pool rather than
blocking the event loop. Successful login can rehash outdated parameters. Unknown and pending
accounts still verify against a pre-generated dummy hash. Login returns the same 401 code/message
for unknown email, wrong password, pending and disabled accounts; this reduces obvious timing and
account-enumeration differences, without promising constant-time login.
See the [pwdlib API](https://frankie567.github.io/pwdlib/reference/pwdlib/).

New passwords require 15-128 printable Unicode characters. Meaningful spaces are preserved; there
are no upper/lowercase/digit/symbol rules, truncation, periodic expiry or security questions. A small
local denylist and injectable common-password check are provided. This is not comprehensive
breached-password screening; a larger local screening source can be added later.

Access JWTs use HS256 with SECRET_KEY, default to 15 minutes, and include only sub, sid, jti, type,
iat, nbf, exp, iss and aud. Algorithms are explicitly pinned; all claims, signature, type, times,
issuer and audience are validated. Every issuance generates a UUID jti. HS256 is the only configured
algorithm in this stage; asymmetric key rotation is a future deployment decision.
See [PyJWT validation](https://pyjwt.readthedocs.io/en/latest/usage.html).

Refresh tokens use `<session_uuid>.<256-bit-random-secret>`. PostgreSQL stores only the secret's
SHA-256 hash. Refresh locks the account and session, compares the hash in constant time, and rotates
it atomically. Session expiry is absolute (14 days by default), not extended by rotation. A wrong or
old well-formed secret for a live session commits revocation before returning 401. Concurrent
refreshes with one token produce at most one success and then revoke that session on replay.
Clients must coordinate refresh across requests/tabs and must not retry an old refresh token.

The refresh cookie is HttpOnly, host-only (no Domain), SameSite Strict by default, scoped to
`/api/v1/auth` (or the configured prefix), with Expires and Max-Age. Secure defaults to true in code
and is required in staging/production. `.env.example` explicitly sets false for localhost HTTP.
Use the same site for frontend and API (for example HTTPS subdomains of the same domain);
for localhost, use the same hostname consistently. Both logout operations and password change
clear the cookie; failed refresh also clears it.
Access tokens are returned in JSON for later frontend memory storage. Do not store long-lived
credentials in localStorage. Use HTTPS in deployment; do not publish the localhost Compose setup.

Cookie writes/refresh are protected by the `X-CSRF-Guard: 1` custom header and Origin validation.
The header is not a secret: its purpose is to require browser CORS preflight. A supplied Origin
must match an explicit configured frontend origin or the API's own origin. CLI clients may omit
Origin but must supply the header. SameSite is additional protection. Untrusted origins receive
no credentialed CORS access. Swagger displays the header parameter; supply `1` on auth POSTs.
This follows the custom-header API approach described by [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).

Redis implements atomic sliding-window limits on normalized account and client IP, defaulting to
5 and 30 attempts per 300 seconds. Both successful and failed attempts count; the window expires
without permanent lockout. Redis keys contain HMAC digests, never raw email/IP. 429 includes
Retry-After. Redis failure makes login return 503, even when the Stage 1 optional-Redis policy is
selected. Health endpoints remain available. Forwarded-IP headers are not read by application code;
configure Uvicorn's trusted proxy peers explicitly at deployment, never trust arbitrary forwarded
headers. Behind a shared proxy, an incorrect trust setup can throttle all clients as one source.

Safe security logs use AUTH_LOGIN_SUCCEEDED, AUTH_LOGIN_FAILED, AUTH_RATE_LIMITED,
AUTH_SESSION_REFRESHED, AUTH_SESSION_REVOKED, AUTH_LOGOUT_ALL, AUTH_PASSWORD_CHANGED and
AUTH_ACCOUNT_ACTIVATED, correlated with request IDs. No password, hash, token, raw email or IP is
logged. Authentication errors reuse the Stage 1 envelope; 401 adds WWW-Authenticate: Bearer.

## Authentication endpoints

All paths below are relative to `/api/v1/auth`. Every POST requires `X-CSRF-Guard: 1`.

| Method/path | Authentication | Behavior |
| --- | --- | --- |
| POST /login | Email/password JSON | 200 access token + safe user; sets refresh cookie |
| POST /refresh | Refresh cookie | 200 new access token; rotates refresh cookie |
| GET /me | Bearer JWT | 200 safe account identity, status and timestamps |
| POST /logout | Bearer JWT | 204 revoke current session and clear cookie |
| POST /logout-all | Bearer JWT | 204 revoke all account sessions and clear cookie |
| POST /change-password | Bearer JWT + current/new password JSON | 204 change password, revoke all sessions; log in again |
| POST /activate | Single-use token/password JSON | 204 activate pending account; then log in |

Logout requires a valid bearer token; refresh first if the access token expired. Repeating logout
with an already revoked session returns 401. Password change verifies the current password,
rejects an identical new password, and commits the password update and all-session revocation
together. Protected endpoints use a real HTTP Bearer OpenAPI scheme, not a fake OAuth2 flow.

## Bootstrap account

Apply migrations, then run interactively from backend/:

```powershell
uv run --frozen python scripts/create_bootstrap_account.py --email operator@example.com
# Or, in an interactive Docker terminal:
docker compose exec api python scripts/create_bootstrap_account.py --email operator@example.com
```

The script prompts for and confirms a password without echoing it, rejects weak passwords, and
refuses the operation if any account already exists (including a duplicate email). A database
advisory lock and account-table lock serialize bootstrap attempts. This creates only an active
authentication identity, with no roles or staff data. It requires local database access and is not
an HTTP signup route. It refuses getpass's echoing fallback in noninteractive terminals.

## Login, inspect, refresh and logout examples

The following PowerShell examples prompt for a password and keep tokens/cookies in process memory.
Use the email you bootstrapped; do not paste real credentials into scripts or shell history.

```powershell
$api = "http://localhost:8001/api/v1/auth"
$email = "operator@example.com"
$securePassword = Read-Host "Password" -AsSecureString
$body = @{
    email = $email
    password = [System.Net.NetworkCredential]::new("", $securePassword).Password
} | ConvertTo-Json
$guard = @{ "X-CSRF-Guard" = "1" }
$login = Invoke-RestMethod -Method Post -Uri "$api/login" -ContentType "application/json" -Body $body -Headers $guard -SessionVariable cookies
Remove-Variable body, securePassword
$headers = @{ Authorization = "Bearer $($login.access_token)"; "X-CSRF-Guard" = "1" }
Invoke-RestMethod -Uri "$api/me" -Headers $headers

$login = Invoke-RestMethod -Method Post -Uri "$api/refresh" -Headers $guard -WebSession $cookies
$headers.Authorization = "Bearer $($login.access_token)"
Invoke-RestMethod -Method Post -Uri "$api/logout" -Headers $headers -WebSession $cookies
# To revoke every session instead, use /logout-all while authenticated.
```

For password change, run this while authenticated (before logout):

```powershell
$current = Read-Host "Current password" -AsSecureString
$new = Read-Host "New password (15-128 characters)" -AsSecureString
$body = @{
    current_password = [System.Net.NetworkCredential]::new("", $current).Password
    new_password = [System.Net.NetworkCredential]::new("", $new).Password
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$api/change-password" -ContentType "application/json" -Body $body -Headers $headers -WebSession $cookies
Remove-Variable body, current, new
```

A 204 clears the current cookie and revokes all sessions; log in again with the new password.
Do not print the request body or tokens.

## Activation and future reset workflow

Only internal code can call `AuthService.create_pending_account(email)` or
`AuthService.issue_activation(user_id)`. Both return a secret for secure out-of-band delivery by
future authorized onboarding; no public issuance endpoint exists. Reissuing invalidates earlier
unconsumed tokens. POST `{ "token": "<activation-token>", "password": "<chosen-password>" }` to
`/api/v1/auth/activate` with the CSRF guard. Password setup, account activation, timestamps and token
consumption commit together. Expired, used, invalid, disabled-account and replayed tokens fail.
There is no automatic login on activation. The token model has a purpose discriminator; only
account_activation is supported now. Public password-reset and email delivery are intentionally
left for the onboarding/notification stage; adding password_reset requires an explicit migration
and dedicated consumption policy, not treating activation tokens as interchangeable reset tokens.

## Authentication settings

| Variable | Default / policy |
| --- | --- |
| JWT_ALGORITHM | HS256 only |
| JWT_ACCESS_TOKEN_TTL_MINUTES | 15; allowed 1-60 |
| JWT_ISSUER | cmam-dhrs |
| JWT_AUDIENCE | cmam-dhrs-apps |
| REFRESH_TOKEN_TTL_DAYS | 14; allowed 1-90 |
| ACTIVATION_TOKEN_TTL_HOURS | 24; allowed 1-72 |
| AUTH_COOKIE_NAME | cmam_refresh |
| AUTH_COOKIE_SECURE | true in code; localhost example false; mandatory true in staging/production |
| AUTH_COOKIE_SAMESITE | strict; lax supported; none rejected |
| AUTH_LOGIN_ACCOUNT_LIMIT | 5 |
| AUTH_LOGIN_IP_LIMIT | 30 |
| AUTH_LOGIN_WINDOW_SECONDS | 300 |
| AUTH_RATE_LIMIT_PREFIX | cmam:auth:login; tests use isolated prefixes |

SECRET_KEY is reused as JWT signing material and HMAC key for rate-limit identifiers. Production
rejects the development example and weak/default keys. Changing it invalidates existing access
JWTs and resets the effective throttle namespace; refresh sessions remain revocable in PostgreSQL.
Changing the cookie name/path requires clearing old cookies in clients. Existing local .env files
need AUTH_COOKIE_SECURE=false for HTTP development. Development ports remain unchanged.

## Stage 3 staff and RBAC architecture

`UserAccount` remains the authentication identity: email, password, status and sessions.
`StaffProfile` holds names, optional phone, staff identifier and job title. A unique account FK
allows zero or one profile per account. Staff identifier uniqueness applies when non-null; its
comparison is case-sensitive. Names allow Unicode, spaces, apostrophes and hyphens. Phone values
are trimmed printable strings; no country-specific numbering rules are assumed. Profile PATCH
rejects email, account status, password and role fields, including unknown fields.

`modules/access` implements roles, permissions and global assignment history. Effective access is
an active account + unrevoked global assignment + active global role + role-permission membership.
The reusable `require_permission(code)` dependency denies unknown codes and checks PostgreSQL.
Authentication failures return 401; authenticated permission failures return 403 with
`AUTHZ_PERMISSION_DENIED`. JWTs contain no roles or permissions. There is no Redis authorization
cache. Permission changes affect subsequent requests using the same access JWT.

Permission codes are stable application-defined namespaced strings. The required seed contains:

```text
staff.read
staff.create
staff.update
staff.deactivate
access.permissions.read
access.roles.read
access.roles.manage
access.assignments.read
access.assignments.manage
```

The only seeded role is `system_administrator` (System Administrator): global, active, system,
with all 18 permissions after Stage 6 (nine in Stage 3, four in Stage 4, two in Stage 5,
and three in Stage 6). It receives authority through the ordinary permission engine.
System roles and their permission sets are immutable through the API. Custom roles can be created,
renamed and deactivated; their codes are immutable. Permission replacement validates every code
before changing membership and commits atomically. No permission-write or role-delete API exists.
Treat `access.roles.manage` and `access.assignments.manage` as powerful administrative privileges.

Stage 3 introduced global assignments. Stage 4 adds separate location assignments with real
location foreign keys; global and location roles cannot be assigned through the other scope API.

### Database and concurrency rules

Revision `3b7c91d04e62` extends `1555d647dee8`. Its frozen seed snapshot uses deterministic IDs and
conflict-safe inserts; application startup never mutates access data. It adds these tables:

| Table | Important constraints and indexes |
| --- | --- |
| staff_profiles | UUID PK; RESTRICT account FK; unique account and nullable staff identifier; nonblank first/last name checks |
| permissions | UUID PK; unique stable code; name/description/system flag and timestamps |
| roles | UUID PK; unique code and (id, scope_mode); scope CHECK; built-in administrator must remain system, global and active |
| role_permissions | Composite (role_id, permission_id) PK; RESTRICT FKs; permission index; created_at |
| global_role_assignments | UUID PK; RESTRICT account/actor FKs; assignment/revocation timestamps and actor IDs; revocation consistency CHECK; unique active (account, role) partial index; user-history and role/revocation indexes |

Assignments include a constant `role_scope='global'` with a composite FK to `(roles.id, scope_mode)`.
This is an integrity discriminator, not a generic scope reference: even direct database insertion
cannot globally assign a location role. A role with any assignment history cannot change scope
mode, including after revocation. This deliberately preserves historical meaning more strictly
than merely preventing scope changes while assignments are active.

Every staff/access mutation and system-admin bootstrap first acquires the same PostgreSQL
transaction advisory lock, then revalidates the actor's current account, session and permissions.
This serializes rare administrative writes. The final-admin count and removal occur in that
transaction. Concurrent revocations, disables or mixed operations cannot each remove the last
administrator. Lock order is administration lock, account, session, then mutation targets;
Stage 2 retains account-before-session/token locking. Ordinary reads are not serialized.
See PostgreSQL's [transaction advisory locks](https://www.postgresql.org/docs/17/explicit-locking.html#ADVISORY-LOCKS)
and [partial unique indexes](https://www.postgresql.org/docs/17/indexes-partial.html).

The guarantee starts when the first administrator is bootstrapped. Direct privileged database
writes are outside application workflow guarantees. Downgrading Stage 3 drops its five tables and
their data, while retaining Stage 2 accounts/sessions/tokens; test downgrades only in isolation.

### First system administrator

Apply migrations, create the initial authentication account if needed, then explicitly grant
the first administrator role. These commands are separate by design:

```powershell
docker compose up --build -d --wait
docker compose exec api alembic upgrade head
# Only if the database has no authentication accounts:
docker compose exec api python scripts/create_bootstrap_account.py --email operator@example.com
# Use the email of an existing active account and the person's actual name:
docker compose exec api python scripts/bootstrap_system_admin.py --email operator@example.com --first-name "Given" --last-name "Family"
```

Host equivalents use `uv run --frozen python scripts/...`. RBAC bootstrap works only when zero
active system administrators exist, creates a profile if needed (preserving an existing one),
and refuses inactive/missing accounts. It does not change passwords, create accounts, or duplicate
active assignments. Concurrent bootstrap attempts have one winner. Once established, use the
authorized assignment API for further administrators. No development account is silently seeded.

### Staff and access endpoints

All endpoints use Bearer authentication. These administrative routes never authenticate from
cookies and therefore do not require `X-CSRF-Guard`; all `/auth` POSTs retain the Stage 2 header
and Origin checks. Explicit credentialed CORS remains unchanged. All auth/staff/access responses
are `no-store`. OpenAPI uses HTTP Bearer and documents 403; permissions are not OAuth2 scopes.

| Method/path under /api/v1 | Permission / result |
| --- | --- |
| GET /access/me | Authenticated account; sorted effective global roles and permissions |
| GET /access/permissions | access.permissions.read; paginated catalogue |
| GET /access/roles | access.roles.read; paginated roles |
| GET /access/roles/{id} | access.roles.read; role with sorted permission codes |
| POST /access/roles | access.roles.manage; create non-system role, 201 |
| PATCH /access/roles/{id} | access.roles.manage; metadata, scope (without history), active flag |
| PUT /access/roles/{id}/permissions | access.roles.manage; atomic replacement |
| GET /access/global-assignments | access.assignments.read; pagination, user_id, role_id, status=active/revoked |
| POST /access/global-assignments | access.assignments.manage; user_id + role_code, 201 |
| POST /access/global-assignments/{id}/revoke | access.assignments.manage; reason required; retains history |
| GET /staff | staff.read; pagination, search (name), email, status, staff_identifier |
| GET /staff/{id} | staff.read; safe profile and account status |
| POST /staff | staff.create; pending account + profile, 201; no roles or activation secret |
| PATCH /staff/{id} | staff.update; profile fields only |
| POST /staff/{id}/disable | staff.deactivate; reason required; disable and revoke sessions/tokens |
| POST /staff/{id}/reactivate | staff.deactivate; disabled to active if previously activated with credentials, otherwise pending |

List responses use `{items, total, page, page_size}`; page starts at 1, default size 25, maximum 100.
Staff lists join accounts in one data query plus a count, without one query per profile.
Disabling the final active administrator fails with `ACCESS_LAST_SYSTEM_ADMIN`. Reactivation
never restores sessions; login again, or issue a new activation token for a pending account.
Global role assignments remain recorded while an account is disabled and take effect again on
reactivation; revoke assignments separately if authority should also be removed permanently.

### Administration examples

Log in using the earlier password-prompt example, retaining `$headers` with the access token.
The examples below do not print tokens:

```powershell
$base = "http://localhost:8001/api/v1"
Invoke-RestMethod "$base/access/me" -Headers $headers
Invoke-RestMethod "$base/access/permissions" -Headers $headers
Invoke-RestMethod "$base/access/roles" -Headers $headers

$staffBody = @{ email = "worker@example.com"; first_name = "Given"; last_name = "Family" } | ConvertTo-Json
$staff = Invoke-RestMethod -Method Post "$base/staff" -Headers $headers -ContentType "application/json" -Body $staffBody
Invoke-RestMethod "$base/staff?status=pending_activation&page=1&page_size=25" -Headers $headers
Invoke-RestMethod -Method Patch "$base/staff/$($staff.id)" -Headers $headers -ContentType "application/json" -Body '{"job_title":"Coordinator"}'

$role = Invoke-RestMethod -Method Post "$base/access/roles" -Headers $headers -ContentType "application/json" -Body '{"code":"staff_reader","name":"Staff Reader","scope_mode":"global"}'
Invoke-RestMethod -Method Put "$base/access/roles/$($role.id)/permissions" -Headers $headers -ContentType "application/json" -Body '{"permission_codes":["staff.read"]}'
$assignmentBody = @{ user_id = $staff.user_account_id; role_code = $role.code } | ConvertTo-Json
$assignment = Invoke-RestMethod -Method Post "$base/access/global-assignments" -Headers $headers -ContentType "application/json" -Body $assignmentBody
Invoke-RestMethod -Method Post "$base/access/global-assignments/$($assignment.id)/revoke" -Headers $headers -ContentType "application/json" -Body '{"reason":"Assignment no longer required"}'

Invoke-RestMethod -Method Post "$base/staff/$($staff.id)/disable" -Headers $headers -ContentType "application/json" -Body '{"reason":"Account access suspended"}'
Invoke-RestMethod -Method Post "$base/staff/$($staff.id)/reactivate" -Headers $headers
```

`staff_reader` above is an example custom role, not seeded programme policy. The assignment API
can assign to pending accounts, but permissions only become effective after activation.

### Development activation and logs

Email delivery is deferred. In development/test only:

```powershell
docker compose exec api python scripts/issue_activation_token.py --email worker@example.com
```

The script prints the activation token once intentionally to the local console, outside normal
application logs. Treat it as a credential: do not save it in shell history, documentation or source
control. Staging/production are refused before connecting to the database. It uses Stage 2 token
issuance, invalidating older unused tokens; only a pending account is eligible. Send it through
`POST /api/v1/auth/activate` with a chosen password and `X-CSRF-Guard: 1`; there is no public token
issuance endpoint and no automatic login. A disabled pending account needs reactivation and a
fresh token.

Structured events include STAFF_CREATED, STAFF_UPDATED, STAFF_ACCOUNT_DISABLED,
STAFF_ACCOUNT_REACTIVATED, GLOBAL_ROLE_ASSIGNED, GLOBAL_ROLE_REVOKED, ROLE_CREATED,
ROLE_UPDATED, ROLE_PERMISSIONS_CHANGED and AUTHZ_DENIED. UUID actor/target identifiers and request
IDs are logged, never names, email, passwords, hashes, tokens or submitted reason text. Assignment
revocation reasons are persisted on assignment history; disable reasons are validated but are not
persisted as an audit record in this stage. These operational logs are not immutable business audit.

See [STAGE3_VERIFICATION.md](STAGE3_VERIFICATION.md) for executed regression, concurrency,
migration, CLI, HTTP and Docker evidence. See the Stage 4 section below for location hierarchy and scoped access. Clinical work remains deferred.


## Stage 4: location hierarchy and scoped access

One `locations` table represents the administrative hierarchy and facilities. A self-referencing
parent FK makes ancestry, descendants, and authorization share one consistent structure without
attaching access scope to account or staff-profile fields. Access assignments are authority, not
employment postings. No staff-posting model, clinical fields, actual geography, programme roles,
or geography importer is included.

| Type | Allowed parent |
| --- | --- |
| state | None |
| lga | state |
| ward | lga |
| community | ward |
| facility | community, ward, or lga |

Names are trimmed, nonblank Unicode (including spaces, apostrophes and hyphens), up to 150 characters.
Codes are optional, trimmed uppercase, nonblank when supplied, and at most 100 characters. A code
is unique within its type. Names are case-insensitively unique within `(parent, type)`, including
root states. Inactive rows retain both uniqueness reservations. No official code is invented.
Ordinary PATCH accepts only name/code. Both type and parent are immutable after creation, preventing
self-parenting, cycles, and retrospective changes to historical authorization scopes. There is no
physical-delete endpoint. Reorganisation requires a separately designed future workflow.

Deactivation rejects active direct children and never cascades. Reactivation requires an active
parent. Child creation and new assignments require active target parents/locations respectively.
Existing assignments and their authority survive location deactivation; explicitly revoke the
assignment to remove access. This separates geographic lifecycle from authorization lifecycle.

Revision `4d82a91e7c06` extends `3b7c91d04e62`. It adds `locations` and
`location_role_assignments`, with UUID primary keys, RESTRICT parent/account/role/location/actor
FKs, type/root/self-parent/nonblank/code checks, case-insensitive sibling/root name indexes,
`(type,code)` uniqueness, parent/type/active indexes, and assignment user-history, role/revoked,
location/revoked indexes. An active `(account,role,location)` partial unique index prevents duplicate
grants. A constant `role_scope=location` composite FK to `roles(id,scope_mode)` enforces role scope.
Revocation records remain stored with timestamp, actor, and reason. Any assignment history in either
table blocks role scope-mode changes. Downgrading Stage 4 removes its tables/data and four permission
codes (including their role links), preserving Stage 1-3 accounts, staff, roles and global assignments.
Use downgrade only in isolated tests or an explicitly planned rollback.

Four new code-controlled permissions are seeded idempotently and granted to the ordinary global
`system_administrator` role:

- `locations.read`
- `locations.manage`
- `access.location_assignments.read`
- `access.location_assignments.manage`

`AccessService.has_permission(user_id, code, location_id=None)` remains usable outside FastAPI.
Without a location only global roles apply. With a target, active global roles or active location
roles at the target/any ancestor may grant the permission. The account must be active. Permissions
flow downward only; sibling branches and ancestors are excluded. Role deactivation, permission
replacement and assignment revocation take effect with the existing JWT. JWTs carry no authority
claims and Redis does not cache authorization. Inactive locations do not suppress existing grants.
`require_location_permission(code)` provides the reusable path-based FastAPI dependency.

PostgreSQL recursive CTEs resolve ancestry and visible descendants. UNION deduplicates overlapping
scopes and terminates even if externally corrupted data contains a cycle. Queries apply visibility
before search, counting and pagination. No entire national hierarchy is loaded into Python.
See [PostgreSQL recursive queries](https://www.postgresql.org/docs/17/queries-with.html).

State creation requires global `locations.manage`; child creation requires that permission at its
parent. Update/deactivate/reactivate require it at the target. Assignment grant and revoke require
`access.location_assignments.manage` at the target and every permission in the delegated role at
that same target. An effective global system administrator can administer all scopes. Location
roles never authorize the existing unscoped staff/role-management APIs. All administrative writes
use the existing shared transaction advisory lock and revalidate current authentication and
permission inside the transaction, covering concurrent role/location deactivation and grants.

### Stage 4 endpoints

All paths below start with `/api/v1`. Bearer authentication, standard errors and `no-store` apply.
Lists use `{items,total,page,page_size}`, default 25, maximum 100.

| Method/path | Behavior |
| --- | --- |
| GET /locations | Scoped list; type, parent_id, is_active, search (literal name substring), pagination |
| POST /locations | Create location; type, name, optional parent_id/code; 201 |
| GET /locations/{location_id} | Read authorized location |
| PATCH /locations/{location_id} | Name/code only; code may be cleared with null |
| POST /locations/{location_id}/deactivate | Reject active children; preserve assignments |
| POST /locations/{location_id}/reactivate | Reject inactive parent |
| GET /locations/{location_id}/children | Direct children; type/is_active and pagination |
| GET /locations/{location_id}/ancestors | Root-to-parent order, authorized ancestors only, paginated |
| GET /locations/{location_id}/descendants | Descendants excluding root; type/is_active and pagination |
| GET /access/location-assignments | Scoped history; user_id, role_id, location_id, status=active/revoked, pagination |
| POST /access/location-assignments | user_id, role_code, location_id; 201 |
| POST /access/location-assignments/{assignment_id}/revoke | Nonblank reason; preserves history |
| GET /access/me | Existing global roles/permissions plus deterministic location_scopes |

Ancestors outside the caller's readable scopes are omitted, so scoped breadcrumbs may be partial.
A detail's parent UUID is structural context, not permission to read that parent. The bounded,
root-specific descendants endpoint provides hierarchy exploration; no separate nested `/tree`
endpoint is needed. Assignment lists use assignment-read authority, independently of location-read.
An actor with no applicable list permission receives 403; filters within an authorized list can
return zero without disclosing hidden counts.

`/access/me` preserves `permissions` as global permissions and adds summaries like:

```json
{
  "user_id": "<account UUID>",
  "global_roles": [],
  "permissions": [],
  "location_scopes": [{
    "assignment_id": "<assignment UUID>",
    "location": {"id":"<state UUID>","type":"state","name":"Synthetic State A","code":null,"parent_id":null,"is_active":true},
    "role": {"code":"example_location_reader","name":"Example Location Reader"},
    "permissions": ["locations.read"]
  }]
}
```

### Synthetic development example

Use only on a development database. These are examples, not seeded production locations. Obtain
`$headers` through the earlier login example and use an existing worker's `$staff.user_account_id`.

```powershell
$base = "http://localhost:8001/api/v1"
$state = Invoke-RestMethod -Method Post "$base/locations" -Headers $headers -ContentType "application/json" -Body '{"type":"state","name":"Synthetic State A"}'
$lgaBody = @{ type="lga"; name="Synthetic LGA A1"; parent_id=$state.id } | ConvertTo-Json
$lga = Invoke-RestMethod -Method Post "$base/locations" -Headers $headers -ContentType "application/json" -Body $lgaBody
$wardBody = @{ type="ward"; name="Synthetic Ward A1W1"; parent_id=$lga.id } | ConvertTo-Json
$ward = Invoke-RestMethod -Method Post "$base/locations" -Headers $headers -ContentType "application/json" -Body $wardBody
$communityBody = @{ type="community"; name="Synthetic Community A"; parent_id=$ward.id } | ConvertTo-Json
$community = Invoke-RestMethod -Method Post "$base/locations" -Headers $headers -ContentType "application/json" -Body $communityBody
$facilityBody = @{ type="facility"; name="Synthetic Facility A"; parent_id=$community.id } | ConvertTo-Json
$facility = Invoke-RestMethod -Method Post "$base/locations" -Headers $headers -ContentType "application/json" -Body $facilityBody

$role = Invoke-RestMethod -Method Post "$base/access/roles" -Headers $headers -ContentType "application/json" -Body '{"code":"example_location_reader","name":"Example Location Reader","scope_mode":"location"}'
Invoke-RestMethod -Method Put "$base/access/roles/$($role.id)/permissions" -Headers $headers -ContentType "application/json" -Body '{"permission_codes":["locations.read"]}'
$body = @{ user_id=$staff.user_account_id; role_code=$role.code; location_id=$state.id } | ConvertTo-Json
$assignment = Invoke-RestMethod -Method Post "$base/access/location-assignments" -Headers $headers -ContentType "application/json" -Body $body

# After logging in as the scoped worker, use that worker's headers:
Invoke-RestMethod "$base/access/me" -Headers $workerHeaders
Invoke-RestMethod "$base/locations?type=facility&is_active=true&page_size=25" -Headers $workerHeaders
Invoke-RestMethod "$base/locations/$($facility.id)/ancestors" -Headers $workerHeaders
# As administrator, revoke; the worker's existing JWT immediately loses this grant:
Invoke-RestMethod -Method Post "$base/access/location-assignments/$($assignment.id)/revoke" -Headers $headers -ContentType "application/json" -Body '{"reason":"Example scope ended"}'
```

Operational events include LOCATION_CREATED, LOCATION_UPDATED, LOCATION_DEACTIVATED,
LOCATION_REACTIVATED, LOCATION_ROLE_ASSIGNED, LOCATION_ROLE_REVOKED and LOCATION_AUTHZ_DENIED.
Safe actor, assignment, location, target-user UUIDs and role codes provide context; names, reasons,
credentials and tokens are excluded. These logs remain separate from a future immutable audit domain.
See [STAGE4_VERIFICATION.md](STAGE4_VERIFICATION.md) for executed evidence and the acceptance checklist.
Stage 5 implementation is documented below.


## Stage 5: immutable audit trail and reference data

Migration `5e93b02f8d17` follows the inspected Stage 4 head `4d82a91e7c06`.
It adds `audit_events`, `reference_sets`, and `reference_values`, and seeds only two
permissions: `audit.read` and `reference_data.manage`. Both are linked to the existing
`system_administrator` role through normal RBAC. It does not seed reference values,
clinical lists, geography, diagnoses, treatments, outcomes, or programme assumptions.

### Persistent audit design

An audit event has a UUID, stable event code, category, outcome, optional actor-user FK,
optional paired resource type/UUID, optional location FK, request UUID, source, bounded
JSON details, and a database-generated timestamp. Actor and location FKs use RESTRICT.
Generic resource identity deliberately is not a polymorphic FK: it can identify records
in different modules without tying the audit schema to a single resource table.
Indexes cover chronological pagination, event/category/actor/location with time, resource
identity, and request correlation. Categories are authentication, staff, access, location,
reference_data and system; outcomes are success, failure and denied; sources are api,
script, worker and system. Current integrations persist successful state changes;
existing operational logs continue to cover authentication and authorization failures.

`AuditService.record_event()` requires an existing caller transaction, validates the
application event constant and details, adds and flushes the event, and never commits.
The business mutation and event therefore commit or roll back together. Failure to insert
an audit event fails the mutation. API events reuse the existing normalized request-ID
context rather than minting a second ID. Explicit script contexts use source `script` and
no HTTP request ID. Activation records the verified account as actor; bootstrap scripts
have a null actor because no authenticated user initiated them.

The `audit_events_immutable` statement trigger invokes `reject_audit_mutation()` before
UPDATE, DELETE or TRUNCATE, raising SQLSTATE 55000. It blocks normal ORM and raw SQL
mutations, including statements that match no rows. There are no HTTP audit write routes,
update timestamps, soft-delete flags, retention deletion jobs, exports or Redis cache.
This is database-enforced append-only behavior, not cryptographic tamper evidence: a
privileged database owner can change DDL or disable/drop a trigger. Production deployment
must separate schema-owner privileges from the runtime database role. PostgreSQL documents
these statement-trigger operations in [CREATE TRIGGER](https://www.postgresql.org/docs/17/sql-createtrigger.html).
A schema downgrade deliberately drops Stage 5 tables and their data; use it only against
disposable test infrastructure or with a separately reviewed backup/migration plan.

The sanitizer recursively normalizes metadata keys, rejecting password, token, secret,
authorization, cookie, refresh, credential, payload, request-body and snapshot variants.
It also rejects non-JSON values, non-finite numbers, excessive nesting and details over
8 KiB. Errors never echo rejected values. Integrated callers build minimal metadata such
as stable codes, target UUIDs and changed field names; they do not submit request bodies,
password values/hashes, JWTs, activation tokens, session cookies, or whole record snapshots.
The sanitizer is defense in depth for keys, not a detector of arbitrary secrets disguised
as benign string values. Future event producers must use the same explicit metadata policy.

Stable event constants live in `modules/audit/events.py`:

| Domain | Events |
| --- | --- |
| Staff | `STAFF.CREATED`, `STAFF.UPDATED`, `STAFF.ACCOUNT_DISABLED`, `STAFF.ACCOUNT_REACTIVATED` |
| Roles | `ACCESS.ROLE_CREATED`, `ACCESS.ROLE_UPDATED`, `ACCESS.ROLE_DEACTIVATED`, `ACCESS.ROLE_REACTIVATED`, `ACCESS.ROLE_PERMISSIONS_CHANGED` |
| Assignments/bootstrap | `ACCESS.GLOBAL_ROLE_ASSIGNED`, `ACCESS.GLOBAL_ROLE_REVOKED`, `ACCESS.LOCATION_ROLE_ASSIGNED`, `ACCESS.LOCATION_ROLE_REVOKED`, `ACCESS.SYSTEM_ADMIN_BOOTSTRAPPED` |
| Locations | `LOCATION.CREATED`, `LOCATION.UPDATED`, `LOCATION.DEACTIVATED`, `LOCATION.REACTIVATED` |
| Authentication | `AUTH.ACCOUNT_ACTIVATED`, `AUTH.PASSWORD_CHANGED` |
| Reference sets | `REFERENCE.SET_CREATED`, `REFERENCE.SET_UPDATED`, `REFERENCE.SET_DEACTIVATED`, `REFERENCE.SET_REACTIVATED` |
| Reference values | `REFERENCE.VALUE_CREATED`, `REFERENCE.VALUE_UPDATED`, `REFERENCE.VALUE_DEACTIVATED`, `REFERENCE.VALUE_REACTIVATED` |

Role lifecycle changes emit the update event and the applicable lifecycle event. Password
change records only safe metadata about session revocation. Bootstrap authentication and
administrator scripts also use the writer in their existing transactions.

### Audit read access

Global `audit.read` can read every event. A location-scoped grant can read only events
whose location lies at that grant's location or below it, using the Stage 4 scope engine.
It confers no visibility into ancestors, sibling branches, other states, or events with
no location. Global staff/role/reference changes are not given an invented location.
Location mutations and location assignments carry the affected location's UUID.

Filtering is applied in SQL before totals and pagination. Detail access uses the same
scope predicate: an unavailable/out-of-scope UUID returns 404, while a caller without
any applicable audit permission receives 403. Revocation takes effect through the
existing current-state permission engine. Lists sort by occurred_at descending and UUID
descending, with page size 25 by default and a maximum of 100. Filters are `event_code`,
`category`, `actor_user_id`, `resource_type`, `resource_id`, `location_id`, `request_id`,
`source`, `outcome`, `occurred_from`, and `occurred_to`. Date bounds are inclusive,
timezone-aware, and ordered. Both routes require an active authenticated account.

### Reference-data rules

A set has an immutable unique machine code, editable Unicode name/description, system and
active flags, and timestamps. A value has a real RESTRICT FK to its set, immutable code
unique within that set, editable Unicode label/description, nonnegative sort order,
active flag, optional validity dates, and timestamps. A value cannot move sets. Codes
must match `[a-z][a-z0-9_]{0,99}` after trimming. Date bounds must be ordered in both API
validation and PostgreSQL; they are descriptive metadata and do not automatically hide
values or introduce clinical eligibility rules. Values sort by sort_order, label, code,
and UUID. Lists use the shared bounded pagination envelope.

Any active authenticated user can read active reference sets/values, including users
without a staff profile or administrative role. Global `reference_data.manage` is required
for all changes and `include_inactive=true`; a location-scoped grant does not confer
management over these global lists. Managers can inspect inactive set details. Ordinary
readers cannot see inactive sets or their children. Deactivating a parent hides its
children without changing their individual flags; reactivation preserves those flags.
An inactive parent rejects new active children and child reactivation. Editing an existing
child's display metadata while its parent is inactive is allowed for managers.

Creation produces active, non-system sets and active values. API callers cannot set
`is_system`, change a code/parent, or patch active flags; use the dedicated lifecycle
routes. System-controlled sets **and their values** reject all API mutations, including
administrator changes, with 409; code-controlled migrations may manage them in future.
There are no physical-delete endpoints. Each successful mutation uses the shared audit
writer in the same transaction. Reference data is read from PostgreSQL, with no Redis cache.

### Stage 5 endpoints

All paths below are relative to `/api/v1`; all require Bearer authentication and use
`Cache-Control: no-store` and the standard error envelope.

| Method | Path | Access |
| --- | --- | --- |
| GET | `/audit/events` | Global or scoped `audit.read` |
| GET | `/audit/events/{event_id}` | Same scope as list |
| GET | `/reference-data/sets` | Active authenticated user |
| POST | `/reference-data/sets` | Global `reference_data.manage` |
| GET | `/reference-data/sets/{set_code}` | Active authenticated user; inactive requires manager |
| PATCH | `/reference-data/sets/{set_code}` | Global `reference_data.manage` |
| POST | `/reference-data/sets/{set_code}/deactivate` | Global `reference_data.manage` |
| POST | `/reference-data/sets/{set_code}/reactivate` | Global `reference_data.manage` |
| GET | `/reference-data/sets/{set_code}/values` | Active authenticated user |
| POST | `/reference-data/sets/{set_code}/values` | Global `reference_data.manage` |
| PATCH | `/reference-data/values/{value_id}` | Global `reference_data.manage` |
| POST | `/reference-data/values/{value_id}/deactivate` | Global `reference_data.manage` |
| POST | `/reference-data/values/{value_id}/reactivate` | Global `reference_data.manage` |

For manual API checks, obtain an access token using the existing login flow and keep it
in memory. This example creates only synthetic demonstration data:

```powershell
$base = 'http://127.0.0.1:8001/api/v1'
$headers = @{ Authorization = "Bearer $accessToken" }
$body = @{ code = 'example_list'; name = 'Example list' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$base/reference-data/sets" -Headers $headers -ContentType 'application/json' -Body $body
$body = @{ code = 'example_value'; label = 'Example label'; sort_order = 1 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$base/reference-data/sets/example_list/values" -Headers $headers -ContentType 'application/json' -Body $body
Invoke-RestMethod -Uri "$base/audit/events?category=reference_data&page_size=25" -Headers $headers
Invoke-RestMethod -Uri "$base/reference-data/sets?include_inactive=true" -Headers $headers
```

Stage 5 execution evidence, migration round trip, regression results and the complete
acceptance checklist are recorded in [STAGE5_VERIFICATION.md](STAGE5_VERIFICATION.md).
The Stage 6 identity foundation is documented below.


## CMAM Patient Identity Strategy

"Patient identity is a shared CMAM foundation. SFP/MAM will be the first fully implemented clinical component, but Patient is not an SFP-specific record."

A Patient is a durable person/child identity with an internal UUID, first/middle/last names,
optional controlled sex value, optional exact date of birth, and registration provenance.
Future CMAM episodes and component enrollments will refer to this identity for supplementary
feeding, outpatient/inpatient care, community screening and referrals. None of those clinical
workflows is implemented here.

There is no speculative universal CMAM number or patient-identifiers table. A future SFP
registration number belongs to its SFP/component enrollment, not lifelong identity.
registration_location_id records where the identity was initially created. It is neither
residence, ownership, permanent facility nor current treatment site. State, community,
outreach and other active location types can be valid registration contexts. Registration
location and registering UserAccount are immutable through ordinary PATCH.

Community/place of origin is deliberately deferred: the supplied forms do not resolve whether
it means residence, origin, catchment or service community. No address/residence field was guessed.
DOB is optional and stored as a DATE without timezone conversion. API and database checks reject
future dates against the UTC calendar date. Missing DOB stays null; no sentinel date or age-to-DOB
conversion is used. Age is time-dependent and is not permanently stored on Patient. A future
age-at-admission observation belongs to enrollment/admission.

MUAC, weight, height, WFH, oedema, admission, nutritional status, ration and treatment fields are
absent. Patient is separate from future programme records, visits and measurements.

### Provisional sex reference data

Migration 6f04c13a9e28 follows the inspected Stage 5 head 5e93b02f8d17. It creates a controlled
reference set with code sex and values male/Male and female/Female. The source basis is the
supplied Stage 6 brief's account of M/F on SFP operational forms, not an independently established
current national specification.

**PROVISIONAL — PENDING STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION**

The migration comments and stored descriptions carry this qualification. Only these two
source-derived values are seeded; no speculative sex values, caregiver taxonomy or other
clinical lists are introduced. The FK design permits future validated values without changing
Patient schema. Both null sex and null DOB are supported.

Requests use sex_code, resolved exclusively through the active, system-controlled sex set.
Arbitrary values and values from another set are rejected. Direct sex_reference_value_id input
is not accepted. PostgreSQL enforces the reference FK; set membership is validated by the service.
Existing records retain their reference representation even if a controlled migration later
deactivates a value. The normal reference-data API cannot edit this system set or its children.

Seed UUIDs are deterministic and repeat-safe. A pre-existing user-managed sex dictionary or
conflicting value identity makes migration fail and roll back rather than appropriating that data.
There is no startup seeding.

### Names and search

Display names preserve Unicode, spaces, apostrophes, hyphens and punctuation, with only outer
whitespace trimmed. Required first/last names are nonblank; middle name is optional. Display
names are bounded to 100 characters and normalized representations to 600. Control characters
are rejected; there is no English-only name regex or ASCII transliteration.

One normalization function applies Unicode NFKC, casefold, trim and whitespace collapse.
Persisted normalized columns are private to matching/search and cannot be edited through APIs.
First/last exact-name filters use these columns and indexes. General q search splits normalized
words and requires every word to occur literally in at least one name component; percent and
underscore are escaped rather than treated as wildcards. General substring search is filtered
by scope and does not promise indexed infix matching. No pg_trgm, ML or search service was added.

Patient indexes cover registration location, normalized first/last names, DOB, sex and
created_at+UUID. Caregiver indexes cover normalized first/last names and phone. Relationship
indexes support patient history and active caregiver links, with partial unique indexes
preventing duplicate active pairs and multiple active primary contacts. Foreign keys use RESTRICT.
There is no unique name/DOB/phone constraint that would incorrectly reject distinct people.

Patient lists use the shared page envelope, default 25 and maximum 100, ordered newest first
with UUID tie-breaking. Filters are q, first_name, last_name, sex_code, date_of_birth and
registration_location_id. Summaries contain identity, sex and the registration location summary.
Detail includes immutable registration actor, timestamps and up to 100 active caregiver
relationships; caregivers_has_more signals further rows available through the paginated nested API.

### Permissions and provisional scope

The migration adds patients.read, patients.create and patients.update to the normal RBAC catalog
and system_administrator, giving 18 total permissions. No programme/health-worker roles are seeded.
Global permissions work everywhere; location grants flow downward through the existing AccessService.

Stage 6 patient access is based on registration provenance only because clinical/service records
do not exist yet. Future authority may derive from screening, SFP/OTP/inpatient sites, visits,
referrals or transfers. Those semantics remain deferred and need no redesign of Patient identity.

Registration requires patients.create at an existing active registration location. Listing,
detail and caregiver reads require patients.read in the patient's scope. Identity and caregiver
changes require patients.update there. Registration at inactive locations is rejected; earlier
identity remains readable/updateable under existing grants, since provenance does not change.

Authorization is applied in SQL before search, totals, pagination and duplicate results.
Hidden/missing patient UUIDs return the same 404 once the actor has an applicable permission;
absence of any required permission returns 403. Revocation takes effect with the same JWT.
No request bodies, query strings, names, DOB or phone numbers enter generic operational logs.

### Caregivers and explicit sharing

Caregiver holds first/middle/last names and optional phone. Phone normalization removes spaces
and common separators and preserves a leading plus. No country prefix is guessed and no number
is globally unique. Shared phones and identical caregiver names are allowed.

PatientCaregiver retains its own UUID, linked time/actor, primary flag, and optional ended
time/actor/reason. Relationships end rather than being deleted. End reasons are bounded to 500
characters and are not copied into audit details. No mother/father/guardian taxonomy was invented.

A Patient can have multiple caregivers and at most one active primary contact. Creating/linking
a caregiver with is_primary_contact=true or using make-primary atomically demotes the existing
primary. Repeating make-primary for the current primary is a no-op. Ending the primary does not
promote someone else; there may be no primary contact. Ended relationships remain available through
include_ended=true. Relinking creates a new historical relationship row.

Sharing across siblings is explicit through the link endpoint. The caller needs update access to
the target Patient and read visibility to the caregiver through at least one active patient link,
or global patients.read. Guessing a caregiver UUID cannot expose it. Ending the last relationship
means only global readers can rediscover/relink that caregiver in Stage 6. No unrestricted
caregiver list/search endpoint exists and matching name/phone never automatically links records.

Editing shared caregiver identity requires update access to every actively linked Patient or
global patients.update. A cross-scope denial reveals no other patient IDs/names. Ending or
changing primary affects only the authorized patient's relationship. Historical relationships
retain their link lifecycle, not immutable snapshots of caregiver identity.

### Deterministic duplicate review

POST /patients/duplicate-check requires patients.create at the requested active location.
It returns at most 25 read-visible candidates, strongest first, with has_more when truncated.
Matching uses normalized names, exact available DOB, and active caregivers only.

| Evidence | Match |
| --- | --- |
| Same normalized first AND last name, with same non-null DOB | strong |
| Same normalized first AND last name, with matching normalized caregiver phone | strong |
| Same normalized first AND last name without either strong signal | possible |
| Same first OR last name, plus same DOB, caregiver phone, or caregiver first+last name | possible |
| Sex alone, DOB alone, caregiver evidence alone, or partial child name alone | none |

Matching middle name and sex are reported as supporting reasons. Sex never qualifies or upgrades
a candidate independently. Conflicting sex is reported as different_sex without suppressing a
name/DOB match or changing its level. Same names with different DOB remain possible unless the
independent caregiver-phone rule is also satisfied. Missing DOB does not prevent name/caregiver
matching. Punctuation and accents are retained, so this deliberately does not claim fuzzy matching.

Both strong and possible candidates require explicit review. POST /patients always reruns detection
inside its transaction; it returns 409 PATIENT_DUPLICATE_REVIEW_REQUIRED with safe, read-visible
summaries unless duplicate_review_confirmed=true. Confirmed registration creates a distinct UUID
and a minimal review audit event. Existing patients are never merged, redirected or modified by registration. Ordinary identity
corrections through PATCH are audited but do not run the registration review workflow.
A supplied bounded review note is not retained; only a note-provided flag is audited to avoid
free-text PHI in audit history.

Duplicate detection searches only the caller's legitimate patients.read scope. A create-only
caller receives no candidate identities. Hidden matches produce neither a conflict nor a hidden
count. This deliberately permits duplicates across unreadable scopes; nationwide matching needs
a separately designed privacy-preserving workflow. Confirmation applies to the current rerun,
including any additional candidates found since a preflight check. Large results are bounded
and clearly marked as truncated; this is a conservative review aid, not proof of identity.

### Transactions, concurrency and audit

Patient, optional nested caregiver, relationship and all associated audit events share one
transaction. Every subsequent mutation also fails closed on audit insertion failure. No-op
Patient/Caregiver PATCH requests do not emit update events.

Patient workflows use a shared form of the existing RBAC advisory guard; administrative changes
take that guard exclusively. Current account/session state is revalidated under the existing auth
locks. Concurrent domain writers can proceed while grants/location state stay stable during
each mutation. No Patient table lock is taken.

Registration acquires sorted transaction advisory locks on opaque hashes of normalized first-name
and last-name buckets before checking duplicates. Every supported match shares at least one such
bucket, so concurrent visible unconfirmed registrations cannot both bypass the recheck. Identity
updates lock both old and new buckets. Common names can serialize registrations; these locks
coordinate only online application writes, not arbitrary external SQL or future imports.
Patient row locks serialize relationship/primary changes. Caregiver row locks also serialize
cross-patient linking, ending and identity updates; database partial unique indexes are the final
barrier. Lock ordering is consistent: RBAC guard, actor, patient where applicable, caregiver or
sorted name buckets. See [PostgreSQL locking](https://www.postgresql.org/docs/17/explicit-locking.html).

New stable events are:
- PATIENT.CREATED
- PATIENT.UPDATED
- PATIENT.DUPLICATE_REVIEW_CONFIRMED
- CAREGIVER.CREATED
- CAREGIVER.UPDATED
- PATIENT.CAREGIVER_LINKED
- PATIENT.CAREGIVER_ENDED
- PATIENT.PRIMARY_CAREGIVER_CHANGED

These non-clinical identity events reuse the existing system audit category, with domain-specific
event codes and resource types. This preserves Stage 5 audit constraints and immutable history
across migration rollback. All carry the initiating patient's registration location, actor and
request ID. Details contain only IDs, changed field names and review flags, not names, DOB, phone,
free-text reasons or full snapshots. Downgrade removes Stage 6 identity tables and its exact seed
records/permissions, while preserving previous-stage records and immutable audit rows.

### Stage 6 endpoints

All paths below are relative to /api/v1, require Bearer authentication, and return no-store.

| Method | Path | Permission |
| --- | --- | --- |
| GET | /patients | patients.read |
| POST | /patients | patients.create at registration location |
| POST | /patients/duplicate-check | patients.create; candidates also need read visibility |
| GET | /patients/{patient_id} | patients.read |
| PATCH | /patients/{patient_id} | patients.update |
| GET | /patients/{patient_id}/caregivers | patients.read; optional include_ended and pagination |
| POST | /patients/{patient_id}/caregivers | patients.update |
| POST | /patients/{patient_id}/caregivers/link | patients.update plus caregiver visibility |
| PATCH | /patients/{patient_id}/caregivers/{caregiver_id} | patients.update over all active links |
| POST | /patients/{patient_id}/caregivers/{caregiver_id}/end | patients.update |
| POST | /patients/{patient_id}/caregivers/{caregiver_id}/make-primary | patients.update |

There are no patient/caregiver delete, merge, identifier, clinical enrollment or offline-sync APIs.
Errors use the existing safe envelope, with 401/403, hidden UUID 404, duplicate/lifecycle 409,
invalid sex 400 and request validation 422 documented in OpenAPI.

### Synthetic patient example

Use an existing active registration location and an access token from the documented login flow.
Only use synthetic data in development.

~~~powershell
$base = 'http://127.0.0.1:8001/api/v1'
$headers = @{ Authorization = "Bearer $accessToken" }
$payload = @{
    first_name = 'Synthetic'; last_name = 'Example'
    sex_code = 'female'; date_of_birth = $null
    registration_location_id = $locationId
    primary_caregiver = @{
        first_name = 'Example'; last_name = 'Contact'; phone_number = $null
    }
} | ConvertTo-Json -Depth 4
$patient = Invoke-RestMethod -Method Post -Uri "$base/patients" -Headers $headers -ContentType 'application/json' -Body $payload
Invoke-RestMethod -Uri "$base/patients?q=Synthetic%20Example" -Headers $headers
Invoke-RestMethod -Uri "$base/patients/$($patient.id)/caregivers?include_ended=true" -Headers $headers
~~~

If registration returns a duplicate-review conflict, inspect the authorized candidate summaries
and explicitly confirm only after review. Do not automatically retry every conflict with confirmation.

See [STAGE6_VERIFICATION.md](STAGE6_VERIFICATION.md) for Stage 6 evidence. Stage 7 adds the
generic CMAM programme lifecycle foundation below; it does not add a treatment workflow.

## CMAM programme architecture

The shared Patient identity is separate from each period of programme management:

~~~text
Patient
  ├── CMAM Episode 1
  │     ├── Supplementary Feeding enrollment
  │     └── Outpatient Care enrollment (can overlap)
  └── CMAM Episode 2 (after Episode 1 has closed)
~~~

Patient remains a lasting identity. A `CmamEpisode` records one overall period of CMAM care;
each `ComponentEnrollment` records participation in one component at one service location.
Changing service site or component does not rewrite Patient registration provenance or create a
new Episode automatically.

The migration seeds exactly three system-controlled structural components:

| Code | Label | Structural description |
| --- | --- | --- |
| `supplementary_feeding` | Supplementary Feeding | MAM management |
| `outpatient_care` | Outpatient Care | SAM care without medical complications |
| `inpatient_care` | Inpatient Care | SAM care with medical complications |

The supplied training material supports these names and broad purposes. They remain
**PROVISIONAL — PENDING STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION**. Descriptions are
not admission criteria or treatment guidance. No application endpoint can invent, edit or delete
components. The active component catalogue is readable by any authenticated account.

An Episode has an opening date, opening location and actor, plus optional closing date and actor.
Its status is derived from whether `closed_on` is null. A partial unique index enforces at most
one open Episode per Patient. This is a V1 structural rule subject to stakeholder validation;
episodes are closed, not reopened, and a later return may be represented by a new Episode.

Enrollments retain their start/end dates, service location and actors. Different components can
overlap in one Episode. A partial unique index allows at most one active enrollment for the same
Episode + component, while keeping ended history so that a later enrollment in that component can
be represented by another row. An Episode cannot close while any component enrollment remains
active. Ending an enrollment never closes the Episode automatically. Opening locations and new
service locations must be active; existing history remains readable after location/component
deactivation.

Programme dates are calendar `DATE` values. Episode opening cannot be future-dated; date ordering
is enforced by the lifecycle service and database constraints where the rule depends on one row.
The service checks cross-record rules such as enrollment after Episode opening and closure only
after all enrollments end.

Episode and enrollment write methods live in the internal `CmamService`. They require and join a
caller-owned SQLAlchemy transaction, flush changes and append audit events without committing.
This lets future component workflows compose Episode, enrollment, component-specific records and
audits in one transaction. Episode opens serialize on the Patient row. Enrollment starts share a
per-Episode advisory lock and use an additional per-Episode/component lock; distinct components
can start concurrently. The database partial indexes remain the final duplicate guard.

The Stage 7 service endpoints are read-only. They expose no generic Episode/enrollment create,
close, update or delete route; future component workflows will own lifecycle mutations.

| Method | Path | Access |
| --- | --- | --- |
| GET | `/api/v1/cmam/components` | Any authenticated active account |
| GET | `/api/v1/patients/{patient_id}/cmam-episodes` | `patients.read` under Patient visibility |
| GET | `/api/v1/cmam/episodes/{episode_id}` | `patients.read` for its Patient |
| GET | `/api/v1/cmam/episodes/{episode_id}/enrollments` | `patients.read` for its Patient |

### Patient visibility at service sites

`patients.read` now includes a Patient when the actor can read either the registration location
or any component enrollment service location in that Patient's CMAM history. Existing
location-descendant scope rules still apply. The same SQL predicate controls Patient list and
detail, duplicate candidates, nested caregiver reads and Episode endpoints. It is applied before
counts, search and pagination, so repeated episodes/enrollments do not duplicate Patient results
or expose inaccessible branch identities.

`patients.update` remains tied to the Patient registration location or global authority. A read
grant at an enrollment site does not grant permission to edit core identity. Caregiver identity
updates still require update authority for every active linked Patient or global authority.

The four programme audit events are `CMAM.EPISODE_OPENED`, `CMAM.EPISODE_CLOSED`,
`CMAM.COMPONENT_ENROLLMENT_STARTED` and `CMAM.COMPONENT_ENROLLMENT_ENDED`. They use the dedicated
`cmam` category and store resource IDs, actor, location, request context and safe component codes;
they do not copy Patient names or clinical information. The migration widens the existing audit
category constraint. If it is downgraded after immutable CMAM audit events exist, it preserves
`cmam` as an allowed historical category.

Stage 7 itself contains no SFP registration number, entry/exit category or clinical measurement.
Stage 8 adds only the SFP admission subset described below. No clinical thresholds or treatment
decisions are encoded. See [STAGE7_VERIFICATION.md](STAGE7_VERIFICATION.md) for Stage 7 evidence.

From `backend` in PowerShell, inspect the development database with:

~~~powershell
docker compose exec api alembic current
docker compose exec api alembic check
Invoke-RestMethod http://127.0.0.1:8001/health/ready
~~~

Do not downgrade Stage 7 against real Episode/enrollment history without a deliberate
data-retention and migration plan.

## Stage 8 — SFP Enrollment & Admission

Stage 8 adds an SFP-specific admission details row linked one-to-one to the generic
`ComponentEnrollment`. The generic enrollment remains the authority for patient (through its
Episode), SFP component, service location, admission date (`enrolled_on`), and actor. The SFP row
stores only the registration number, controlled entry category, source-form admission observations,
community context, and optional existing Patient-caregiver relationship. It does not duplicate
Patient, Episode, enrollment date, or location fields.

```text
Patient -> CmamEpisode -> ComponentEnrollment(supplementary_feeding) -> SfpAdmission
```

The admission API accepts an existing `patient_id`; it does not create or edit Patient identity.
Use the existing Patient list/search/detail and duplicate-check APIs first. Register a genuinely new
Patient through `POST /api/v1/patients`, then create the SFP admission. A user cannot create an
admission for a Patient hidden by the established `patients.read` location scope. In particular,
staff at a receiving SFP site cannot search arbitrary patients registered at another site. A future
referral/transfer policy must define a narrow cross-site sharing permission before that access can
be extended; hidden Patients must not be duplicated to work around scope. (Stage 16 defines this for OTP and stabilisation care: the
transfer slip and `transfers.read`, see "Stage 16" below. SFP has no transfer pair yet.)

The SFP APIs are:

| Method | Path | Required permission |
| --- | --- | --- |
| POST | `/api/v1/sfp/admissions` | `sfp.admissions.create` at the selected service location, plus `patients.read` visibility for the Patient |
| GET | `/api/v1/sfp/admissions` | `sfp.admissions.read` at each returned service location and `patients.read` visibility |
| GET | `/api/v1/sfp/admissions/{admission_id}` | Same record and Patient scope as list |
| PATCH | `/api/v1/sfp/admissions/{admission_id}` | `sfp.admissions.correct`, `sfp.admissions.read`, and `patients.read` |

List filters include Patient ID, enrollment ID, registration number, entry category, service
location and admission date range. Scope predicates are applied in SQL before total counts and
pagination. Reads of a linked Patient also require the existing expanded Stage 7 Patient visibility
rule. The admission API has no DELETE operation and cannot modify Patient identity, the generic
Episode/enrollment lifecycle, admission date, or service location. `GET /api/v1/reference-data/sets/sfp_entry_category/values`
returns the system-controlled category list.

Example admission request:

```json
{
  "patient_id": "<existing-patient-uuid>",
  "service_location_id": "<active-facility-uuid>",
  "admission_date": "2026-11-16",
  "sfp_registration_number": "recorded-number-as-supplied",
  "entry_category_code": "direct_new_admission",
  "age_at_admission": "4 years",
  "weight_kg": "12.375",
  "height_cm": "93.40",
  "muac_mm": 118,
  "wfh_value": "-2.250",
  "wfh_reference_standard": "who_z_score",
  "community": "Community as recorded on the treatment card",
  "community_leader_name": "Name as recorded",
  "caregiver_relationship_id": "<existing-patient-caregiver-uuid>"
}
```

Admission date is the generic enrollment start date, not a second stored date. Weight is recorded
in kilograms (`weight_kg`), height in centimetres (`height_cm`), and MUAC in millimetres
(`muac_mm`). WFH stores a decimal plus either `who_z_score` or `nchs_percent_median`; the two
scales remain distinct. WHO z-scores may be negative; no clinical cutoff is enforced. Admission age
is stored as the written text, with no conversion to months or inferred DOB. The SFP site is the
generic enrollment service location. Community and community leader are admission context, not
Patient address/identity.

The four controlled entry category codes are `direct_new_admission`,
`referral_from_inpatient_or_outpatient_care`, `referral_from_other_sfp_site`, and
`readmission_after_defaulting`. Re-admission creates a new generic enrollment and a new SFP
admission; prior records remain. The current system cannot confirm that an earlier admission
defaulted because discharge/exit tracking is deferred, so the category is recorded without
asserting that prior status.

### Permissions and auditing

Migration `8b2d7f4a1c60` adds `sfp.admissions.read`, `sfp.admissions.create`, and
`sfp.admissions.correct` to the system permission catalog. It grants these only to the existing
system administrator role; it creates no SFP role and makes no speculative assignments to other
roles. An administrator must assign the appropriate permission codes to approved location-scoped
roles after stakeholder review. Admission create/correction use the existing RBAC mutation guard
and share one transaction with Stage 7 Episode/enrollment operations, admission persistence and
audit.

Events are `SFP.ADMISSION_CREATED` and `SFP.ADMISSION_CORRECTED` in the `sfp` audit category.
Create audit details include the Patient, Episode, enrollment and entry-category IDs/codes;
correction details include changed field names and category before/after. Measurements, caregiver
names and registration numbers are not copied into audit details. If audit or admission persistence
fails, the Episode, enrollment and SFP row roll back together. Corrections cannot alter the linked
Patient or generic lifecycle.

### Provisional source mapping and open decisions

The supplied Stage 8 brief quotes the treatment-card fields and four entry categories. The referenced
training handout files themselves were not present in this repository at implementation time, so no
extra fields or policy were inferred from them. Current programme stakeholders must validate the
mapping and settle:

- Registration-number format, generation process, uniqueness scope and whether numbers are reused.
  The value is stored on each SFP admission, is not unique-constrained, and is never a Patient ID.
  The duplicate warning only compares records the actor can already read.
- Current national admission criteria, eligible groups and required admission fields. All
  anthropometric values are descriptive observations only; no admission approval/rejection or
  threshold rule runs.
- Beneficiary groups beyond the supplied child treatment-card example, especially maternal
  admissions, for which the supplied brief says the matching form is incomplete.
- Which approved facility roles receive read/create/correction permissions.
- The narrow referral/transfer permission and audit requirements needed for a receiving site to
  find an otherwise hidden Patient.
- How discharge records will establish whether a previous admission defaulted and whether that
  record should be linked to a later readmission.

Follow-up, treatment, ration, referral, discharge, inventory, outpatient/inpatient workflows,
reporting and offline synchronization remain deferred. See
[STAGE8_VERIFICATION.md](STAGE8_VERIFICATION.md) for the migration, test, Docker and acceptance
evidence. Do not downgrade Stage 8 after real admission history has been recorded without a
deliberate retention/migration plan.

## Stage 9 - SFP follow-up visits and anthropometry

Stage 9 records each follow-up as an `SfpFollowUpVisit` child of one `SfpAdmission`:

```text
Patient -> CmamEpisode -> ComponentEnrollment -> SfpAdmission -> SfpFollowUpVisit (many)
```

The visit table contains only `sfp_admission_id`, `visit_date`, `weight_kg`, `height_cm`,
`muac_mm`, `wfh_value`, `wfh_reference_standard`, `remarks`, and the shared UUID and timestamps.
It does not repeat Patient, Episode, enrollment, location, actor, or admission baseline columns.
The restrictive foreign key preserves visit history; there is no ordinary DELETE endpoint and no
unique visit-date constraint. Multiple visits may be recorded on the same date, and there is no
maximum number of visits. Histories sort by visit date, creation timestamp, then visit ID.

Measurements use the same storage precision as admission: weight `NUMERIC(7,3)` in kilograms,
height `NUMERIC(7,2)` in centimetres, integer MUAC in millimetres, and WFH `NUMERIC(7,3)` with the
distinct `who_z_score` or `nchs_percent_median` code. WFH and its reference code are paired;
negative WHO z-scores are valid, while negative physical measurements and negative NCHS
percent-of-median values are rejected. All measurement fields may be omitted, including together;
the required measurement combination is not yet defined by validated programme policy. WFH is
stored as supplied and never calculated from weight or height.

Visit date records when the visit occurred, separate from server `created_at` and `updated_at`.
Dates before admission and future dates are rejected; no monthly interval or height cadence is
enforced. The admission's original measurements remain on the nested `admission` object in both
the visit detail and visit-history responses. Corrections can change visit data and date, but never
the admission link or its baseline. A correction must include the returned `expected_updated_at`
timestamp; stale corrections receive HTTP 409.

The API is:

| Method | Path | Permission |
| --- | --- | --- |
| POST | `/api/v1/sfp/admissions/{admission_id}/visits` | `sfp.visits.create` at the enrollment service location, plus existing `patients.read` visibility |
| GET | `/api/v1/sfp/admissions/{admission_id}/visits` | `sfp.visits.read` and `patients.read` visibility |
| GET | `/api/v1/sfp/visits/{visit_id}` | `sfp.visits.read` and `patients.read` visibility |
| PATCH | `/api/v1/sfp/visits/{visit_id}` | `sfp.visits.read`, `sfp.visits.correct`, and `patients.read` visibility |

Example request:

```json
{
  "visit_date": "2026-11-16",
  "weight_kg": "12.625",
  "height_cm": "94.20",
  "muac_mm": 119,
  "wfh_value": "-1.875",
  "wfh_reference_standard": "who_z_score",
  "remarks": "Recorded as written on the treatment card"
}
```

Example response fields include `id`, `sfp_admission_id`, `visit_date`, measurements, `remarks`,
`created_at`, `updated_at`, and a nested `admission` containing Patient and enrollment context plus
admission baseline measurements. The history endpoint wraps visits in the existing paginated
response and includes that same admission context. List filters are `visit_date_from` and
`visit_date_to`.

Migration `2c9f7e4b6a10` adds `sfp_follow_up_visits` and the three system-controlled visit
permissions. The migration grants them only to the existing system administrator role; facility
role assignments require the approved role matrix. Visit create and correction use the existing
RBAC mutation guard, admission/service-location/Patient visibility scopes, and immutable audit
service. Events are `SFP.FOLLOW_UP_VISIT_CREATED` and `SFP.FOLLOW_UP_VISIT_CORRECTED`; metadata
includes record and linkage IDs, location, visit date, and changed field names. Anthropometric
values, WFH reference values, remarks, and before/after clinical values are excluded. Audit and
visit writes share one request transaction.

New visits require the linked supplementary-feeding enrollment to remain active; ended admissions
retain authorized read access to prior visits. Stage 9 does not reopen or end episodes or
enrollments. No idempotency mechanism exists in the project, so retrying a POST can create another
visit; clients should avoid blind retries. The API intentionally does not deduplicate by admission
and date because multiple same-day sessions are valid.

The source summary supplied in the Stage 9 brief maps the treatment-card Date, Weight, Height,
MUAC, WFH, and Remarks columns to these fields. The cited handout files were not present in the
repository, so no additional fields or current national clinical rules were inferred. Iron,
medicines, vaccines, EPI, rations, referrals, discharge, reminders, and supervisory checklist
workflows remain out of scope. Confirm measurement combinations and frequency, height cadence when
WFH is used, WFH standard policy, beneficiary-group differences, and facility-role assignments
with programme stakeholders. See [STAGE9_VERIFICATION.md](STAGE9_VERIFICATION.md) for actual
migration, regression, runtime, and security verification results. Do not downgrade Stage 9 after
follow-up history exists; the migration explicitly refuses to drop non-empty visit history.

## Stage 10 - SFP intervention recording and ration issues

Stage 10 records source-form intervention events and beneficiary ration issues under an existing
`SfpAdmission`. Neither record duplicates Patient identity, admission baselines, enrollment,
service location, or actor identity. These are recording functions: they do not prescribe, schedule,
recommend, calculate or approve interventions or ration quantities.

`SfpInterventionRecord` stores the linked admission, a controlled intervention category reference,
the date recorded as given/provided, and an optional short description for the `other` category.
The provisional system reference set `sfp_intervention_type` contains `vitamin_a`, `mebendazole`,
`measles_vaccination`, `epi_update`, and `other`, following the treatment-card source summary. It
contains no dosage, schedule, eligibility or treatment rules. These categories await programme
validation. The ambiguous Iron column was not interpreted or modeled.

`SfpRationIssue` stores the linked admission, distribution date, ration type as recorded, positive
Decimal quantity (`NUMERIC(14,3)`), and a separately recorded unit. Type and unit are bounded
text; there is no approved commodity catalogue or unit list. Multiple items and multiple issues on
one date are supported without a 13-week or record-count limit. Ration records do not include
anthropometric measurements and do not change stock; no inventory ledger, stock deduction or
ration calculation exists.

The API is:

| Method | Path | Permission |
| --- | --- | --- |
| POST | `/api/v1/sfp/admissions/{admission_id}/interventions` | `sfp.interventions.create` |
| GET | `/api/v1/sfp/admissions/{admission_id}/interventions` | `sfp.interventions.read` |
| GET | `/api/v1/sfp/interventions/{record_id}` | `sfp.interventions.read` |
| PATCH | `/api/v1/sfp/interventions/{record_id}` | `sfp.interventions.read` and `sfp.interventions.correct` |
| POST | `/api/v1/sfp/admissions/{admission_id}/ration-issues` | `sfp.rations.create` |
| GET | `/api/v1/sfp/admissions/{admission_id}/ration-issues` | `sfp.rations.read` |
| GET | `/api/v1/sfp/ration-issues/{record_id}` | `sfp.rations.read` |
| PATCH | `/api/v1/sfp/ration-issues/{record_id}` | `sfp.rations.read` and `sfp.rations.correct` |

All routes also enforce existing Patient visibility and service-location scope. New records require
an active supplementary-feeding enrollment and an event date on or after admission that is not in
the future. Authorized historical reads and corrections remain available after enrollment end.
Corrections use `expected_updated_at`; stale corrections return HTTP 409. There are no DELETE
routes. All six new permissions are separate and initially granted only to `system_administrator`.

Audit events are `SFP.INTERVENTION_RECORDED`, `SFP.INTERVENTION_CORRECTED`,
`SFP.RATION_ISSUE_RECORDED`, and `SFP.RATION_ISSUE_CORRECTED`. Metadata carries identifiers,
location, event/distribution date, and changed field names. Intervention descriptions, ration type,
quantity, unit, measurements, and before/after values are excluded. Business writes and audit events
share the caller-owned transaction; audit failure rolls back each mutation.

Migration `4a9e6d1c7b32` follows Stage 9 head `2c9f7e4b6a10`, adds the two record tables and
controlled intervention references, and safely refuses downgrade if either history table is
non-empty. No general idempotency mechanism exists: retrying a successful ration POST can create a
duplicate issue, and the API makes no offline or retry-safety claim.

Confirm the currently used treatment/ration forms, intervention categories, Iron-field meaning,
commodity types, quantity units, multi-item issue workflow, recipient acknowledgement, operational
verification needs, and role assignments with programme stakeholders. The [CMAM Training Module 6
handouts](https://sites.pitt.edu/~super1/Pirzado/CMAM%20Training%20Module%206-handouts%20.pdf)
provide source-form evidence, not approved current Nigerian clinical policy. See
[STAGE10_VERIFICATION.md](STAGE10_VERIFICATION.md) for migration, test, runtime and acceptance
evidence.

## Stage 11 - SFP exit recording and enrollment closure

Stage 11 adds one source-form exit record to each existing `SfpAdmission`. It maps Handout 6.7's
Discharge section: Date, Weight, Height, WFH, MUAC (mm), Length of Stay (days), and Status. Exit
weight is kg, height is cm, WFH uses the existing WHO z-score or NCHS percent-of-median value and
reference standard, and MUAC is mm. All measurements and length of stay are optional; LOS is an
integer entered from the form and is never calculated. Discharge measurements remain separate from
admission baselines and follow-up visits.

The provisional system-controlled `sfp_exit_category` reference set contains `cured`, `died`,
`defaulted`, `non_recovered`, and `referral`, with labels Cured, Died, Defaulted, Non-recovered, and
Referral. These are recording choices transcribed from the source form, not independently validated
clinical rules or discharge eligibility criteria. Current Nigerian programme use and any additional
categories require programme validation.

| Method | Path | Permission |
| --- | --- | --- |
| POST | `/api/v1/sfp/admissions/{admission_id}/exit` | `sfp.exits.create` |
| GET | `/api/v1/sfp/admissions/{admission_id}/exit` | `sfp.exits.read` |
| GET | `/api/v1/sfp/exits/{exit_id}` | `sfp.exits.read` |
| PATCH | `/api/v1/sfp/exits/{exit_id}` | `sfp.exits.read` and `sfp.exits.correct` |

The service derives Patient, Episode, enrollment, location, and actor from the authenticated
admission context. It checks Patient visibility and location scope. Creating an exit, ending only
the linked supplementary-feeding `ComponentEnrollment` through `CmamService`, and recording audit
events share the caller-owned transaction. The generic CMAM Episode and sibling enrollments remain
open. The source-form `exit_date` is the effective date stored in `ComponentEnrollment.ended_on`;
both are date values, while `created_at` and audit timestamps represent system-recorded time.
Correcting an exit date synchronizes the linked enrollment through the shared lifecycle service;
corrections never reopen an enrollment. An already-ended enrollment without an exit record returns
a conflict for reconciliation. The unique `sfp_admission_id` constraint is the final guard against
concurrent duplicates: only one request succeeds and the other receives HTTP 409. Retrying a POST
that already succeeded also returns 409 because the admission has an exit; no general offline or
retry-safe idempotency is claimed. After exit, new follow-up visits, interventions and ration
issues for that admission return 409, while authorized reads and corrections of history remain
available. A readmission uses the existing admission workflow and creates a new `SfpAdmission`.

Audit events are `SFP.EXIT_RECORDED` and `SFP.EXIT_CORRECTED`, alongside the existing generic
component-end lifecycle event. SFP exit metadata contains identifiers, location, exit date and
corrected field names. It excludes status/category values, measurements, WFH standard, LOS, and
before/after values. A stale `expected_updated_at` returns HTTP 409. No DELETE, reversal, referral
transfer, OTP/inpatient enrollment, treatment decision, or clinical discharge classification is
provided.

Programme validation remains required for: the five categories against the current Nigerian SFP
treatment card; additional statuses; mandatory measurements; manual versus calculated LOS and its
day-count convention if calculated; discharge eligibility and recovery criteria; defaulting and
non-recovery definitions; referral destination and receiving-facility records; caregiver or staff
verification; the facility role matrix; whether the generic Episode should remain open after SFP
exit; and any administrative reversal process. These pending decisions do not block recording the
source-form fields. The [CMAM Training Module 6 handouts](https://sites.pitt.edu/~super1/Pirzado/CMAM%20Training%20Module%206-handouts%20.pdf)
are a field-mapping source, not approved current Nigerian policy. See
[STAGE11_VERIFICATION.md](STAGE11_VERIFICATION.md) for migration, test, runtime, and acceptance
evidence.

## Stage 12 - OTP admission and outpatient care enrollment

Stage 12 admits an existing Patient to the existing `outpatient_care` programme component and
records the admission section of the card used at the time.

> **Superseded (Stage 15, decision D6).** Stage 12 was built on a non-Nigerian card. That card,
> its mapping documents, its fields and its value lists were removed in Stage 15; the Nigerian
> Annex 6 card is the only OTP card. The text below is kept as history of what Stage 12 built.
> The removed files are listed under "Removed sources" in
> [docs/source_forms/README.md](../docs/source_forms/README.md).

`OtpAdmission` (`otp_admissions`) belongs to exactly one `ComponentEnrollment`
(unique `component_enrollment_id`, `ON DELETE RESTRICT`). Patient, Episode, admission date
(`ComponentEnrollment.enrolled_on`) and OTP Site (`ComponentEnrollment.service_location_id`) are
derived from the enrollment and not duplicated. Patient name and sex stay on `Patient`. Stored
source fields: Registration No. (manual, no uniqueness or format), Age (months), distance to the
house in hours, referral source and referrer name, admission type, admission route, Re-Admission
(relapse) yes/no, additional information, bilateral pitting oedema grade, MUAC in **cm**, weight
kg, height/length cm, WFH as recorded text, and the admission-criteria tick boxes. MUAC is not
converted to mm, WFH is not given a reference standard or calculated, age is not converted to a
date of birth, and no threshold, SAM/MAM classification or eligibility rule exists.

System-controlled provisional reference sets, seeded with deterministic IDs and source labels:
`otp_admission_type` (New Case, Relapse, Returned Defaulter), `otp_admission_route` (From
Routine or Community Health Days, From Stabilisation Centre, Stabilisation Centre Refusal),
`otp_referral_source` (Community Volunteer, Other (neighbours etc.), Self-referred) and
`otp_bilateral_pitting_oedema` (+, ++, +++). SFP entry categories are not reused. Admission type
and route are separate optional fields because the form prints them in one "circle" row
without saying whether one or two are circled.

| Method | Path | Permission |
| --- | --- | --- |
| POST | `/api/v1/otp/admissions` | `otp.admissions.create` at the OTP Site, plus Patient visibility |
| GET | `/api/v1/otp/admissions` | `otp.admissions.read` (scoped list, paginated, filters) |
| GET | `/api/v1/otp/admissions/{admission_id}` | `otp.admissions.read` |
| PATCH | `/api/v1/otp/admissions/{admission_id}` | `otp.admissions.read` and `otp.admissions.correct` |

The three permissions are initially granted only to `system_administrator`. Creation checks
create permission at the requested OTP Site and Patient visibility (an invisible Patient is
404), then, in one caller-owned transaction, reuses the Patient's open CMAM Episode or opens one
through `CmamService.get_or_open_episode`, starts the `outpatient_care` enrollment through
`CmamService.start_component_enrollment`, inserts the admission and records the audit event.
Any failure rolls all of it back. Existing Stage 7 rules apply unchanged: one active
`outpatient_care` enrollment per Episode (a duplicate returns 409 `CMAM_ACTIVE_ENROLLMENT_EXISTS`),
no enrollment before the Episode opened, active site and component. An SFP enrollment, an
inpatient enrollment and the Episode are never ended or closed, and an SFP exit never creates an
OTP admission.

Corrections require a timezone-aware `expected_updated_at` (stale: 409
`OTP_ADMISSION_VERSION_CONFLICT`). Patient, enrollment, Episode, OTP Site, admission date and actor
are not correctable. Audit events `OTP.ADMISSION_CREATED` and `OTP.ADMISSION_CORRECTED` carry only
the admission, Patient, Episode and enrollment IDs and, for corrections, changed field names. No
names, registration numbers, measurements, reference codes, free text or before/after values are
recorded. OTP events use a new `otp` audit category: the migration widens the
`audit_events` category check constraint, as Stages 7 and 8 did for `cmam` and `sfp`, without
touching any audit row. There is no DELETE route. Downgrade refuses to run while OTP admissions
exist, and keeps `otp` allowed if OTP audit history exists.

Deferred: page 1 History, Physical Examination, Routine and Other Medications, Transfer in/out and
Home Visit sections; all of page 2 (follow-up grid, visit outcomes); Mother's Name and Mother's
Reg. No. (needs a caregiver relationship type); Region / Woreda / Kebele (no Nigerian mapping
approved). Open stakeholder decisions are listed in the mapping document and
[STAGE12_VERIFICATION.md](STAGE12_VERIFICATION.md).

## Stage 13 - OTP follow-up visit recording and correction

Stage 13 records the page 2 follow-up grid of the OTP Treatment and Follow-up Card. Each
recorded column is one `OtpFollowUpVisit` (`otp_follow_up_visits`), owned by one `OtpAdmission`
(`otp_admission_id`, `ON DELETE RESTRICT`, many visits per admission). The Patient, Episode,
enrollment and OTP Site are derived through the admission and not duplicated.

> **Superseded (Stage 15, decision D6).** The card-specific visit fields below (`week_number`,
> MUAC in cm, the WFH text, the old outcome legend and RUTF test values) were replaced in Stage 14
> and removed in Stage 15. The current visit fields are listed under Stage 14, "Nigerian
> follow-up fields". The lifecycle rule that a visit outcome has no effect still holds.

Only `visit_date` is required. It may not precede the admission date
(`ComponentEnrollment.enrolled_on`) or be in the future (400 `OTP_VISIT_DATE_INVALID`). All other
rows are optional: week marker (`week_number`, integer >= 0), bilateral pitting oedema (reuses
`otp_bilateral_pitting_oedema`), MUAC cm, weight kg, height/length cm, WFH as recorded text,
diarrhoea/vomiting/fever/cough days, temperature °C (one decimal), respiratory rate per minute,
dehydrated Y/N, anaemia / palmar pallor **as recorded text** (the form gives no Y/N for that
row), skin infection Y/N, RUTF test (`otp_rutf_test`: Passed, Failed), action needed Y/N, other
medication (free text, up to 500 characters), the examiner's name as written on the card, and
the visit outcome (`otp_visit_outcome`).

The outcome legend is seeded verbatim with deterministic IDs: OK = Continue, A = Absent,
DF = Defaulter, T = Transfer, RR = Refused referral, C = Cured, NR = Non-responder,
HV = Home visit, D = Died. Each value's description keeps the source meaning, including
"Defaulter (Absent for 2 consecutive visits and confirmed by a home visit)", and a provisional
note. **No outcome has any effect.** Recording Cured, Died, Defaulter, Transfer or any other
outcome never ends the enrollment, closes the Episode, changes the admission or Patient, or
touches SFP. There is no 16-week limit, visit cadence, schedule, defaulter detection,
weight-gain or discharge calculation. The 16 printed columns are a paper layout, so the week
marker has no upper bound, is not unique, and is not derived from or checked against dates. The
admission baseline stays on `OtpAdmission`; a user may also record a `week_number = 0` visit, but
none is created automatically and the two are not cross-checked.

| Method | Path | Permission |
| --- | --- | --- |
| POST | `/api/v1/otp/admissions/{admission_id}/visits` | `otp.visits.create` at the OTP Site |
| GET | `/api/v1/otp/admissions/{admission_id}/visits` | `otp.visits.read` (paginated, date range) |
| GET | `/api/v1/otp/visits/{visit_id}` | `otp.visits.read` |
| PATCH | `/api/v1/otp/visits/{visit_id}` | `otp.visits.read` and `otp.visits.correct` |

The three permissions are granted only to `system_administrator`; admission permissions do not
imply them. Visibility follows the OTP Site scope and Patient visibility, so an admission or visit
outside the caller's scope is 404. A new visit requires the `outpatient_care` enrollment to be
active and its Episode open (409 `OTP_VISIT_ENROLLMENT_ENDED`); corrections of existing visits
remain allowed after it ends. Corrections need a timezone-aware `expected_updated_at` (stale:
409 `OTP_VISIT_VERSION_CONFLICT`); the admission link and all linkage fields cannot be changed.
Audit events `OTP.VISIT_CREATED` and `OTP.VISIT_CORRECTED` (category `otp`) carry only the visit,
admission, Patient and enrollment IDs and, for corrections, the changed field names. They record
no date, week, measurement, finding, outcome, name or free text. There is no DELETE route.
Downgrade refuses to run while any follow-up visit exists.

## Stage 14 - Nigerian source alignment

Stage 14 aligns OTP with Nigerian sources. The authoritative source is the FMoH *National
Operational Guidelines for CMAM* (2010), whose Annex 6 is the Nigerian OTP card. The sources and
their checksums are indexed in
[docs/source_forms/README.md](../docs/source_forms/README.md). The card mapping is
[docs/source_forms/NG-OTP-Card-Annex6-mapping.md](../docs/source_forms/NG-OTP-Card-Annex6-mapping.md),
and every open clinical or programme question is in
[docs/decisions/clinical-decision-register.md](../docs/decisions/clinical-decision-register.md).
Stage 14 kept the earlier card as a frozen version; Stage 15 removed it (decision D6), so the
Nigerian card is now the only OTP card.

### BREAKING: OTP MUAC is whole millimetres

`muac_cm` (decimal string) is **removed** from every OTP admission and visit request and response.
It is replaced by `muac_mm`, a strict JSON integer ≥ 0 (decision register D3, as SFP already
does). Clients must send `"muac_mm": 114`, not `"muac_cm": "11.4"`. A string or a fractional
number is rejected with 422.

The migration converts existing values exactly (`muac_mm = muac_cm × 10`). If any stored value is
not a whole number of millimetres, the upgrade fails and lists the affected row IDs, never the
values; correct those rows first. The conversion writes no audit events. A downgrade restores
`muac_cm = muac_mm / 10`.

### Form versions

Every OTP admission has a `form_version`:

| Version | Status |
|---|---|
| `ng_fmoh_2010_annex6_otp_card` | Current and, since Stage 15, the only version |

Stage 14 also kept the earlier card as a legacy version with its own fields and value lists. Stage
15 removed that version and its error paths (decision D6); see "Stage 15" below for the current
`form_version` rules. A code that is not on a Nigerian value list is refused: 400
`OTP_REFERENCE_VALUE_INVALID`. The admission list can be filtered by `form_version`.

### Nigerian admission fields

- **Referral source** uses `ng_otp_referral_source`: Community, Self-referral, From other centre,
  From inpatient.
- **Card ticks:** `card_readmission`, `card_relapse` and `card_defaulter` are stored as ticked and
  are never derived.
- **Entry category** (Table 4.2) is separate from the ticks:
  - `entry_category_code` takes `new_case` or `old_case`.
  - `entry_subtype_code` takes a sub-type. `new_admission` and `relapse` are new cases;
    `from_stabilisation_care`, `transfer_from_other_otp` and `returned_defaulter` are old cases.
  - A mismatched pair is refused: 400 `OTP_ENTRY_CATEGORY_MISMATCH`. Neither value is derived
    from the other.
- **Oedema** uses `ng_otp_oedema_grade` (+, ++, +++).
- **Weight-for-height:** `wfh_value` with `wfh_reference_standard`, as in SFP; both must be given
  together. (`wfh_as_recorded` was removed from OTP in Stage 15.)
- **Community health worker:** `community_health_worker_name`.
- **Caregiver** identity stays linked through the Patient and is not copied onto the admission.

The fields that existed only on the earlier card (referrer name, admission type, admission
route, readmission/relapse, additional information, admission criterion "other") were removed in
Stage 15.

### Nigerian follow-up fields

- `visit_number` (≥ 1; ADM = 1; unbounded and not unique)
- `muac_mm`, `wfh_value` and `wfh_reference_standard`
- Weight loss and no change in weight (Y/N)
- Palmar pallor / anaemia (Y/N) and superficial infection (Y/N)
- RUTF test, using `ng_otp_rutf_test`: Good, Poor, Refused
- Action / medication required (Y/N), with details of up to 500 characters
- RUTF sachets dispensed (integer ≥ 0)
- Examiner initials (in `examiner_name`)
- Outcome, using `ng_otp_visit_outcome`, which keeps the card letters as labels: A = Absent,
  D = Defaulter, T = Transfer to inpatient, R = Refused inpatient care, X = Died, R = Recovered,
  NR = Non-recovered. The card uses "R" twice; the codes are distinct.

**No outcome has any lifecycle effect.**

### Admission assessment (one per admission)

`otp_admission_assessments` records page 1 of the card: history, physical examination,
immunisation, and HIV/TB. It is one-to-one with the admission (`OTP_ASSESSMENT_EXISTS` if a second
is attempted). Every field is optional, and the coded fields use the 14 `ng_otp_*` value lists in
the mapping. Nothing is scored or derived.

- Creating an assessment needs an active enrollment (409 `OTP_ASSESSMENT_ENROLLMENT_ENDED`).
- Corrections remain allowed after the enrollment ends. They use `expected_updated_at`
  (`OTP_ASSESSMENT_VERSION_CONFLICT`).

### Treatment records (many per admission)

`otp_treatment_records` stores one row per medicine, vaccination or HIV/TB treatment written on
the card:

- Medication codes (`ng_otp_treatment_medication`): amoxicillin, other antibiotic, ACT,
  vitamin A, albendazole, mebendazole, measles vaccination, cotrimoxazole prophylaxis, ART,
  TB therapy, other.
- Optional timing (`ng_otp_treatment_timing`).
- The date given. It cannot precede the admission or be in the future
  (`OTP_TREATMENT_DATE_INVALID`).
- The dosage as written.
- A drug name, which is required for `other` and refused otherwise.
- An optional link to a follow-up visit of the same admission (`OTP_TREATMENT_VISIT_INVALID`).

**Recording only:** no dose is calculated or checked, and nothing is scheduled.

### HIV status

These fields need `otp.hiv_status.read` **at the admission's site** to be read or written:

- The HIV test date and result, `on_art` and `on_cotrimoxazole_prophylaxis` on the assessment.
- Treatment records for ART and cotrimoxazole prophylaxis.

Without that permission:

- The assessment response **omits** those keys (they are not sent as null) and carries
  `hiv_status_visible: false`.
- Treatment lists leave the HIV-sensitive records out, and reading one by ID returns 404, exactly
  as for a missing record.
- Writing an HIV field, including clearing it to null, returns 403 `OTP_HIV_STATUS_FORBIDDEN`.

HIV values never appear in audit metadata, logs or error messages. Audit `changed_fields` leaves
out HIV field names. The permission is granted to `system_administrator` only (decision register
O6).

### Endpoints added

| Method | Path | Permission |
| --- | --- | --- |
| POST | `/api/v1/otp/admissions/{admission_id}/assessment` | `otp.assessments.create` (+ `otp.hiv_status.read` for HIV fields) |
| GET | `/api/v1/otp/admissions/{admission_id}/assessment` | `otp.assessments.read` |
| PATCH | `/api/v1/otp/admissions/{admission_id}/assessment` | `otp.assessments.read` and `otp.assessments.correct` |
| POST | `/api/v1/otp/admissions/{admission_id}/treatments` | `otp.treatments.create` |
| GET | `/api/v1/otp/admissions/{admission_id}/treatments` | `otp.treatments.read` (paginated; `given_on_from`, `given_on_to`, `medication_code`) |
| GET | `/api/v1/otp/treatments/{treatment_id}` | `otp.treatments.read` |
| PATCH | `/api/v1/otp/treatments/{treatment_id}` | `otp.treatments.read` and `otp.treatments.correct` |
| | `/api/v1/clinical-rule-sets/...` | see [docs/clinical-rules.md](../docs/clinical-rules.md) |

- **Scope:** OTP Site scope and Patient visibility apply as for visits. Out of scope returns 404.
- **Audit:** `OTP.ASSESSMENT_CREATED/CORRECTED` and `OTP.TREATMENT_CREATED/CORRECTED` (category
  `otp`) carry identifiers and changed field names only.
- **No DELETE route** exists.

### Clinical rule sets

`clinical_rule_sets` and `clinical_rule_values` hold versioned clinical reference values with
citations. Governance:

- Statuses are draft, provisional, approved and retired.
- Approved sets and values are immutable.
- One set per family is in force.
- Approval needs a separate permission.
- Nothing is hard-deleted.

Each value has a `rule_key` (unique in its set), a `component_code` (`outpatient_care`,
`inpatient_care`, `supplementary_feeding`, or null for all components), an optional `population`,
a typed JSON `value` and a required `source_reference`. Values are read, edited and approved by
`rule_key`.

`ng_fmoh_cmam_2010` is seeded as PROVISIONAL with 53 values from the 2010 guideline, including all
38 keys the Stage 14 brief lists. **Nothing reads them**, and a test fails if code outside the module imports it. The full design, API and
seed list are in [docs/clinical-rules.md](../docs/clinical-rules.md).

### Permissions and migration

New permissions, granted only to `system_administrator`:

- `otp.assessments.read/create/correct`
- `otp.treatments.read/create/correct`
- `otp.hiv_status.read`
- `clinical_rules.read/manage/approve` (global)

There are now 49 permissions in total.

Migration `5e7c2a91d4f3` (parent `b587906074b5`) does the following:

- Widens the audit category check with `clinical_rules`.
- Backfills `form_version`.
- Converts MUAC.
- Adds the Nigerian columns and checks, and the two OTP tables and two rule tables.
- Seeds 22 `ng_otp_*` value lists (80 values), 10 permissions and the rule set. All seeds use
  deterministic IDs, are repeat-safe and refuse conflicting data.

The downgrade refuses to run while any of these exist:

- a Nigerian-card admission, assessment or treatment;
- a visit with Nigerian-card fields;
- a MUAC value too large for the Stage 13 `muac_cm` column;
- a rule set other than the seed, a changed seed, or clinical-rule audit history.

Otherwise it restores the Stage 13 schema and data exactly.

### Reusing form versioning for SFP

SFP has no form version today, and Stage 14 does not change SFP. When the Nigerian TSFP card
arrives, SFP can reuse the same pattern without changing the OTP code:

1. Add a `form_version` column to `sfp_admissions`, backfilled to a legacy version code.
2. Declare the version constants and the field maps (fields that exist on only one card, and
   field to reference-set per version) in an SFP `forms.py`, shaped like
   `cmam_dhrs.modules.otp.forms`.
3. Validate with the same helpers: refuse fields from the other card, resolve codes against the
   record's own version, and refuse creates on a retired version.
4. Seed the TSFP value lists as new reference sets, and SFP rule values as a rule set, or as
   values with `component_code = supplementary_feeding`. The rule tables need no schema change
   for this; a test creates such a value.

### Deferred workflow inventory (Stage 14 view)

The Stage 14 inventory is superseded by the one at the end of the Stage 15 section.

## Stage 15 - OTP exit, episode closure and readmission (and D6 card removal)

Stage 15 has two parts. Part A removes the earlier non-Nigerian OTP card completely (decision D6,
2026-12-20). Part B records OTP exits, closes CMAM Episodes and links readmissions. The exit
sources are mapped in
[docs/source_forms/NG-OTP-Card-Annex6-mapping.md](../docs/source_forms/NG-OTP-Card-Annex6-mapping.md)
("Exit and readmission (Stage 15)"). Defaults chosen without a source are P1-P8, and new open items
are O25-O32, in the
[decision register](../docs/decisions/clinical-decision-register.md). Evidence is in
[STAGE15_VERIFICATION.md](STAGE15_VERIFICATION.md).

### BREAKING: earlier card removed (Part A)

- **Removed request and response fields.** On admissions: `referrer_name`,
  `admission_type_code`, `admission_route_code`, `readmission_relapse`, `additional_information`,
  `admission_criterion_other`. On admissions and visits: `wfh_as_recorded`. On visits:
  `week_number` and the other fields that existed only on the earlier card. Sending any of them now
  returns 422 (unknown field). SFP is unaffected: it never had a `wfh_as_recorded` column.
- **Removed error codes:** `OTP_FORM_VERSION_RETIRED`, `OTP_FORM_VERSION_UNSUPPORTED`,
  `OTP_FIELD_NOT_ON_FORM_VERSION`.
- **`form_version`** stays in every admission response and remains a list filter, with one
  value: `ng_fmoh_2010_annex6_otp_card`. On create it is optional and defaults to that value; any
  other value returns 400 `OTP_FORM_VERSION_INVALID`. As a list filter, another value is 422.
- **Removed value lists:** the six reference sets used only by the earlier card (23 values).
- **Removed documents:** the earlier card's PDF and its two mapping documents. They are listed under
  "Removed sources" in [docs/source_forms/README.md](../docs/source_forms/README.md) and can be
  recovered from git history (last present in commit `8fe71f6`).
- A test fails if the earlier card's version label appears anywhere outside the historical
  migrations and the Part A migration.

Migration `7c3e5d19a2b8` (parent `5e7c2a91d4f3`) drops those columns, checks and value lists. Its
upgrade **refuses** to run while any admission still carries the earlier card's version, any row
holds a value in a removed column, or any row references a removed value; the message lists row
IDs only, never values. Its downgrade restores the columns, checks and seeds exactly, with the
same deterministic IDs.

### OTP exit (Part B)

One `otp_exit_records` row per admission (unique `otp_admission_id`). The exit category uses the
new `ng_otp_exit_category` reference set, the four Table 7.2 categories (2010 guideline, p.66):

| Code | Label | Table 7.2 definition |
|---|---|---|
| `recovered` | Recovered | Meet the discharge criteria |
| `died` | Death | Died during treatment in OTP or during transit to SC |
| `defaulter` | Defaulter | Absent during three consecutive visits (declared DEFAULTER at third absence) |
| `non_recovered` | Non recovered | Did not meet the discharge recovered criteria after four months in treatment |

Transfers are not exits ("Transfers between services have not been discharged from therapeutic
care"); they are Stage 16 work. Other fields are optional: `final_visit_id` (a visit of the same
admission), `discharge_rutf_sachets`, `referred_to_sfp`, `cause_of_death_as_recorded` (died only)
and `default_reason_as_recorded` (defaulter only); a field on the wrong category returns 400
`OTP_EXIT_FIELD_NOT_ALLOWED`. The exit date may not precede the admission or the latest visit, or
be in the future (400 `OTP_EXIT_DATE_INVALID`).

**Staff choose the category.** Nothing is derived or validated from clinical rules (P1). If the
final visit's recorded outcome differs from the exit category, the exit is still saved and the
response carries a `FINAL_VISIT_OUTCOME_DIFFERS` hint. Recording a death does not change the
Patient record (P8).

In one transaction, recording an exit:

1. takes the Patient lock and the exclusive Episode lock;
2. requires an active `outpatient_care` enrollment (409 `OTP_EXIT_ENROLLMENT_ENDED`) and no
   existing exit (409 `OTP_EXIT_ALREADY_EXISTS`);
3. ends the enrollment on the exit date;
4. **closes the CMAM Episode on the exit date if no other enrollment of the Episode is active**
   (P2). If one is (for example an SFP enrollment), the Episode stays open and
   `episode_closed_by_exit` is false;
5. writes `OTP.EXIT_RECORDED`.

After an exit, new visits, assessments and treatment records are refused (409, enrollment ended);
corrections of existing records remain allowed. There is **no undo and no DELETE** (P6).

**Correction** (`expected_updated_at`, stale: 409 `OTP_EXIT_VERSION_CONFLICT`) may change the
category, date and optional fields. Changing the date also moves the enrollment end date and,
when this exit closed the Episode, the Episode close date (`CMAM.EPISODE_CLOSE_DATE_CORRECTED`).
The date may not move after a later OTP admission of the same Patient, or after an Episode
closure made by another workflow.

### Manual Episode closure

`POST /api/v1/cmam/episodes/{episode_id}/close` with body `{"closed_on": "YYYY-MM-DD"}` closes an
Episode that has no active enrollment, for example one left open after an SFP exit (O25). It
needs `cmam.episodes.close` at the Episode's opening location or an enrollment's location.
Errors: 409 `CMAM_EPISODE_ALREADY_CLOSED`, 409 `CMAM_ACTIVE_ENROLLMENTS_REMAIN`, 400
`CMAM_EPISODE_DATE_INVALID` (before the opening date, before an enrollment end, or in the
future). Closed Episodes are never reopened.

### Readmission

A new OTP admission is a new admission, in a new Episode when the earlier one is closed (P3, P4):

- Its date must be on or after the Patient's latest OTP exit date (400
  `OTP_ADMISSION_BEFORE_PREVIOUS_EXIT`); the same day is allowed (O29).
- `previous_otp_admission_id` optionally links the earlier admission (self-FK, `ON DELETE
  RESTRICT`). It must be the same Patient's admission, have an exit, and that exit must not be
  after the new admission date (400 `OTP_PREVIOUS_ADMISSION_INVALID`).
- With entry sub-type `relapse`, the linked exit must be `recovered`; with
  `returned_defaulter`, it must be `defaulter` (400 `OTP_PREVIOUS_EXIT_CATEGORY_MISMATCH`).
- The relapse and returned-defaulter time windows are **not enforced**, and the card ticks
  (`card_readmission`, `card_relapse`, `card_defaulter`) are record-only (P5, O13).

### Endpoints added

| Method | Path | Permission |
| --- | --- | --- |
| POST | `/api/v1/otp/admissions/{admission_id}/exit` | `otp.exits.create` at the OTP Site |
| GET | `/api/v1/otp/admissions/{admission_id}/exit` | `otp.exits.read` |
| GET | `/api/v1/otp/exits/{exit_id}` | `otp.exits.read` |
| PATCH | `/api/v1/otp/exits/{exit_id}` | `otp.exits.read` and `otp.exits.correct` |
| GET | `/api/v1/otp/patients/{patient_id}/admissions-history` | `otp.admissions.read` (paginated, newest first) |
| GET | `/api/v1/otp/guidance/exit` | `otp.exits.read` (global or at any location) |
| GET | `/api/v1/otp/guidance/readmission` | `otp.admissions.read` (global or at any location) |
| POST | `/api/v1/cmam/episodes/{episode_id}/close` | `cmam.episodes.close` |

- **Admission detail** includes an `exit` summary only when the caller holds `otp.exits.read` at
  the site; otherwise the key is absent.
- **History** lists the admissions the caller can read, with the Episode status, enrollment
  status, previous-admission link and `days_since_previous_exit`. The exit category appears only
  where the caller may read exits (`exit_visible`).
- **Guidance** returns rule values from the clinical rule set in force verbatim, with their
  sources and a note that they were not applied to the child. It is the only consumer of
  `clinical_rules.display.get_values_for_display` (see
  [docs/clinical-rules.md](../docs/clinical-rules.md)). It returns no values when no set is in
  force.

### Permissions, audit and migration

New permissions, granted only to `system_administrator`: `otp.exits.read/create/correct` and
`cmam.episodes.close`. There are now 53 permissions.

Audit events `OTP.EXIT_RECORDED`, `OTP.EXIT_CORRECTED` and `CMAM.EPISODE_CLOSE_DATE_CORRECTED`
carry identifiers, whether the Episode was closed, and changed field names only. They **never** carry the
exit category (it reveals a death), cause of death, default reason, any free text, clinical
values or HIV data. Manual closure records the existing `CMAM.EPISODE_CLOSED` event.

Migration `9d41f6b2c7e3` (parent `7c3e5d19a2b8`) adds `otp_exit_records`,
`otp_admissions.previous_otp_admission_id`, the exit category set (deterministic IDs, refuses
conflicting data), the four permissions and the three audit event codes. Its downgrade refuses
while any of these exist: Episodes closed by an OTP exit, readmission links, Stage 15 exit or
close-date audit history, or exit records.

### SFP is unchanged

An SFP exit still ends only the SFP enrollment and never closes the Episode (a test proves it).
Such Episodes can be closed manually. SFP could adopt automatic closing later without a schema
change by calling the same `CmamService` helpers inside its exit transaction:
`lock_for_episode_closure` up front, then `has_active_enrollment` and `close_episode` after
ending the enrollment, recording whether it closed the Episode, as `OtpExitService.create` does.
That needs a stakeholder decision first (O25).

### Deferred workflow inventory (updated for Stages 16-17)

| Stage | Workflow |
|---|---|
| 16 | Referral and transfer, transfer in and out (transfers are not exits), refusal of transfer, missing patients. |
| 17 | Applying clinical rules: classification, admission and discharge criteria, choosing or checking the exit category, relapse and returned-defaulter windows, absentee, defaulter and non-recovered detection, home-visit records and triggers, alerts and advisory warnings, RUTF ration calculation, dose checks, visit cadence. Import of the WHO 2006 weight-for-height tables (Annex 14) and z-score calculation. |
| Not scheduled | Undoing an exit or reopening an Episode (P6); a patient-level deceased status (P8); SFP automatic Episode closing (O25); relapse registration suffixes (O27); inpatient and stabilisation care (O9); SFP alignment with Nigerian sources and TSFP forms (O10); simplified approaches (O21); a community health worker register and a physical address (O5, O20); RUTF inventory and supply; tally sheets and reporting; new operational roles; offline synchronisation; frontend and PWA. |

## Stage 16 - Referral and transfer between OTP sites and stabilisation care

Staff record referrals and transfers; the system keeps the CMAM lifecycle consistent and shows the
receiving site a minimal transfer slip. It is **not** a clinical decision engine. It never
suggests or decides a transfer, never evaluates Table 4.14 or the 4-week or 7-day values, never
marks a child missing, never creates a transfer from a visit outcome or an admission from a
transfer, never creates a defaulter exit for a missing patient, never copies or generates
registration numbers, and never changes the Patient record. Defaults for the open questions are
P9-P20 in the [decision register](../docs/decisions/clinical-decision-register.md). Field mapping:
[NG-Transfer-Form-Annex11-Annex17-mapping.md](../docs/source_forms/NG-Transfer-Form-Annex11-Annex17-mapping.md).

### Movements and statuses

`modules/transfers/movements.py` holds the allowed pairs in one constant, `ALLOWED_MOVEMENTS`:

| From | To | Meaning (2010 Table 7.2, Table 5.2) | Reason list |
| --- | --- | --- | --- |
| `outpatient_care` | `inpatient_care` | Referred to inpatient | `ng_transfer_reason_to_inpatient` (Annex 11), at least one |
| `outpatient_care` | `outpatient_care` | Transfer to another outpatient unit | none: `other_reason_as_recorded` required |
| `inpatient_care` | `outpatient_care` | Transfer from SC to OTP | `ng_transfer_reason_to_outpatient` (Annex 17), at least one |

Statuses: `pending` → `arrived` / `not_arrived` / `died_in_transit` / `cancelled`;
`not_arrived` → `arrived` / `died_in_transit` / `cancelled`; `arrived`, `died_in_transit`,
`cancelled` and `refused` are final. `refused` is set only at creation, only for OTP → SC.
"Unresolved" means pending or not_arrived.

**SFP could join later** by adding one pair to `ALLOWED_MOVEMENTS` (for example
`outpatient_care` → `supplementary_feeding`), its own reason set and its own receiving call
(an SFP admission linked to the transfer, as `receive_by_admission` does for OTP). No SFP pair
exists now. OTP to SFP after recovery stays a discharge with `referred_to_sfp` (2010 p.49).

### CMAM lifecycle

- **Transfer out from OTP:** one transaction ends the OTP enrollment on the transfer date
  (`CmamService.end_component_enrollment`) and keeps the Episode open. No OTP exit is created.
  An ordinary exit, and new visits, assessments and treatments on the sent admission, are then
  refused (enrollment ended); corrections stay allowed.
- **Refusal of transfer:** saved with status `refused`; the enrollment, Episode, admission and
  visits are untouched. Several refusals per admission are allowed.
- **Receiving at an OTP:** `POST /api/v1/transfers/{id}/otp-admission` creates the OTP admission
  through the same internal writer as the ordinary path (`OtpAdmissionService.create_admission`),
  in the transfer's Episode, as entry category `old_case` with sub-type `transfer_from_other_otp`
  or `from_stabilisation_care` (Table 4.2, p.36). It sets `otp_admissions.inbound_transfer_id` and
  marks the transfer arrived with `outcome_date` = admission date. If staff closed the Episode
  after "not arrived", a new Episode is opened (closed Episodes are never reopened) and
  `new_episode_opened` says so.
- **Arrival at the SC, or at a facility not in the system:** status only; no enrollment.
- **Return from SC to OTP:** recorded under the arrived OTP → SC parent transfer; no enrollment
  ends (none exists at the SC). The origin is copied from the parent's destination.
- **Not arrived:** status only; not final.
- **Died in transit from OTP:** the OTP exit "died" is created on the sending admission, dated
  the death, and the already-ended enrollment is moved to that date, so exit date and enrollment
  end match. The exit is then corrected only through the transfer (PATCH on the exit for date or
  category returns 409 `OTP_EXIT_MANAGED_BY_TRANSFER`; its cause of death can still change).
  **From SC:** the outcome only. Either way the Episode closes on that date if no other
  enrollment is active. (Stage 17 also allows it after "not arrived" and a manual closure; see
  "Two death fixes" below.)
- **Cancel:** from OTP, `CmamService.reinstate_component_enrollment` restores the same enrollment
  (clears `ended_on` and `ended_by_user_id`, audits `CMAM.COMPONENT_ENROLLMENT_REINSTATED`); it
  refuses when the Episode is closed or another outpatient enrollment is active. It is used only
  here and has no endpoint. From SC: no enrollment change.
- **When an Episode can close:** `close_episode` refuses while a `pending` transfer exists
  (409 `CMAM_TRANSFER_PENDING`); `not_arrived` does not block a manual close. A manual close date
  may not precede the latest transfer or outcome date in the Episode.
- **Ordinary OTP admission** is refused while the open Episode has an unresolved transfer
  (409 `OTP_TRANSFER_UNRESOLVED`, which names no site).

**Lock order** in every transfer mutation: `CmamService.lock_for_episode_closure` (Patient row,
then the exclusive Episode advisory lock), then the transfer row `FOR UPDATE`, then the OTP rows,
all re-read under the lock. Partial unique indexes back this up: one unresolved transfer per
Episode, one non-cancelled non-refused transfer per source enrollment, one non-cancelled onward
transfer per parent, one admission per inbound transfer.

### Cross-site access: the transfer slip

- **Who sees what:** `transfers.read` at the destination lists and opens transfers addressed to
  that location while `pending`, `not_arrived`, `arrived` or `died_in_transit`. Refused and
  cancelled transfers, and transfers redirected elsewhere, are hidden from it (404).
  `transfers.read` at the origin sees every transfer sent from there with its outcome; for an
  SC → OTP transfer, the OTP that sent the child to the SC may see it too. A destination not in
  the system has no reader.
- **Until when:** the slip stays readable at the destination after arrival or death. Full Patient
  visibility starts only with the receiving OTP enrollment, through the existing rule;
  `visible_patient_predicate` is unchanged. The receiving site sees earlier admissions only where
  it has scope.
- **Slip contents:** transfer id, status, dates, movement, origin and destination names; the
  child's name, sex, date of birth and age at OTP admission; OTP registration number; OTP
  admission date and admission anthropometry; condition on the day of transfer; reasons;
  treatment given, comments, transport and phone-call fields; refusal or cancellation reason; and
  the routine medicines recorded for the source admission (2010 p.38: not to be repeated). For an
  SC → OTP transfer the OTP data comes from the original admission through the parent. Admission
  data and medicines are read live.
- **Never on the slip:** caregiver details, address or phone; visits, assessments or the exit
  category; earlier Episodes; links or ids that open hidden records; any HIV data. Records in
  `HIV_MEDICATION_CODES` (ART, cotrimoxazole prophylaxis) are excluded for every caller, including
  holders of `otp.hiv_status.read`, and nothing says they were left out. **Free text must not
  carry HIV status:** treatment given, comments, transport and reason texts are shown to the
  receiving site as written.
- **Audit of reading:** opening a slip when the caller cannot otherwise see the Patient writes
  `CMAM.TRANSFER_SLIP_VIEWED` inside the read transaction. This is the first GET in the system
  that writes an audit event. The list response carries only recognition fields: name, sex, age,
  registration number, origin, destination, transfer date, status and `days_since_transfer`.

### Endpoints added

| Method | Path | Permission |
| --- | --- | --- |
| POST | `/api/v1/otp/admissions/{admission_id}/transfers` | `transfers.create` at the OTP Site |
| POST | `/api/v1/otp/admissions/{admission_id}/transfer-refusals` | `transfers.create` at the OTP Site |
| POST | `/api/v1/transfers/{transfer_id}/return-to-otp` | `transfers.create` at the SC or at the OTP that sent the child |
| GET | `/api/v1/transfers` | `transfers.read` (origin or destination; filters `direction`, `status`, `patient_id`, `transfer_date_from/to`; paginated, scoped before counting) |
| GET | `/api/v1/transfers/{transfer_id}` | `transfers.read` (the slip) |
| PATCH | `/api/v1/transfers/{transfer_id}` | `transfers.correct` at the origin (or the sending OTP for an SC return); `expected_updated_at` |
| POST | `/api/v1/transfers/{transfer_id}/otp-admission` | `transfers.receive` and `otp.admissions.create` at the destination |
| POST | `/api/v1/transfers/{transfer_id}/arrival` | `transfers.receive` at the destination, or `transfers.record_outcome` at the origin |
| POST | `/api/v1/transfers/{transfer_id}/not-arrived` | `transfers.record_outcome` at the origin, or `transfers.receive` at the destination |
| POST | `/api/v1/transfers/{transfer_id}/death-in-transit` | `transfers.record_outcome` at the origin (+ `otp.exits.create` from OTP) |
| POST | `/api/v1/transfers/{transfer_id}/cancel` | `transfers.record_outcome` at the origin |
| GET | `/api/v1/otp/guidance/transfer` | `transfers.read` (global or at any location) |

There is no DELETE. Every route returns 401 without a session, 403 when the permission is held
nowhere and 404 outside scope (existence is not revealed). The OTP admission detail gains
`inbound_transfer_id` and a `transfers_out` summary, and the admissions history gains
`transfers_visible`, `transfer_in` and `transfers_out`. Both appear only where the caller holds
`transfers.read` at the admission's site.

**Correction** (PATCH): transfer date, reasons, condition, text fields, follow-up visit; the
destination only while unresolved; the arrival date of an SC or unregistered arrival; `died_on`.
Status, movement, Episode, source enrollment and parent are not correctable. Correcting the
transfer date moves the enrollment end (unless it now follows a death in transit); correcting
`died_on` moves the exit date, the enrollment end and, when that death closed the Episode, its
close date. An arrival received by an OTP keeps `outcome_date` = admission date.

**New error codes:** `TRANSFER_NOT_FOUND` (404); `TRANSFER_DATE_INVALID`,
`TRANSFER_REASON_INVALID`, `TRANSFER_DESTINATION_INVALID`, `TRANSFER_FOLLOW_UP_VISIT_INVALID`,
`TRANSFER_ENTRY_MISMATCH`, `TRANSFER_FIELD_NOT_ALLOWED`, `OTP_INBOUND_ENTRY_MISMATCH` (400);
`TRANSFER_ENROLLMENT_ENDED`, `TRANSFER_ALREADY_RECORDED`, `TRANSFER_STATUS_INVALID`,
`TRANSFER_PARENT_INVALID`, `TRANSFER_EPISODE_CLOSED`, `TRANSFER_OTP_ENROLLMENT_ACTIVE`,
`TRANSFER_RECEIVE_NOT_ALLOWED`, `TRANSFER_RECEIVE_BY_ADMISSION`, `TRANSFER_VERSION_CONFLICT`,
`CMAM_TRANSFER_PENDING`, `CMAM_ENROLLMENT_NOT_ENDED`, `CMAM_ACTIVE_ENROLLMENT_EXISTS`,
`OTP_TRANSFER_UNRESOLVED`, `OTP_EXIT_MANAGED_BY_TRANSFER` (409). The hint code
`VISIT_OUTCOME_DIFFERS` is returned, never raised, when the linked visit's outcome is not
"transferred_to_inpatient" (or "refused_inpatient_care" for a refusal).

### Permissions, audit and migration

New permissions, granted only to `system_administrator`: `transfers.read`, `transfers.create`,
`transfers.receive`, `transfers.record_outcome`, `transfers.correct`. There are now 58
permissions, 29 reference sets and 110 reference values.

New audit events, all in the `cmam` category: `CMAM.TRANSFER_RECORDED` (transfers and refusals),
`CMAM.TRANSFER_OUTCOME_RECORDED` (arrived, not arrived, died, cancelled),
`CMAM.TRANSFER_CORRECTED`, `CMAM.TRANSFER_SLIP_VIEWED` and
`CMAM.COMPONENT_ENROLLMENT_REINSTATED`. Existing enrollment, Episode, OTP admission and OTP exit
events are reused. Metadata holds ids (transfer, Patient, Episode, enrollment, admission,
location) and changed field names only. It **never** holds the status or outcome (it can reveal
a death or refusal), reasons, measurements, medicines, facility names as written, free text or
HIV data. Every mutation and its audit events commit together.

Migration `e3a8c51f7d29` (parent `9d41f6b2c7e3`) creates `component_transfers` and
`component_transfer_reasons`, adds `otp_admissions.inbound_transfer_id` (unique, FK RESTRICT,
server-set), seeds the two reason sets (10 values, deterministic ids, conflict-checked) and the
five permissions. It changes no existing data and writes no audit events. Its downgrade refuses
while any inbound admission link, Episode closed by a transfer outcome, Stage 16 audit event or
transfer record exists, naming the kind of data only. The `inbound_transfer_id` foreign key is
declared `use_alter` because `component_transfers`, `otp_admissions` and
`otp_follow_up_visits` reference each other.

### Deferred workflow inventory (updated for Stage 17; superseded by the Stage 17 section)

| Stage | Workflow |
| --- | --- |
| 17 | Applying clinical rules (as listed for Stage 15), including absentee, defaulter, missing-patient and home-visit work. It can rely on: transfer statuses and dates, `days_since_transfer`, `not_arrived` as a staff fact, refusals with their referral date, and the 7-day and 4-week guidance values. It must not reinterpret a pending transfer as an absence. |
| Not scheduled | Inpatient admission, care and discharge, and refusal of SC → OTP transfer (2016 p.80); children sent to SC before any OTP admission (O33); a facility-service register (O34); SFP transfer pairs; notifications and messaging; printing the slip; the Annex 9 report (O39); HIV information on transfer (O36); plus the Stage 15 "not scheduled" list. |

## Stage 17 - Absentees, defaulters, missing patients and home visits

Staff record absences, home visits, defaulter confirmation and deaths learned later; the system
keeps the records consistent and shows plain facts. It is **not** a follow-up engine. It never
records an absence for a missed session, never marks a child as absentee, defaulter or missing,
never compares a count or a date with 2, 3, 7, 14 or 21 or with the 2-month window, never
suggests or requests a home visit (not even from a visit outcome), never fills
`defaulter_confirmed_on`, never creates or changes an exit, and never changes the Patient
record. Defaults for the open questions are P21-P30 in the
[decision register](../docs/decisions/clinical-decision-register.md). Source mapping:
[NG-Follow-Up-Home-Visit-mapping.md](../docs/source_forms/NG-Follow-Up-Home-Visit-mapping.md).

### Two death fixes (Stage 16 behaviour changed)

- **Death in transit after a manual closure (P29, answers O38 pending MO).** After "not
  arrived", staff may close the Episode manually; the death can now still be recorded on that
  transfer. It is refused (409 `TRANSFER_DEATH_NOT_ALLOWED`, naming no record or site) when the
  Patient has another Episode opened on or after this Episode's opening date: the child reached
  care again. From OTP the existing "died" exit is created and the enrollment end moves to the
  date of death; from the SC the outcome only. The Episode **stays closed and is never
  reopened**. Its close date moves to the date of death only when the death is later than the
  closure (`CmamService.correct_episode_close_date`, after the enrollment end has moved); an
  earlier death leaves it. `episode_closed_by_exit` and `episode_closed_by_outcome` stay false.
  Correcting `died_on` follows the same rule: the close date moves later when needed, never
  earlier. A death on a transfer that is not `not_arrived` in a closed Episode keeps the Stage 16
  refusal (`TRANSFER_EPISODE_CLOSED`).
- **Why a marker column.** An SFP exit never closes an Episode, so today a closed Episode with a
  `not_arrived` transfer was closed manually. But a manual close after an SFP exit looks the same
  in the data, and a later correction of `died_on` must know whether the death was recorded
  after a closure. The server-set boolean `component_transfers.death_recorded_after_closure`
  says so (check: only on `died_in_transit` rows not closed by the outcome). It is not in any
  request or response.
- **Date of death and absences (P30).** For the exit category "died" the date is compared only
  with the latest visit whose outcome is not `absent` or `defaulter`: a child may have died
  before the absences were recorded. Other categories keep the Stage 15 rule (not before the
  latest visit). A correction that changes the category to or from "died" re-validates the final
  date against the final category, even when `exit_date` is not in the request. Transfer dates
  keep their rules.

### Absences and attendance facts

`POST /api/v1/otp/admissions/{id}/absences` (`otp.visits.create`) takes `absence_date` and an
optional `visit_number` and writes an ordinary `otp_follow_up_visits` row with outcome `absent`
(Annex 6 "A= absent") through the same internal function as the visit endpoint, with the same
rules (active enrollment, not before admission, not in the future). It returns 409
`OTP_VISIT_DATE_TAKEN` when the admission already has a visit on that date, checked under the
admission row lock. It is audited as `OTP.VISIT_CREATED` and corrected with the visit PATCH. The
ordinary visit endpoint is unchanged (it still allows several visits on one date).

Attendance facts are computed on read by one shared query (`modules/otp/attendance.py`) and
stored nowhere:

- A visit counts as **attended** unless its outcome is `absent`, `defaulter` or `died`; a visit
  with no outcome counts as attended.
- `last_attended_on`: the latest of the admission date and the attended visit dates.
- `recorded_consecutive_absences`: the number of distinct dates after `last_attended_on` with
  outcome `absent` or `defaulter`. A date with both an attended visit and an absence counts as
  attended. **A count of 0 does not mean the child attended:** a missed session nobody recorded
  is not counted.
- `last_recorded_absence_on`; `days_since_last_attended` (null once the enrollment has ended);
  `enrollment_status`.
- Facts belong to one OTP admission and restart with the next one; days in transit are not
  absences. `GET /api/v1/otp/admissions/{id}/attendance` (`otp.visits.read`) returns them.

Example: admitted 3 March; visits 10 March absent, 17 March (no outcome), 24 March absent twice,
31 March defaulter → `last_attended_on` 17 March, 2 consecutive absences, last absence 31 March.

### Follow-up list

`GET /api/v1/otp/follow-up-list` (`otp.visits.read`), scoped by the enrollment's service
location **before counting**. Only children with an **active** `outpatient_care` enrollment in an
**open** Episode appear. A transferred child has an ended enrollment, whatever the transfer
status (pending, not arrived, arrived, died), so is never listed: transferred children are not
absentees or defaulters. After a cancelled transfer the restored enrollment appears again; after
a receipt only the receiving site lists the child, with facts counted from the new admission.
Exited children never appear. **Missing patients** come from
`GET /api/v1/transfers?status=not_arrived` and are followed up by the sending site (P27).

Filters, all chosen by the caller (the server has no threshold): `service_location_id`,
`min_recorded_consecutive_absences`, `last_attended_before`, `has_open_home_visit` (needs
`otp.home_visits.read` somewhere, else 403). Order: oldest `last_attended_on` first, then the
admission id. Items carry the child's name and sex, registration number, site, admission date,
the facts, the card's community health worker name, and `open_home_visit_id` only where the caller
holds `otp.home_visits.read` at that site (`home_visits_visible`). No phone or caregiver.
**Query cost:** the list runs a fixed number of statements whatever the page size (two for the
data: count and page, with the facts as a grouped subquery joined once), plus the access checks;
measured equal for 5 and 50 rows by a test.

### Home visits

Tables `otp_home_visits`, `otp_home_visit_reasons` (at least one, `ng_home_visit_reason`) and
`otp_home_visit_absence_reasons` (optional, completed visits only, `ng_non_attendance_reason`).
Any OTP admission may have one, whatever its state (P25). At most one `requested` visit per
admission (partial unique index, and the admission row lock). Volunteers do not use the system:
a user records the volunteer's or worker's name and what they reported (P26).

| Status | Fields |
| --- | --- |
| `requested` | `requested_on` (≥ admission date, not future), reasons, optional note, assignee name, optional links to a transfer from this admission (an SC return through its parent; not cancelled or refused) and to a visit of the same admission |
| `completed` | plus `visited_on` (≥ `requested_on`, not future), `visited_by_name_as_recorded`, `child_status` (`alive`, `died`, `not_known` when nobody was found), optional findings, agreed plan, reasons for not attending |
| `cancelled` | plus `cancelled_on` and `cancellation_reason_as_recorded` |

`death_of_child` as a reason for not attending requires `child_status` `died` (400). A home visit
**changes nothing else** (P28): no enrollment, exit, transfer, visit or Patient. When
`child_status` is `died` the detail carries one **hint**, computed on read and never stored or
audited: `RECORD_OTP_EXIT_DIED` (enrollment still active), `RECORD_DEATH_IN_TRANSIT` (a transfer
from this admission is unresolved) or `RECORD_DEATH_REPORT` (a defaulter exit without an active
death report). Nothing is performed.

**Contact:** the detail shows the child's name and the current primary caregiver's name and phone,
read live, to a caller who can read the Patient through the existing rule. Lists never carry a
phone or caregiver. No address is stored (O20). `visible_patient_predicate` is unchanged.

### Defaulter confirmation, death reports and the defaulter list

- **Confirmation (P23):** `otp_exit_records.defaulter_confirmed_on`, only on a defaulter exit, on
  create or exit PATCH (null clears it). Not before `last_attended_on`, not in the future; it may
  precede the exit date. The exit view shows `defaulter_confirmation`: `confirmed`,
  `unconfirmed` or null (other categories). A home visit finding the child alive never fills it.
- **Death report (P24):** `otp_exit_follow_up_reports`, a death learned after a defaulter exit.
  The exit, enrollment, Episode and Patient do not change. `learned_on` (≥ exit date, not
  future), optional `died_on` (≥ last attendance, ≤ `learned_on`, may precede the exit date),
  cause as recorded, optional link to a completed home visit of the same admission that found the
  child dead. Only on a defaulter exit with no confirmation date; refused with 409
  `OTP_EXIT_FOLLOW_UP_NOT_ALLOWED` (naming nothing) when the Patient has another OTP or SFP
  admission dated on or after the exit date. At most one active report per exit; a withdrawn
  report stays readable in the exit detail (`withdrawn_death_reports`) and a new one may then be
  recorded. While a report is active, PATCH of the exit's category, date or confirmation returns
  409 `OTP_EXIT_FOLLOW_UP_ACTIVE`, and the cited home visit keeps `child_status` `died`. An
  **error** in the exit is still corrected with the exit PATCH (defaulter → died); **later news**
  is a death report. A report never blocks a new admission; staff withdraw it if the child comes
  back. The closure lock order (`lock_for_episode_closure`) is taken first.
- **Defaulter list:** `GET /api/v1/otp/defaulters` (`otp.exits.read`, scoped before counting).
  Filters `service_location_id`, `exit_date_from/to`, `confirmation`, `death_reported`. Items:
  ids, name, sex, registration number, site, exit date, `days_since_exit` (a plain number; never
  compared with the 2-month window), reason as recorded, confirmation, `death_reported`, the
  latest home visit (date and status) only with `otp.home_visits.read` at the site, and
  `returned_admission_id` only when a later admission linked through `previous_otp_admission_id`
  is readable by the caller.
- The admissions history gains `defaulter_confirmation` and `death_reported` where the exit is
  visible.

### Endpoints added

| Method | Path | Permission |
| --- | --- | --- |
| POST | `/api/v1/otp/admissions/{admission_id}/absences` | `otp.visits.create` |
| GET | `/api/v1/otp/admissions/{admission_id}/attendance` | `otp.visits.read` |
| GET | `/api/v1/otp/follow-up-list` | `otp.visits.read` (+ `otp.home_visits.read` for the home-visit fields and filter) |
| POST | `/api/v1/otp/admissions/{admission_id}/home-visits` | `otp.home_visits.create` (request, or completed in one step) |
| GET | `/api/v1/otp/admissions/{admission_id}/home-visits` | `otp.home_visits.read` |
| GET | `/api/v1/otp/home-visits` | `otp.home_visits.read` (filters `status`, `service_location_id`, `requested_from/to`, `reason_code`) |
| GET | `/api/v1/otp/home-visits/{home_visit_id}` | `otp.home_visits.read` |
| POST | `/api/v1/otp/home-visits/{home_visit_id}/result` | `otp.home_visits.create` (only from requested) |
| POST | `/api/v1/otp/home-visits/{home_visit_id}/cancel` | `otp.home_visits.create` (only from requested) |
| PATCH | `/api/v1/otp/home-visits/{home_visit_id}` | `otp.home_visits.correct`; `expected_updated_at` |
| GET | `/api/v1/otp/defaulters` | `otp.exits.read` |
| POST | `/api/v1/otp/exits/{exit_id}/death-report` | `otp.exits.create` |
| PATCH | `/api/v1/otp/exits/{exit_id}/death-report` | `otp.exits.correct`; `expected_updated_at` |
| POST | `/api/v1/otp/exits/{exit_id}/death-report/withdraw` | `otp.exits.correct`; `expected_updated_at` |
| GET | `/api/v1/otp/guidance/follow-up` | `otp.visits.read` |

There is no DELETE. Every route returns 401 without a session, 403 when the permission is held
nowhere and 404 outside scope. Home-visit corrections cover dates, reasons, names, texts,
`child_status` and links, never the status or admission; fields of another status are refused
(400 `OTP_HOME_VISIT_FIELD_NOT_ALLOWED`). The follow-up guidance shows
`otp.absence.home_visit_after_consecutive`, `otp.defaulter.consecutive_absences`,
`otp.home_visit.criteria`, `otp.missing_patient.transfer_days` and
`otp.returned_defaulter.window_months` verbatim; the fixed note now also says that the system
does not record or count absences against them, mark a child, or request a home visit.

**New error codes:** `OTP_HOME_VISIT_NOT_FOUND`, `OTP_EXIT_FOLLOW_UP_NOT_FOUND` (404);
`OTP_HOME_VISIT_DATE_INVALID`, `OTP_HOME_VISIT_LINK_INVALID`, `OTP_HOME_VISIT_REASON_INVALID`,
`OTP_HOME_VISIT_FIELD_NOT_ALLOWED`, `OTP_EXIT_CONFIRMATION_DATE_INVALID`,
`OTP_EXIT_FOLLOW_UP_DATE_INVALID`, `OTP_EXIT_FOLLOW_UP_HOME_VISIT_INVALID` (400);
`OTP_VISIT_DATE_TAKEN`, `OTP_HOME_VISIT_ALREADY_REQUESTED`, `OTP_HOME_VISIT_STATUS_INVALID`,
`OTP_HOME_VISIT_VERSION_CONFLICT`, `OTP_EXIT_FOLLOW_UP_NOT_ALLOWED`, `OTP_EXIT_FOLLOW_UP_EXISTS`,
`OTP_EXIT_FOLLOW_UP_ACTIVE`, `OTP_EXIT_FOLLOW_UP_VERSION_CONFLICT`, `TRANSFER_DEATH_NOT_ALLOWED`
(409; `OTP_HOME_VISIT_FIELD_NOT_ALLOWED` is 409 when an active death report cites the visit).

> **Warning: free text must never carry HIV status.** Home-visit notes, findings, plans,
> cancellation reasons and causes of death are shown as written to every reader of the record.

### Permissions, audit and migration

New permissions, granted only to `system_administrator`: `otp.home_visits.read`,
`otp.home_visits.create`, `otp.home_visits.correct`. There are now 61 permissions, 31 reference
sets and 127 reference values.

New audit events (category `otp`): `OTP.HOME_VISIT_RECORDED` (request or one-step record),
`OTP.HOME_VISIT_UPDATED` (result or cancellation), `OTP.HOME_VISIT_CORRECTED`,
`OTP.EXIT_FOLLOW_UP_RECORDED`, `OTP.EXIT_FOLLOW_UP_CORRECTED`, `OTP.EXIT_FOLLOW_UP_WITHDRAWN`.
Absences reuse `OTP.VISIT_CREATED`; confirmation changes reuse `OTP.EXIT_CORRECTED`. Metadata holds
ids and, for home-visit corrections, changed field names only. It **never** holds the child's
status, the home-visit status, reasons, dates of death, caregiver details, names as written,
free text or HIV data. Death-report corrections carry ids only (no field names, since `died_on`
or `cause_of_death_as_recorded` would reveal the subject). An audit reader cannot tell from the
event code, resource type (`otp_home_visit`, `otp_exit_follow_up_report`) or metadata that a
child died. New GET routes write no audit event. Every mutation and its audit events commit
together (a rollback test per mutation).

Migration `b6d2e8f4a913` (parent `e3a8c51f7d29`) creates the four tables, adds
`otp_exit_records.defaulter_confirmed_on` and `component_transfers.death_recorded_after_closure`
(server default false, with its check constraint), seeds the two reason sets (17 values,
deterministic ids, conflict-checked) and the three permissions. It changes no existing data and
writes no audit events. Its downgrade refuses, naming the kind of data only, while any death
report, home visit, confirmation date, death recorded after a closure, died exit dated before a
recorded visit (which the Stage 16 rule would have refused), or Stage 17 audit event exists.

### Deferred workflow inventory (updated for Stage 18)

| Stage | Workflow |
| --- | --- |
| 18 | Done in Stage 18 as advisory warnings (see below). Still not done: choosing or checking the exit category, relapse and returned-defaulter windows, dose checks and numeric z-score calculation. |
| Not scheduled | A session calendar, expected visit dates and 2-weekly schedules (O40, O41); a volunteer register (O5); a physical address (O20); notifications and messaging; offline use; printing; monthly and change-of-category reports (O45); inpatient defaulters; new operational roles; plus the Stage 16 "not scheduled" list. |

## Stage 18 - Advisory warnings and weight-for-height

Read-only warnings that compare the recorded OTP data with the provisional Nigerian guideline
values (rule set `ng_fmoh_cmam_2010`), and a weight-for-height lookup from the printed 2010
Annex 14 tables. **Staff decide.** A warning never records, changes or blocks anything. It never
ticks a card field or fills `wfh_value`, `weight_loss` or `no_weight_change`, and never requests
a home visit, transfer or exit. It never names or suggests an exit category, never marks a child
absentee, defaulter, missing, recovered or non-recovered, and never compares absences with any
limit. Warnings are computed on every read and are not stored, acknowledged or audited (P31).
Defaults for the open questions are P31-P46 in the
[decision register](../docs/decisions/clinical-decision-register.md). Source mapping:
[NG-Warnings-WFH-mapping.md](../docs/source_forms/NG-Warnings-WFH-mapping.md). Rule access:
[clinical-rules.md](../docs/clinical-rules.md).

### Endpoints added

| Method | Path | Permission |
| --- | --- | --- |
| GET | `/api/v1/otp/weight-for-height?sex=&height_length_cm=&weight_kg=` | `otp.admissions.read`, globally or at any location (global data, like guidance) |
| GET | `/api/v1/otp/admissions/{admission_id}/warnings` | `otp.visits.read`, with the admission's existing scope and visibility |

Both return 401 without a session and 403 when the permission is held nowhere; the warnings
route returns 404 for an admission outside scope or unknown. The lookup takes no patient id and
rejects unknown parameters (422). Neither route writes anything or an audit event. There are now
107 OpenAPI paths and still no DELETE.

**Weight-for-height lookup.** Height is rounded to 0.1 cm (half up), then to the nearest 0.5 cm
as 2016 p.11 prints; up to 84.5 cm uses the length part, from 85 cm the height part. It returns
the band (`below_minus_3`, `minus_3_to_minus_2`, `at_minus_2`, `above_minus_2`), the rounded
height, the position assumed, the three printed weights, the table rule key, the rule set code
and status, and the source reference. Outside 55–115 cm, with sex missing, or with no table in
force, there is no band and `reason` says why (`outside_table`, `sex_missing`,
`no_rule_value`). It never extrapolates or assumes sex and computes no z-score (P32–P34). The
same pure function (`modules/otp/wfh.py`) serves the warnings.

**Warnings response** (`OtpWarnings`): `otp_admission_id`, `enrollment_status`,
`evaluated_on`, `rule_set_code`, `rule_set_status`, a fixed `note` (provisional checks; staff
decide; no warning does not mean the child is well; some signs are not checked), `facts` (weeks
since admission, the weight series with changes, the latest gain in g/kg/week, the latest WFH
band with its height date, the Table 4.9 ration for the latest weight), `warnings` (each with
`code`, `action`, `message`, `values`, `rule_keys`, `source_reference`, `flags`),
`cannot_be_checked` (code and reason: `missing_data`, `not_visible` or `no_rule_value`),
`checked_without_warning` (codes) and `not_covered` (the fixed list of printed criteria the card
cannot record). Items are ordered by action (`refer_sc`, `home_visit`, `investigate`,
`admission_check`, `discharge_check`, `record_check`, `information`), then by code. For an ended
enrollment the lists are empty, `facts` is null and the note says ended care is not evaluated.

Checks (every code, its source row and its limits are in the mapping document):

- **Progress:** `WEIGHT_LOSS_HOME_VISIT`, `WEIGHT_LOSS_REFER`, `STATIC_WEIGHT_HOME_VISIT`,
  `STATIC_WEIGHT_REFER`, `BELOW_ADMISSION_WEIGHT`, `WEEK3_BELOW_ADMISSION_WEIGHT`,
  `OEDEMA_ONSET`, `OEDEMA_WEEK3`, `LOW_WEIGHT_GAIN`, `FROM_SC_FIRST_WEEK`, `REFUSED_SC`,
  `FOUR_WEEKS`, `TWELVE_WEEKS`.
- **Latest visit:** `TEMPERATURE`, `RESPIRATORY_RATE`, `PALLOR_WITH_FAST_BREATHING`,
  `APPETITE_TEST`, `DEHYDRATED`.
- **Admission:** `ADMISSION_CRITERIA_NOT_MET`, `OEDEMA_GRADE_3`, `MARASMIC_KWASHIORKOR`,
  `AGE_BELOW_6_MONTHS`, `WEIGHT_BELOW_MINIMUM`, `ADMISSION_COMPLICATION`,
  `VITAMIN_A_WITH_OEDEMA`.
- **Discharge:** one `DISCHARGE_CRITERIA` item listing each Table 4.16 criterion as `met`,
  `not_met`, `cannot_be_checked` or `staff_judge`.
- **Record checks:** `WEIGHT_TICK_DIFFERS`, `WFH_DIFFERS`, `CRITERION_TICK_DIFFERS`,
  `RESPIRATION_BAND_DIFFERS`. The recorded value always stays as written (P46).

**Visibility (P45).** A caller who may read the admission's visits sees the warnings. Checks that
need the admission assessment (`otp.assessments.read`), treatment records
(`otp.treatments.read`) or transfers (`transfers.read`) at the admission's site are listed as
`not_visible` by check code only. HIV fields and HIV treatment records are never read or used,
also for a caller who may read HIV status, and are not listed as missing.

**No thresholds in code.** Every limit comes from a rule value read through
`clinical_rules.evaluation.get_values_for_evaluation` (the second permitted rule reader; its
only consumer is `modules/otp/warning_service.py`). A missing set, key or value of the wrong type
makes the check `cannot_be_checked` / `no_rule_value`; there is no fallback. The pure modules
`warning_checks.py` and `wfh.py` contain only named unit and rounding constants
(`tests/unit/test_stage18_static.py`). The attendance, follow-up, home-visit, exit and transfer
modules do not import the warning modules. The warnings route runs a fixed number of SQL
statements (14, the same for 1 and for 16 visits).

### "No oedema", permissions and migration

`ng_otp_oedema_grade` gains `no_oedema` "No oedema" (2010 Fig 3.2 wording, P38). It is valid at
admission, at follow-up visits and on transfers. It is not printed on the card. Blank still means
not recorded, and existing rows are unchanged. An admission with the oedema criterion ticked and
"No oedema" is accepted; the warnings show it as a record check.

No new permission, role grant, table, column or audit event. There are now 61 permissions, 31
reference sets, 128 reference values and 67 rule values.

Migration `c7f3a2d91e58` (parent `b6d2e8f4a913`) seeds 14 provisional rule values into
`ng_fmoh_cmam_2010` and the reference value `no_oedema`, with deterministic ids. Both seeds are
idempotent and conflict-checked, and the values pass `validate_rule_value`. The upgrade refuses,
naming the reason, when the rule set is missing or no longer provisional, or when a key already
exists with other content. It changes no data and writes no audit event. Its downgrade refuses,
naming the kind of data only, while any record uses "No oedema", while the rule set is no longer
provisional, or once a Stage 18 value has been edited or approved.

### Deferred workflow inventory (updated for Stage 19)

| Stage | Workflow |
| --- | --- |
| Not decided | Numeric z-score calculation and the 2016 unisex table (O47); storing or acknowledging warnings (O55); warnings in lists, counts or reports; notifications; dose checks (O11); deworming, measles and malaria reminders; RUTF stock; 2-weekly visit schedules; the 2016 inpatient and 6.2 criteria (O52); simplified approaches (O21); choosing or checking the exit category (P1). |
| Not scheduled | Offline use; new operational roles; the frontend; plus the Stage 17 "not scheduled" list. SFP stays parked. |

## Stage 19 - OTP web app and cache headers

The OTP web app lives in `frontend/`. See [docs/frontend.md](../docs/frontend.md) for running it,
its browser tests on the isolated `_e2e` stack, and its limits.

The only backend change in Stage 19 is that `/otp`, `/transfers` and `/clinical-rule-sets`
responses now carry `Cache-Control: no-store` and `Pragma: no-cache`, like every other
authenticated prefix (`core/middleware.py`). `tests/api/test_cache_headers.py` checks a response
for each prefix and checks every secured path in the OpenAPI document against the list.

## Stage 20 - Monthly CMAM report (Annex 9 and 10) and overview

A read-only module, `modules/reports`, calculates the monthly OTP report from the records each
time it is asked. Nothing is stored, submitted or locked (P64, O70). How every Annex 9 and 10
cell is counted, and which cells cannot be filled, is in
[`docs/source_forms/NG-Monthly-Report-Annex9-Annex10-mapping.md`](../docs/source_forms/NG-Monthly-Report-Annex9-Annex10-mapping.md).

### Stage 20 endpoints

| Method and path | What it returns |
|---|---|
| `GET /api/v1/reports/otp/monthly?month=YYYY-MM&location_id=` | Lines A to H, rates with their targets, new cases by sex, RUTF, changes to earlier reports, rows by State, LGA or site. HIV totals only with `otp.hiv_status.read` (the field is absent otherwise) |
| `GET /api/v1/reports/otp/trend?month=YYYY-MM&months=1..24&location_id=` | The same lines for each month up to `month` (default 12), and the new cases of `month` by age group, criterion and referral. Never HIV totals |
| `GET /api/v1/reports/otp/monthly/children?month=&line=&location_id=&page=&page_size=` | The children behind one number. Also needs `otp.admissions.read`, and `otp.exits.read` or `transfers.read` for exit and transfer lines |

- **Permission**: `reports.read`, added by migration `d4e9b7a2c613` (parent `c7f3a2d91e58`) and
  granted to `system_administrator`. The downgrade removes the grant and the permission.
- **Scope**: without `location_id`, every place the caller may see. A place outside the caller's
  scope answers `404 REPORT_PLACE_NOT_FOUND`, the same as a place that does not exist.
- **Months**: `400 REPORT_MONTH_INVALID` for a bad code, `400 REPORT_MONTH_IN_FUTURE` for a month
  after today. The current month is counted up to today and marked `month_complete: false`.
- **One counting function** (`counting.py`): each OTP enrollment is put on the lines by its
  `enrolled_on` and `ended_on`, its admission category and age, its exit category and its
  transfer. A transfer counts in F unless it was cancelled or refused; a death in transit is a
  death (E2) at the sending site. An enrollment that ended with no exit and no transfer is
  counted separately (`unexplained_exits`) so the report never hides it.
- **Rates** are each discharge divided by all discharges (E1+E2+E3+E4), rounded half up to one
  decimal. A target is met or not on the exact ratio, never on the rounded percentage (P71).
  With no discharges there is no rate.
- **Reads** run in one `REPEATABLE READ READ ONLY` transaction, with a fixed number of
  statements whatever the number of months or places. About 5,000 enrollments: the 24-month
  trend took 2.41 s and the monthly report for all places 0.75 s in the test.
- `/reports` responses carry `Cache-Control: no-store` like the other authenticated prefixes.
- Reporting values (targets, sending days, sachets per carton) are read through the clinical
  rules service only (`targets.py`).
