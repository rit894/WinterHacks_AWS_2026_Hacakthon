from __future__ import annotations

from backend.algorithms.models import Bundle, Request, open_need

_URGENCY_RANKS = {
    "critical": 3,
    "high": 2,
    "normal": 1,
}


def urgency_rank(urgency: str) -> int:
    return _URGENCY_RANKS[urgency]


def claim_key(bundle: Bundle, request: Request) -> tuple[int, int, str]:
    slack = open_need(request) - bundle.quantity
    return (-urgency_rank(request.urgency), slack, request.id)


def claim_rationale(bundle: Bundle, request: Request) -> tuple[str, ...]:
    need = open_need(request)
    slack = need - bundle.quantity
    return (
        f"Fits whole bundle ({bundle.quantity} of open need {need}); "
        f"urgency {request.urgency}; slack {slack}",
    )
