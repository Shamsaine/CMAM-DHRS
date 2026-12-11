# Stage 4 verification - Location Hierarchy and Scoped Access

Executed on **2026-10-17**, Africa/Lagos, in the existing CMAM-DHRS workspace.
**Stage 4 complete; Stage 5 not started.**

## Verification result

**248 tests verified**: the full regression run passed **247 tests, 0 failures, 0 errors, 0 skipped**
in **317.28 seconds**; one additional Unicode schema/JSON test passed afterward.
All **200** previous-stage cases are retained, plus **48** Stage 4 cases. JUnit case identity
comparison accounts for the existing request-ID test's randomly generated UUID parameter name.
Breakdown: **110 unit, 34 API, 104 integration**.

| Executed check | Result / evidence |
| --- | --- |
| Frozen dependency sync | PASS - 44 packages audited; no dependency changes |
| Ruff check | PASS - `uv run --frozen --cache-dir .uv-cache ruff check .` |
| Ruff format check | PASS - 94 files already formatted |
| Full regression | PASS - `.verification/stage4-tests.xml`; all 200 prior cases retained |
| New hierarchy/access checks | PASS - 46 integration cases + one API contract case + one Unicode unit case |
| Focused initial run | PASS - 44 cases before three additional creation/concurrency cases |
| Migration round trip | PASS - head - `3b7c91d04e62` - head, prior account/global assignment retained; Stage 3 and full-base round trips also pass |
| Idempotent permission seeds | PASS - repeated Stage 4 seed, exactly 13 total permissions and admin links |
| ORM/migration parity | PASS - `alembic check`, test database and development Docker, no new operations |
| Development migration head | PASS - `4d82a91e7c06 (head)` |
| Development permission query | PASS - all 13 codes assigned to global system administrator |
| Development geography query | PASS - zero locations and zero location assignments; no synthetic data written there |
| Docker build/start | PASS - final image built and API/PostgreSQL/Redis all healthy |
| Development readiness | PASS - HTTP 200, postgres=ok and redis=ok |
| Live HTTP workflow | PASS - separate temporary Uvicorn on 8002 against isolated test database |
| OpenAPI and Swagger | PASS - 28 staff/access/location operations, all Bearer protected; Swagger HTTP 200 |
| Unauthorized/caching contract | PASS - 401 with standard request-ID errors and no-store, including locations |
| Safe structured logging | PASS - all seven location events seen; generated passwords, tokens and signing secret absent from captured live logs |
| Patch whitespace | PASS - `git diff --check` |

Raw local evidence is in ignored `.verification/stage4-tests.xml`, `stage4-live-results.json`,
`stage4-docker-results.json`, `stage4-unicode-check.xml`, and `stage4-api.log`. The reproducible tests are tracked in `tests/`.

## Files changed

```text
backend/
  README.md
  STAGE4_VERIFICATION.md
  alembic/versions/4d82a91e7c06_location_hierarchy_scoped_access.py
  src/cmam_dhrs/
    api/v1/router.py
    core/logging.py, middleware.py
    db/metadata.py
    modules/locations/
      __init__.py, models.py, schemas.py, repository.py, service.py, router.py
    modules/access/
      models.py, schemas.py, permissions.py, repository.py, service.py, dependencies.py
      location_service.py, location_router.py
  tests/
    api/test_location_contracts.py, test_staff_access_contracts.py
    integration/auth/test_locations.py, test_auth.py, test_staff_access.py
    unit/test_shared.py, test_location_schemas.py
```

Previous tests only update the expected table/catalogue/route counts for the added features.
No previous test function or assertion of prior behavior was removed.

## Database changes

Revision **4d82a91e7c06** extends **3b7c91d04e62**, without editing older migrations.

