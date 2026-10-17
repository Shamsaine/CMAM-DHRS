"""Application-controlled permission codes. Add permissions with their owning feature."""

SYSTEM_ADMINISTRATOR = "system_administrator"
PERMISSIONS = {
    "locations.read": "Read locations",
    "locations.manage": "Manage locations",
    "access.location_assignments.read": "Read location role assignments",
    "access.location_assignments.manage": "Assign and revoke location roles",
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
