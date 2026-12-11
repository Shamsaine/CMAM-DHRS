import hashlib
import unicodedata


def normalize_name(value: str | None) -> str | None:
    if value is None:
        return None
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def normalize_phone(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = unicodedata.normalize("NFKC", value)
    return "".join(c for c in normalized if c not in " ()-." and not c.isspace())


def identity_lock_keys(*names: tuple[str, str]) -> list[int]:
    # Stable, opaque lock IDs; never use Python's process-randomized hash.
    values = {
        f"cmam-patient-{part}:{normalize_name(value)}"
        for pair in names
        for part, value in zip(("first", "last"), pair, strict=True)
    }
    return sorted(
        {
            int.from_bytes(hashlib.blake2b(value.encode(), digest_size=8).digest(), signed=True)
            for value in values
        }
    )
