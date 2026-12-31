"""Embedded verbatim in the isolated, offline server update checker."""


def preservation(checks):
    """Validate a full installation comparison and expose only aggregate evidence.

    The pinned readers compare private work and optional Google permissions
    inside check_students, before _prepare_restore returns. Neither produces
    a separate count. Never infer one or copy arbitrary reader fields.
    """
    error = "현재 설치와 백업의 수업·제출·계정·IDE 이력 대조가 불완전합니다. 최신 백업을 확인하세요."
    if (type(checks) is not dict or checks.get("closure_history_source") != "installation"
            or checks.get("external_digest_checked") is not True
            or checks.get("legacy_roster_omitted") is not False):
        raise ValueError(error)

    flags = {key + "_history_compared" for key in (
        "assignment", "submission", "identity", "seat", "closure", "checkpoint", "extension",
    )}
    counts = ("assignments", "submission_receipts", "material_objects", "reference_closures",
              "learning_checkpoints", "ide_extension_releases", "ide_extensions_published")
    # A missing rubric catalog or a class without report templates emits no
    # group. A partial group must not be interpreted as an empty history.
    for flag, fields in (
        ("rubric_history_compared", ("rubric_versions", "rubric_web_assessments", "rubric_offline_assessments")),
        ("report_history_compared", ("report_templates", "report_revisions")),
    ):
        if flag in checks or any(key in checks for key in fields):
            flags.add(flag)
            counts += fields
    if (any(checks.get(key) is not True for key in flags)
            or any(type(key) is not str or (key.endswith("_history_compared") and key not in flags)
                   for key in checks)
            or any(type(checks.get(key)) is not int or not 0 <= checks[key] < 2**53 for key in counts)
            or (not checks["assignments"] and checks["submission_receipts"])
            or checks["ide_extensions_published"] > checks["ide_extension_releases"]
            or checks.get("report_templates") == 0
            or (checks.get("rubric_versions") == 0
                and (checks["rubric_web_assessments"] or checks["rubric_offline_assessments"]))):
        raise ValueError(error)
    return {**{key: checks[key] for key in counts}, **{key: True for key in sorted(flags)},
            "closure_history_source": "installation", "external_digest_checked": True,
            "legacy_roster_omitted": False}