| Table | Integrity and indexes |
| --- | --- |
| locations | UUID PK; RESTRICT self-parent FK; valid type, nonblank name, no self-parent, state/root shape and normalized code CHECKs; unique `(type,code)` with nullable codes; partial case-insensitive root/sibling name indexes; `(parent_id,type,is_active)` and `(type,is_active)` indexes; timestamps |
| location_role_assignments | UUID PK; RESTRICT account/location/assigning/revoking actor FKs; composite `(role_id,role_scope)` FK to roles; location-only and consistent-revocation CHECKs; unique active `(user_account_id,role_id,location_id)` partial index; user/history, role/revoked, location/revoked indexes |

Hierarchy parent-type combinations are validated by the service. All administrative changes use
the existing transaction advisory lock, current-principal revalidation and one service-owned
transaction. Database uniqueness/FKs provide the final integrity barrier. Role scope changes
are blocked once either assignment table has history, including revoked rows.

Downgrade removes the Stage 4 tables and its four permission codes/role links, preserving prior
accounts, authentication, staff, roles and global assignments. Round-trip tests use isolated schemas.

## Location model

- State has no parent; LGA - State; Ward - LGA; Community - Ward.
- Facility may attach to Community, Ward or LGA. All three paths were created through the API.
- Names support Unicode, apostrophes, hyphens and spaces; trim and reject blanks.
- Codes are optional; supplied codes are uppercase/trimmed and unique within type.
- Both type and parent are immutable through the ordinary API. PATCH attempts at self-parent,
  descendant-parent/cycle, type or ID changes are rejected. Create IDs are server-generated and
  parents must already exist with a valid type, so API creation cannot introduce a cycle.
- Deactivation rejects active children and never cascades. Reactivation rejects inactive parent.
- No physical delete endpoint exists. Inactive names/codes remain reserved.
- New grants reject inactive locations. Existing assignment authority survives geographic
  deactivation until explicitly revoked; history is preserved.

## Access changes

Location assignments use separate real location FKs. Global/location role scope cannot be mixed.
A location grant applies to its node and descendants only; no upward or sibling inheritance.
Active global permission remains effective everywhere. Account/role state and permissions are read
from PostgreSQL per request; no authorization claims are added to JWTs or cached in Redis.
Grant/revoke and role permission/active changes were checked using the same JWT.

`AccessService.has_permission(user_id, code, location_id=None)` and
`require_location_permission(code)` are reusable. No target means global permissions only.
Recursive SQL CTEs resolve scope; filtered sets precede search/count/pagination. Overlapping grants
are deduplicated. Ancestors return readable breadcrumbs only, without granting upward authority.

Grant and revoke require location-assignment management at the target plus every delegated role
permission there. The effective global system administrator can administer all scopes through
normal RBAC. Cross-scope grant/revoke and delegation of an unheld permission fail with 403.

## Seeded data

Only these four new application permissions are seeded and linked to `system_administrator`:

- `locations.read`
- `locations.manage`
- `access.location_assignments.read`
- `access.location_assignments.manage`

No geography or programme roles are seeded. UserAccount and StaffProfile have no location fields.
Access scope is not staff posting; no posting model was added.

## APIs

All paths below start with `/api/v1`. Lists use existing bounded pagination (maximum page size 100).

| Method | Path | Behavior |
| --- | --- | --- |
| GET | /locations | Authorized rows only; type, parent_id, is_active, search, pagination |
| POST | /locations | State requires global manage; child requires manage at parent |
| GET | /locations/{location_id} | Authorized detail |
| PATCH | /locations/{location_id} | Name/code only |
| POST | /locations/{location_id}/deactivate | Explicit lifecycle action |
| POST | /locations/{location_id}/reactivate | Explicit lifecycle action |
| GET | /locations/{location_id}/children | Direct children; type/active filters |
| GET | /locations/{location_id}/ancestors | Authorized root-to-parent breadcrumbs |
| GET | /locations/{location_id}/descendants | Root-specific, paginated descendants; type/active filters |
| GET | /access/location-assignments | Scoped history; user/role/location/status filters |
| POST | /access/location-assignments | Scoped grant with delegation protection |
| POST | /access/location-assignments/{assignment_id}/revoke | Reason required; retains history |
| GET | /access/me | Existing global fields plus deterministic location_scopes |

