"""Cryptographic primitives only. Authentication and token protocols are later stages."""

import secrets


def generate_secret_key() -> str:
    """Generate 256 bits of entropy, suitable for deployment configuration."""
    return secrets.token_urlsafe(32)
