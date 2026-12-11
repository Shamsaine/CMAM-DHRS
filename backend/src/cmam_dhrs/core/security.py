"""Application key generation. Authentication primitives live in modules/auth/security.py."""

import secrets


def generate_secret_key() -> str:
    """Generate 256 bits of entropy, suitable for deployment configuration."""
    return secrets.token_urlsafe(32)
