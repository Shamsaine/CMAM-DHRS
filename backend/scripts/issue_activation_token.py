"""Development/test only: print a newly issued activation token once for manual onboarding."""

import argparse
import asyncio
import sys

from cmam_dhrs.core.config import get_settings
from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.core.logging import configure_logging
from cmam_dhrs.db.session import Database
from cmam_dhrs.modules.auth.repository import AuthRepository
from cmam_dhrs.modules.auth.schemas import normalize_email
from cmam_dhrs.modules.auth.service import AuthService


async def issue(email: str):
    settings = get_settings()
    if settings.app_env not in {"development", "test"}:
        raise ApplicationError(
            "AUTH_DEV_ONLY", "Activation-token console issuance is restricted to development/test."
        )
    email = normalize_email(email)
    configure_logging(settings.log_level)
    database = Database(settings)
    try:
        async with database.session_factory() as db:
            async with db.begin():
                user = await AuthRepository(db).user_by_email(email)
                if user is None:
                    raise ApplicationError("AUTH_ACTIVATION_INVALID", "Pending account not found.")
                user_id = user.id
            token = await AuthService(db, settings).issue_activation(user_id)
            print(token.get_secret_value())
    finally:
        await database.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    try:
        asyncio.run(issue(args.email))
    except ApplicationError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    except ValueError:
        print("Invalid email address.", file=sys.stderr)
        return 1
    except Exception:
        print(
            "Activation issuance failed. Check database connectivity and migrations.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
