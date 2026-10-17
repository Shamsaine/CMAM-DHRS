# CMAM-DHRS backend - Locations and Scoped Access

The shared FastAPI backend for the public React app, field PWA and administration app.
Stage 4 adds location hierarchy and scoped RBAC to the verified infrastructure, authentication,
staff profiles and global access. Clinical rules, inventory and synchronization remain outside the implemented scope. Authoritative Nigerian CMAM/IMAM documents must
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
Autogeneration uses db/metadata.py, which imports auth, staff and access models. Review generated migrations.
UUID and UTC timestamp mixins are opt-in. updated_at is a SQLAlchemy update default, not a database
trigger; future direct SQL updates must set it explicitly. Constraint names are deterministic.

## Layout and architecture

```text
backend/
  pyproject.toml, uv.lock, .python-version
  Dockerfile, compose.yaml, compose.test.yaml
  .env.example, alembic.ini
  alembic/                 async environment and reviewed auth/staff/access migrations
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
    modules/access/        permission engine, roles and global assignment history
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
with all 13 permissions after Stage 4 (nine introduced in Stage 3). It receives authority through the ordinary permission engine.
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
Stage 5 has not been implemented.
