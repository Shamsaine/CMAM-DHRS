"""Argon2id password handling; no password transformations or truncation."""

from collections.abc import Callable

from anyio import CapacityLimiter, to_thread
from argon2.exceptions import VerificationError
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError

from cmam_dhrs.modules.auth.exceptions import AuthError

PASSWORD_HASH = PasswordHash.recommended()
PASSWORD_WORKERS = CapacityLimiter(4)
# Pre-generated hash of a random, discarded value; not an account credential.
DUMMY_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$MBKI/3Y9V3oQOPTfOE32Ww$v"
    "KZJ+32t9Ov57ebZNM8QBLk5KmxMkM+yFREaSIyAg/M"
)
COMMON_PASSWORDS = frozenset(
    {
        "passwordpassword",
        "passwordpasswordpassword",
        "123456789012345",
        "1234567890123456",
        "correct horse battery staple",
        "this is a password",
        "letmeinletmeinletmein",
        "aaaaaaaaaaaaaaa",
    }
)


def is_common_password(password: str) -> bool:
    """Local starter denylist, not comprehensive compromised-password screening."""
    return password.casefold() in COMMON_PASSWORDS


def validate_password(
    password: str, common_check: Callable[[str], bool] = is_common_password
) -> None:
    if not 15 <= len(password) <= 128:
        raise AuthError(
            "AUTH_PASSWORD_INVALID", "Password must contain 15 to 128 characters.", status_code=400
        )
    if not password.isprintable() or not password.strip():
        raise AuthError(
            "AUTH_PASSWORD_INVALID", "Use printable password characters.", status_code=400
        )
    if common_check(password):
        raise AuthError("AUTH_PASSWORD_INVALID", "Choose a less common password.", status_code=400)


async def hash_password(password: str) -> str:
    validate_password(password)
    return await to_thread.run_sync(PASSWORD_HASH.hash, password, limiter=PASSWORD_WORKERS)


async def verify_password(password: str, stored_hash: str | None) -> tuple[bool, str | None]:
    def verify() -> tuple[bool, str | None]:
        try:
            valid, updated = PASSWORD_HASH.verify_and_update(password, stored_hash or DUMMY_HASH)
            return bool(stored_hash) and valid, updated if stored_hash else None
        except (UnknownHashError, VerificationError, ValueError):
            PASSWORD_HASH.verify(password, DUMMY_HASH)
            return False, None

    return await to_thread.run_sync(verify, limiter=PASSWORD_WORKERS)
