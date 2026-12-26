"""Allowed movements, statuses and reason lists for transfers (Stage 16).

Sources: 2010 Table 7.2 (p.66) names two transfers from OTP, "Referred to inpatient" and
"Transfer to another outpatient unit"; Table 5.2 (p.52) and 2016 6.1 (p.75) describe the
transfer from SC back to OTP. Staff make every decision; nothing here evaluates a child.
"""

from cmam_dhrs.core.exceptions import ApplicationError

OUTPATIENT = "outpatient_care"
INPATIENT = "inpatient_care"

# (from component, to component) -> reason set code, or None when no source prints a list
# (decision register P17). A later stage adds supplementary_feeding by adding pairs here.
ALLOWED_MOVEMENTS = {
    (OUTPATIENT, INPATIENT): "ng_transfer_reason_to_inpatient",
    (OUTPATIENT, OUTPATIENT): None,
    (INPATIENT, OUTPATIENT): "ng_transfer_reason_to_outpatient",
}
OTHER_REASON = "other"

PENDING = "pending"
NOT_ARRIVED = "not_arrived"
ARRIVED = "arrived"
DIED_IN_TRANSIT = "died_in_transit"
CANCELLED = "cancelled"
REFUSED = "refused"
UNRESOLVED = (PENDING, NOT_ARRIVED)
# Status changes allowed after creation (refused is set only at creation and is final).
TRANSITIONS = {
    PENDING: {ARRIVED, NOT_ARRIVED, DIED_IN_TRANSIT, CANCELLED},
    NOT_ARRIVED: {ARRIVED, DIED_IN_TRANSIT, CANCELLED},
    ARRIVED: set(),
    DIED_IN_TRANSIT: set(),
    CANCELLED: set(),
    REFUSED: set(),
}
# A destination sees a transfer addressed to it only in these statuses (decision P11).
DESTINATION_VISIBLE = (PENDING, NOT_ARRIVED, ARRIVED, DIED_IN_TRANSIT)
# Visit outcome legend codes (Annex 6) that match a transfer recorded from that visit.
VISIT_OUTCOME_HINT = {
    INPATIENT: "transferred_to_inpatient",
    REFUSED: "refused_inpatient_care",
}

READ = "transfers.read"
CREATE = "transfers.create"
RECEIVE = "transfers.receive"
RECORD_OUTCOME = "transfers.record_outcome"
CORRECT = "transfers.correct"


def transfer_error(code: str, message: str, status: int = 409):
    return ApplicationError(code, message, status_code=status)


def not_found():
    return transfer_error("TRANSFER_NOT_FOUND", "Transfer not found.", 404)


def require_transition(current, target):
    if target not in TRANSITIONS[current]:
        raise transfer_error(
            "TRANSFER_STATUS_INVALID",
            "This outcome cannot be recorded for the transfer in its current status.",
        )
