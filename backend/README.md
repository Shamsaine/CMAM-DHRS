# CMAM-DHRS backend - Stage 1

The shared FastAPI backend for the public React app, field PWA and administration app.
This stage provides infrastructure only: no clinical rules, business entities, authentication,
permissions, inventory or synchronization. Authoritative Nigerian CMAM/IMAM documents must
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
There are deliberately no domain/input endpoints yet. Validation is exercised by test-only
routes that are never registered in the shipped application.

Errors use `{ "error": { "code": "NOT_FOUND", "message": "Not Found", "details": {},
"request_id": "..." } }`. Validation details contain field locations and error types only,
never submitted values or validator context. Public ApplicationError messages/details must
be safe for clients. HTTP exception details and unexpected exception messages are not exposed.
Traceback responses remain disabled even if DEBUG is enabled.

Every HTTP response, including errors and CORS preflights, gets X-Request-ID. Only canonical
36-character UUIDv4 incoming values are accepted; others are replaced. The outer ASGI wrappers
cover Starlette's server-error handler, so CORS and correlation also work on 500 responses.
CORS allows only explicit configured origins and exposes X-Request-ID; cookie credentials
are disabled pending future authentication design.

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
must be configured for the deployment environment. No authentication is implemented yet.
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

The default suite uses explicit test settings and mocked infrastructure, exercises real app
lifespans and needs no services. The integration test skips unless both test URLs are set.
It requires a database name ending in `_test`, runs connectivity probes and a connection-local
temporary-table rollback check, and never drops a schema or calls metadata.create_all().
Start dedicated ephemeral services on ports 55433 and 6380:

```powershell
docker compose -f compose.test.yaml up -d --wait
$env:TEST_DATABASE_URL = "postgresql+asyncpg://cmam_test:test_only_password@localhost:55433/cmam_dhrs_test"
$env:TEST_REDIS_URL = "redis://localhost:6380/0"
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
is intended on the host so generated files persist in the repository. Stage 1 has no business
migrations or tables. At base, current has no revision and downgrade -1 is inapplicable until a
migration exists. Alembic's bookkeeping table may be created by online commands. Autogeneration
uses db/metadata.py; import future module ORM models there. Always review generated migrations.
UUID and UTC timestamp mixins are opt-in. updated_at is a SQLAlchemy update default, not a database
trigger; future direct SQL updates must set it explicitly. Constraint names are deterministic.

## Layout and architecture

```text
backend/
  pyproject.toml, uv.lock, .python-version
  Dockerfile, compose.yaml, compose.test.yaml
  .env.example, alembic.ini
  alembic/                 async migration environment; versions initially empty
  scripts/check_database.py
  src/cmam_dhrs/
    main.py                application factory
    api/                   root and v1 router composition, health, dependencies
    core/                  settings, lifespan, errors, logging, middleware, security primitive
    db/                    engine/session factory, declarative base, mixins, metadata
    shared/                pagination, UTC helper, error contracts
    workers/queue.py       central Redis client policy; no jobs/queue protocol yet
  tests/{unit,api,integration}/
```

Empty pre-existing app/ and migrations/ scaffold directories contain no implementation and are
unused. Future modules/ and integrations/ packages should be added when first used, rather than
creating empty domain skeletons now. Domain capabilities belong in feature-oriented modules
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
- An empty Alembic current output is expected before the first domain migration.
- A readiness 503 deliberately omits connection details; inspect infrastructure directly.
