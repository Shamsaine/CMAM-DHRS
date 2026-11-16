"""Application-controlled permission codes. Add permissions with their owning feature."""

SYSTEM_ADMINISTRATOR = "system_administrator"
PERMISSIONS = {
    "patients.read": "Read patient identities",
    "patients.create": "Register patient identities",
    "patients.update": "Update patient identities and caregivers",
    "sfp.admissions.read": "Read SFP admissions",
    "sfp.admissions.create": "Create SFP admissions",
    "sfp.admissions.correct": "Correct SFP admission details",
    "audit.read": "Read audit events",
    "reference_data.manage": "Manage reference data",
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
