"""The single place that decides which loan status changes are legal."""

TRANSITIONS = {
    "APPLIED":       {"RISK_ASSESSED"},
    "RISK_ASSESSED": {"APPROVED", "REJECTED"},
    "APPROVED":      {"FUNDED"},
    "REJECTED":      set(),
    "FUNDED":        {"REPAYING", "DEFAULTED"},
    "REPAYING":      {"CLOSED", "DEFAULTED"},
    "CLOSED":        set(),
    "DEFAULTED":     set(),
}


class InvalidTransition(Exception):
    pass


def can_transition(current: str, new: str) -> bool:
    return new in TRANSITIONS.get(current, set())


def assert_transition(current: str, new: str) -> None:
    if not can_transition(current, new):
        raise InvalidTransition(f"Cannot move from {current} to {new}")
