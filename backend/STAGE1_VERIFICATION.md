# Stage 1 verification

Verified on 2026-09-20 using Windows, Python 3.13.3, uv 0.6.4 and Docker Desktop.

| Check | Actual result |
| --- | --- |
| Dependency installation | uv sync succeeded; uv.lock generated and frozen runs succeeded |
| Ruff lint | All checks passed |
| Ruff formatting | 39 Python files formatted |
| Default pytest suite | 51 passed, 1 opt-in integration test skipped |
| Pytest with isolated PostgreSQL/Redis | 52 passed |
| Docker build and startup | compose up --build -d --wait succeeded; all three services healthy |
| PostgreSQL | SELECT 1 succeeded from the host and API container |
| Redis | PING succeeded; redis-cli returned PONG |
| Local ASGI server | Started on port 8001, verified, then stopped |
| Docker ASGI server | Running at http://localhost:8001 |
| HTTP probes | /health, /api/v1/health, both readiness paths, /docs, /openapi.json returned 200 |
| Readiness | PostgreSQL and Redis both reported ok; failure/optional policies covered by tests |
| Correlation/errors | UUID header preservation, 404/405 envelopes checked live; 422/500 covered by tests |
| Alembic | upgrade head, current, check and offline SQL succeeded; empty metadata produced no changes |
| Migration round trip | Temporary empty revision generated, applied and downgraded on isolated test DB |

The migration round trip used an ignored .verification/ copy of the migration environment.
The shipped alembic/versions directory has no business migrations. Tests created no permanent
business tables and did not drop or recreate the development database.

## Acceptance checklist

| Acceptance criterion | Result |
| --- | --- |
| FastAPI starts successfully | PASS |
| src/cmam_dhrs package structure works | PASS |
| /api/v1 routing infrastructure exists | PASS |
| Typed settings load correctly | PASS |
| .env.example exists without real secrets | PASS |
| PostgreSQL connectivity works | PASS |
| Redis connectivity works | PASS |
| SQLAlchemy async session dependency works | PASS |
| Alembic is correctly configured | PASS |
| Health endpoint works | PASS |
| Readiness checks PostgreSQL/Redis | PASS |
| Request IDs work | PASS |
| Structured logging works | PASS |
| Safe global error handling works | PASS |
| Docker Compose starts API + PostgreSQL + Redis | PASS |
| pytest works | PASS |
| Initial automated tests pass | PASS |
| Linting/formatting passes | PASS |
| README matches the working project | PASS |
| No CMAM clinical rules invented | PASS |
| No unnecessary microservices or premature abstractions introduced | PASS |

## Decisions and verification notes

- Retained the existing Python 3.13 and uv conventions; preserved the compatibility main.py.
- Implemented feature-oriented src layout; deferred empty domain/integration packages until useful.
- PostgreSQL 17 and Redis 8 are the development service images. PostgreSQL 17 is a supported
  stable branch under the [official version policy](https://www.postgresql.org/support/versioning/);
  Redis 8 is documented in the [official release announcement](https://redis.io/blog/redis-8-ga/).
- Ports 5432 and 8000 were unavailable on this host. The working defaults are PostgreSQL 55432,
  API 8001 and Redis 6379. Isolated test services use 55433 and 6380.
- Tests clear application environment variables because a host DEBUG value originally conflicted
  with typed settings. Runtime settings still honor normal environment-over-dotenv precedence.
- An early log-capture test was corrected to capture the configured JSON stream directly.
- Alembic check must run at the current migration head; the smoke test verifies the base metadata
  using the original empty migration directory after downgrading the temporary revision.
- No login, RBAC, clinical, inventory, synchronization or other domain workflows were implemented.

See [README.md](README.md) for exact setup, migration, verification and troubleshooting commands.
