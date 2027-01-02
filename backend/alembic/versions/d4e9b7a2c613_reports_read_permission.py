"""The permission to read the monthly CMAM report (Stage 20).

Revision ID: d4e9b7a2c613
Revises: c7f3a2d91e58

Seeds one permission, ``reports.read`` (decision register P76), with a fixed id, granted to
system_administrator only, in the pattern of b6d2e8f4a913. The monthly report (2010 Annex 9,
p.85 [PDF 76]; Annex 10, p.86-87 [77-78]) is calculated on every read from the existing records
(P64): no table, column, index, reference value or rule value is added, and nothing is stored.
The downgrade removes only this permission and its grants.
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "d4e9b7a2c613"
down_revision: str | Sequence[str] | None = "c7f3a2d91e58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSIONS = {"reports.read": "Read the monthly CMAM report and its trend"}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}


def seed_permissions(connection):
    for code, name in PERMISSIONS.items():
        identifier = PERMISSION_IDS[code]
        rows = (
            connection.execute(
                sa.text(
                    "SELECT id, code, name, description, is_system FROM permissions "
                    "WHERE code = :code OR id = CAST(:id AS UUID)"
                ),
                {"code": code, "id": str(identifier)},
            )
            .mappings()
            .all()
        )
        expected = {
            "id": identifier,
            "code": code,
            "name": name,
            "description": name,
            "is_system": True,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != expected):
            raise RuntimeError(f"The controlled permission {code!r} conflicts with data.")
        connection.execute(
            sa.text(
                "INSERT INTO permissions (id, code, name, description, is_system) "
                "VALUES (CAST(:id AS UUID), :code, :name, :name, true) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": str(identifier), "code": code, "name": name},
        )
        # Granted to system_administrator only, as in Stages 12-17.
        connection.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
                "WHERE r.code = 'system_administrator' AND p.code = :code "
                "ON CONFLICT DO NOTHING"
            ),
            {"code": code},
        )


def upgrade() -> None:
    seed_permissions(op.get_bind())


def downgrade() -> None:
    connection = op.get_bind()
    for identifier in PERMISSION_IDS.values():
        connection.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_id = :id"), {"id": identifier}
        )
        connection.execute(sa.text("DELETE FROM permissions WHERE id = :id"), {"id": identifier})
