"""Stage 15 (decision D6): the earlier OTP card version is gone from source, tests and docs.

The version label is read from the Stage 14 migration (an allowed exception) so that this test
does not itself contain it. Allowed exceptions: the earlier migrations, which must never be
rewritten, and the Stage 15 Part A migration, which removes the version and restores it on
downgrade. Earlier stage verification reports are historical records and are not scanned.
"""

import importlib.util
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
REPO = BACKEND.parent
VERSIONS = BACKEND / "alembic" / "versions"
PART_A = "7c3e5d19a2b8"
EARLIER_MIGRATIONS = {
    "1555d647dee8",
    "3b7c91d04e62",
    "4d82a91e7c06",
    "5e93b02f8d17",
    "6f04c13a9e28",
    "7a41c8d2e9f0",
    "8b2d7f4a1c60",
    "2c9f7e4b6a10",
    "4a9e6d1c7b32",
    "6b18c3d9a542",
    "d4229f3cb64a",
    "b587906074b5",
    "5e7c2a91d4f3",
}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".ini", ".toml", ".cfg", ".yml", ".yaml", ".json"}


def removed_label():
    path = next(VERSIONS.glob("5e7c2a91d4f3_*.py"))
    spec = importlib.util.spec_from_file_location("stage14_for_d6_check", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration.LEGACY


def scanned_files():
    roots = [BACKEND / "src", BACKEND / "tests", VERSIONS, REPO / "docs"]
    files = [BACKEND / "README.md"]
    for root in roots:
        files += [p for p in root.rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES]
    return files


def test_removed_card_version_is_not_named_outside_allowed_migrations():
    label = removed_label()
    assert label.startswith("et_otp_")
    offenders = []
    for path in scanned_files():
        if "__pycache__" in path.parts:
            continue
        if path.parent == VERSIONS and path.name.split("_", 1)[0] in EARLIER_MIGRATIONS | {PART_A}:
            continue
        if label in path.read_text(encoding="utf-8", errors="replace"):
            offenders.append(path.relative_to(REPO).as_posix())
    assert offenders == []


def test_migration_inventory_is_complete():
    # A new migration must be added to the inventory above (or this test reviewed), so a later
    # revision cannot silently become an allowed exception.
    revisions = {p.name.split("_", 1)[0] for p in VERSIONS.glob("*.py")}
    assert revisions - EARLIER_MIGRATIONS - {PART_A} == {
        "9d41f6b2c7e3",
        "e3a8c51f7d29",
        "b6d2e8f4a913",
        "c7f3a2d91e58",
        "d4e9b7a2c613",
    }
