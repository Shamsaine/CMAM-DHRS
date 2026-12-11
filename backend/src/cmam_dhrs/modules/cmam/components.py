from uuid import NAMESPACE_URL, uuid5

COMPONENTS = (
    {
        "code": "supplementary_feeding",
        "name": "Supplementary Feeding",
        "description": (
            "Structural component for MAM management. PROVISIONAL — PENDING STAKEHOLDER / "
            "CURRENT NATIONAL PROGRAMME VALIDATION."
        ),
    },
    {
        "code": "outpatient_care",
        "name": "Outpatient Care",
        "description": (
            "Structural component for SAM care without medical complications. "
            "PROVISIONAL — PENDING STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION."
        ),
    },
    {
        "code": "inpatient_care",
        "name": "Inpatient Care",
        "description": (
            "Structural component for SAM care with medical complications. "
            "PROVISIONAL — PENDING STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION."
        ),
    },
)

COMPONENT_IDS = {
    item["code"]: uuid5(NAMESPACE_URL, "cmam-dhrs:programme-component:" + item["code"])
    for item in COMPONENTS
}