## Executed behavioral evidence

`tests/integration/auth/test_locations.py` exercises valid hierarchy creation, all three facility
parents, invalid parent rules, immutable structure, name punctuation, normalized/optional codes,
duplicate rules, child/ancestor/descendant traversal, downward inheritance at every level, sibling
and cross-state denial, no upward permission, global override, unknown permission denial, hidden
search/count protection, overlap deduplication, scoped breadcrumbs, scoped introspection, immediate
assignment/role/permission changes, disabled-account denial, lifecycle/history preservation,
delegation checks on grant/revoke, scoped assignment listing, role scope history, real database
CHECK/unique/FK violations, idempotent seeding and migration round trip.

Concurrent checks cover duplicate scoped grants, duplicate child creation, role deactivation while
granting, and location deactivation while granting. Allowed race outcomes correspond to serialized
transaction order; no duplicate active assignments or inconsistent authority remain.

The additional `tests/unit/test_location_schemas.py` check verifies actual accented Unicode names
survive request-schema validation, trimming and JSON serialization, using explicit Unicode escapes.

The live HTTP workflow additionally verifies the actual network server, login/activation/CLI
bootstrap, two synthetic state branches, all facility attachment types, breadcrumbs, list totals,
invalid hierarchy and cycles, same-JWT revocation, delegation, global override, lifecycle, OpenAPI,
readiness and log redaction. Temporary server 8002 is stopped; development server 8001 stays running.

## Deviations/problems

- Parent immutability uses the stricter option explicitly permitted by the prompt.
- Scoped breadcrumbs omit unreadable ancestors to preserve the no-upward-access rule.
- Root-specific paginated descendants provide hierarchy exploration; no separate optional nested
  `/locations/tree` endpoint was added.
- An initial full run passed all 247 test assertions but had one PostgreSQL **teardown connection
  timeout** in the existing `test_every_administrative_endpoint_denies_unprivileged_actor` test
  while connecting through `localhost`. The isolated rerun using `127.0.0.1` passed in 3.42 seconds,
  including cleanup. The final full IPv4 run above passes without errors. The exact underlying
  localhost/network cause was not established; no production timeout was relaxed. Test commands
  now use explicit IPv4 loopback. Initial and rerun evidence are retained separately locally.
- Final fixture review found that PowerShell had replaced accents in the earlier integration fixture.
  An additional explicit-Unicode schema/JSON test passed locally. Database/live checks cover name
  punctuation and case-normalized uniqueness; a fresh Unicode database run was not performed because
  restarting the isolated test services was declined. The integration fixture remains exactly as
  exercised by the clean full run. Test services remain stopped; development services remain healthy.
- A response-cache review added `/locations` to the existing no-store middleware; the contract and
  deployed checks pass. No remaining implementation failures were found.

## Commands for the current repository

Development server is already running at **http://localhost:8001**, Swagger **http://localhost:8001/docs**.
Development PostgreSQL uses **55432**, Redis **6379**. From PowerShell:

```powershell
Set-Location 'C:\Users\USER\Desktop\MyProjects\CMAM-DHRS\backend'
docker compose up -d postgres redis --wait
docker compose build api
docker compose run --rm --no-deps api alembic upgrade head
docker compose up -d api --wait
docker compose exec -T api alembic current
docker compose exec -T api alembic check
Invoke-RestMethod http://localhost:8001/health/ready
```

Reproduce tests with isolated PostgreSQL **55433** and Redis **6380**:

```powershell
docker compose -f compose.test.yaml up -d --wait
$env:TEST_DATABASE_URL = 'postgresql+asyncpg://cmam_test:test_only_password@127.0.0.1:55433/cmam_dhrs_test'
$env:TEST_REDIS_URL = 'redis://127.0.0.1:6380/0'
uv sync --frozen --cache-dir .uv-cache
uv run --frozen --cache-dir .uv-cache ruff check .
uv run --frozen --cache-dir .uv-cache ruff format --check .
uv run --frozen --cache-dir .uv-cache pytest -q
# Only removes the isolated test stack; development data is unaffected.
docker compose -f compose.test.yaml down
```

