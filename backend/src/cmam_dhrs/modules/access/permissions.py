"""Application-controlled permission codes. Add permissions with their owning feature."""

SYSTEM_ADMINISTRATOR = "system_administrator"
PERMISSIONS = {
    "staff.read": "Read staff",
    "staff.create": "Create staff",
    "staff.update": "Update staff profiles",
    "staff.deactivate": "Disable and reactivate staff accounts",
    "access.permissions.read": "Read permission catalogue",
    "access.roles.read": "Read role catalogue",
    "access.roles.manage": "Manage roles and their permissions",
    "access.assignments.read": "Read global role assignments",
    "access.assignments.manage": "Assign and revoke global roles",
}
