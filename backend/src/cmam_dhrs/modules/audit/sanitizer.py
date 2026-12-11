import json
import math
import unicodedata


class UnsafeAuditDetails(ValueError):
    def __init__(self):
        # Never include unsafe keys or submitted values in exceptions or logs.
        super().__init__("Audit details contain unsafe or unsupported metadata.")


BLOCKED = (
    "password",
    "token",
    "secret",
    "authorization",
    "cookie",
    "refresh",
    "credential",
    "payload",
    "requestbody",
    "snapshot",
)


def sanitize_details(details: dict) -> dict:
    """Reject unsafe nested keys, non-JSON data and oversized/deep metadata before insertion."""

    def visit(value, depth):
        if depth > 8:
            raise UnsafeAuditDetails()
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if not isinstance(key, str):
                    raise UnsafeAuditDetails()
                normalized = "".join(
                    c for c in unicodedata.normalize("NFKC", key).casefold() if c.isalnum()
                )
                if any(word in normalized for word in BLOCKED):
                    raise UnsafeAuditDetails()
                result[key] = visit(item, depth + 1)
            return result
        if isinstance(value, list):
            return [visit(item, depth + 1) for item in value]
        if value is None or isinstance(value, (str, bool, int)):
            return value
        if isinstance(value, float) and math.isfinite(value):
            return value
        raise UnsafeAuditDetails()

    if not isinstance(details, dict):
        raise UnsafeAuditDetails()
    sanitized = visit(details, 0)
    if len(json.dumps(sanitized, ensure_ascii=True, allow_nan=False).encode()) > 8192:
        raise UnsafeAuditDetails()
    return sanitized
