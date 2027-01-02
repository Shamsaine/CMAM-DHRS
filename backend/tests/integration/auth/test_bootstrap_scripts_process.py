"""The console bootstrap scripts, each run in a NEW Python process against the test database.

The unit tests import the scripts into a process that has already loaded every ORM model, so a
script that forgets to load a model it needs (Stage 19: create_bootstrap_account.py failed with
NoReferencedTableError for audit_events.location_id) passes there and fails for the operator.
Here only the script itself is loaded, as when the operator runs it.
"""

import os
import subprocess
import sys
import textwrap

from sqlalchemy import select

from cmam_dhrs.modules.access.models import GlobalRoleAssignment
from cmam_dhrs.modules.auth.models import AccountStatus, UserAccount

# Runs one script function in a fresh interpreter. The only addition is the search path of the
# random test schema, set on every engine before it connects; no model is imported here.
DRIVER = textwrap.dedent(
    """
    import asyncio, os, runpy, sys
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    schema = os.environ["BOOTSTRAP_TEST_SCHEMA"]

    @event.listens_for(Engine, "do_connect")
    def select_schema(dialect, record, args, kwargs):
        kwargs.setdefault("server_settings", {})["search_path"] = schema

    loaded = [name for name in sys.modules if name.endswith(".models")]
    assert not loaded, loaded
    script, function = sys.argv[1], sys.argv[2]
    namespace = runpy.run_path(script, run_name="bootstrap_under_test")
    if function == "create_account":
        email, password = os.environ["BOOTSTRAP_TEST_EMAIL"], os.environ["BOOTSTRAP_TEST_PASSWORD"]
        asyncio.run(namespace["create_account"](email, password))
    else:
        profile = namespace["StaffFields"](first_name="Invented", last_name="Operator")
        asyncio.run(namespace["bootstrap"](os.environ["BOOTSTRAP_TEST_EMAIL"], profile))
    """
)

PASSWORD = "quiet harbour lamps glow every evening"


def run_script(auth_env, script, function, email):
    settings = auth_env.settings
    environment = {
        **os.environ,
        "APP_ENV": "test",
        "DATABASE_URL": settings.database_url.get_secret_value(),
        "REDIS_URL": settings.redis_url.get_secret_value(),
        "SECRET_KEY": settings.secret_key.get_secret_value(),
        "INFRASTRUCTURE_TIMEOUT_SECONDS": "30",
        "BOOTSTRAP_TEST_SCHEMA": auth_env.schema,
        "BOOTSTRAP_TEST_EMAIL": email,
        "BOOTSTRAP_TEST_PASSWORD": PASSWORD,
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    return subprocess.run(
        [sys.executable, "-c", DRIVER, script, function],
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


async def test_both_bootstrap_scripts_work_in_a_new_process(auth_env):
    email = "bootstrap.operator@example.com"
    created = run_script(auth_env, "scripts/create_bootstrap_account.py", "create_account", email)
    assert created.returncode == 0, created.stderr[-3000:]
    assert "Created active authentication account" in created.stdout
    assert PASSWORD not in created.stdout + created.stderr

    promoted = run_script(auth_env, "scripts/bootstrap_system_admin.py", "bootstrap", email)
    assert promoted.returncode == 0, promoted.stderr[-3000:]
    assert "System administrator assignment created" in promoted.stdout

    async with auth_env.database.session_factory() as db:
        query = select(UserAccount).where(UserAccount.email == email)
        account = (await db.execute(query)).scalar_one()
        assert account.status == AccountStatus.ACTIVE
        held = select(GlobalRoleAssignment).where(
            GlobalRoleAssignment.user_account_id == account.id
        )
        assignments = (await db.execute(held)).scalars().all()
        assert len(assignments) == 1