See README for login, synthetic hierarchy creation, custom location role, assignment, scoped
listing and `/access/me` examples. Credentials/tokens used in live checks are not included here.

## Stage 4 acceptance checklist

Each criterion below was evaluated against the implementation and executed evidence above.

| # | Criterion | Result |
| --- | --- | --- |
| 1 | hierarchical `locations` model exists. | PASS |
| 2 | supported types are constrained. | PASS |
| 3 | State hierarchy works. | PASS |
| 4 | LGA hierarchy works. | PASS |
| 5 | Ward hierarchy works. | PASS |
| 6 | Community hierarchy works. | PASS |
| 7 | Facility hierarchy works. | PASS |
| 8 | facility can attach to Community/Ward/LGA as designed. | PASS |
| 9 | invalid parent/type combinations are rejected. | PASS |
| 10 | self-parent is rejected. | PASS |
| 11 | cycles are prevented. | PASS |
| 12 | location type cannot be casually mutated. | PASS |
| 13 | physical location deletion is not exposed. | PASS |
| 14 | deactivation exists. | PASS |
| 15 | deactivation does not silently cascade. | PASS |
| 16 | active children prevent unsafe parent deactivation. | PASS |
| 17 | reactivation beneath inactive parent is rejected. | PASS |
| 18 | codes remain optional. | PASS |
| 19 | duplicate/location integrity constraints exist. | PASS |
| 20 | `locations.read` exists. | PASS |
| 21 | `locations.manage` exists. | PASS |
| 22 | `access.location_assignments.read` exists. | PASS |
| 23 | `access.location_assignments.manage` exists. | PASS |
| 24 | system administrator receives new permissions. | PASS |
| 25 | `location_role_assignments` exists. | PASS |
| 26 | global role cannot receive location assignment. | PASS |
| 27 | location role cannot receive global assignment. | PASS |
| 28 | active assignment uniqueness enforced. | PASS |
| 29 | revoked location assignments remain historically stored. | PASS |
| 30 | new assignments cannot target inactive locations. | PASS |
| 31 | State-scoped role permissions flow downward. | PASS |
| 32 | permissions never flow upward. | PASS |
| 33 | sibling branches remain isolated. | PASS |
| 34 | global permission works everywhere. | PASS |
| 35 | permission revocation takes effect immediately. | PASS |
| 36 | reusable location-aware authorization service exists. | PASS |
| 37 | location-scoped APIs enforce backend authorization. | PASS |
| 38 | `/locations` does not leak inaccessible locations. | PASS |
| 39 | location list counts/search do not expose hidden branches. | PASS |
| 40 | `/access/me` includes scoped access. | PASS |
| 41 | location-assignment APIs work. | PASS |
| 42 | privilege-escalation/delegation protection exists. | PASS |
| 43 | no location IDs were added directly to UserAccount. | PASS |
| 44 | StaffProfile was not incorrectly turned into RBAC scope storage. | PASS |
| 45 | no staff-posting model was invented. | PASS |
| 46 | no actual Nigerian geography was seeded from assumptions. | PASS |
| 47 | Stage 4 migration builds on `3b7c91d04e62`. | PASS |
| 48 | migration upgrade/downgrade/upgrade passes. | PASS |
| 49 | Stage 1–3 tests remain passing. | PASS |
| 50 | Stage 4 tests pass. | PASS |
| 51 | Ruff passes. | PASS |
| 52 | formatting passes. | PASS |
| 53 | Docker remains healthy. | PASS |
| 54 | PostgreSQL and Redis remain healthy. | PASS |
| 55 | README is updated. | PASS |
| 56 | STAGE4_VERIFICATION.md contains actual evidence. | PASS |
| 57 | no patient/clinical/inventory logic was introduced. | PASS |

**57/57 PASS. Stage 4 complete. Stage 5 not started.**
