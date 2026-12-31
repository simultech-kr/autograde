"""Aggregate-only preservation receipt for the private restore and both runtime checks."""

HISTORIES = ("assignment", "submission", "identity", "seat", "closure")
COUNTS = ("assignments", "submission_receipts", "material_objects", "reference_closures")


def preservation(checks):
    """Reject partial checks, including external closure-history-only rehearsals."""
    if (not isinstance(checks, dict) or checks.get("closure_history_source") != "installation"
            or checks.get("external_digest_checked") is not True
            or any(checks.get(f"{key}_history_compared") is not True for key in HISTORIES)
            or any(type(checks.get(key)) is not int or not 0 <= checks[key] < 2**53 for key in COUNTS)):
        raise ValueError("과제·제출·계정·좌석·파기 이력 대조가 불완전합니다.")
    return {**{key: checks[key] for key in COUNTS},
            **{f"{key}_history_compared": True for key in HISTORIES},
            "closure_history_source": "installation", "external_digest_checked": True}
