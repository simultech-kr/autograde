"""Assertions shared by the Mac and Ubuntu HTTPS round-trip rehearsals."""
import secrets
import time


def both_grade_policies(teacher, trial, current):
    """After resubmission the default export is 60, only the best score is still 100."""
    from test_python_institution_install import ROOT, _check_grade_files

    code = ROOT / "src/autograde/workshops/python_bicycle/instructor"
    partial = (code / "partial.py").read_bytes() + b"\n# after recovery\n"
    final = (trial.final, 100, trial.final_digest)
    _check_grade_files(teacher, trial.course, "latest", current, partial, checker=True)
    grades, _ = _check_grade_files(teacher, trial.course, "best", final, (code / "solution.py").read_bytes(), checker=True)
    print("Confirmed CSV, ZIP and checker: latest 60, best 100", flush=True)
    return grades


def inspect_admin(teacher, csrf):
    path = "/instructor/operations"
    page = teacher.request(path)
    assert b"data-readiness-panel" in page and b"ag-primary" in page
    teacher.request(path + "/readiness", form={"csrf": csrf}, expected=(303,))
    deadline = time.monotonic() + 35
    while True:
        result = teacher.request(path + "/readiness/status")
        if not result["checking"]:
            break
        assert time.monotonic() < deadline
        time.sleep(.15)
    cards = {item["id"]: item["state"] for item in result["checks"]}
    print("Administrator readiness:", cards, flush=True)
    # The disposable CA and leaf both expire two hours after creation. Require
    # the real warning, on both listeners, and no additional failure or warning.
    assert result["state"] == "attention" and cards == {
        "next": "ok", "external": "warning", "portal": "ok", "workers": "ok",
        "backup": "ok", "validation": "ok", "exports": "ok",
    }, cards
    external, = [c for c in result["checks"] if c["id"] == "external"]
    expiry = [d for d in external["details"] if "인증서 만료 시각" in d]
    assert len(expiry) == 2 and all("24시간 미만 남음" in d for d in expiry)
    assert all(any(label in d for d in expiry) for label in ("학생 포털", "채점 API"))


def verify_rollback(*, cli, old, new, previous, updated, first, last, fingerprint, root, env, demo, web, api, trial,
                    password, faculty, current, private, material, collection, commit, running,
                    guided_backup, rehearse, grade_row, instructor, navigation):
    from check_fast_classroom_upgrade import _check_material, _check_release, _login, _private_draft
    from recovered_python_class import _check_portal, _check_history

    state = fingerprint()
    plan = cli(new, "rollback-plan")
    assert plan["status"] == "rollback-available" and plan["installed_version"] == updated.VERSION
    assert plan["requested_version"] == previous.VERSION and not plan["backup_verified"]
    assert plan["compatibility"]["reviewed_transition"] == updated.REVERSE
    cli(new, "rollback", "--backup", first["archive"], "--backup-sha256", first["sha256"], reject="backup_mismatch")
    assert state == fingerprint() and not (root / "run/upgrade.json").exists()
    receipt = cli(new, "rollback", "--backup", last["archive"], "--backup-sha256", last["sha256"])
    assert receipt["installed_version"] == previous.VERSION and receipt["status"] == "rolled-back"
    assert receipt["snapshot_id"] == last["snapshot_id"] and receipt["backup_checks"] == 2
    assert not receipt["data_restored"] and not receipt["started"] and not receipt["rollback_supported"]
    assert receipt["schema_verification"] == dict(verified=True, from_schema=28, to_schema=28, data_changed=False)
    assert receipt["preservation"]["submission_receipts"] == 3
    assert receipt["reviewed_transition"] == updated.REVERSE
    assert state == fingerprint()
    _check_release(root, old, plan["target_release"], env)
    assert cli(old, "upgrade-plan")["status"] == "upgrade-available"
    assert cli(old, "recover-upgrade")["status"] == "no-pending-upgrade"
    assert rehearse(last)["submission_receipts"] == 3
    saved, _ = guided_backup("prepare", root.parent / "on return")
    assert saved["snapshot_id"] not in {last["snapshot_id"], first["snapshot_id"]}
    assert rehearse(saved)["submission_receipts"] == 3
    with running(old):
        teacher, _ = instructor(demo, web, trial, password, faculty, resubmission=current)
        student, _ = _login(demo, web, "990001", trial.pin)
        navigation(root, teacher, student, trial.course, portal48=True)
        rows = teacher.request(f"/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}")["rows"]
        assert len(rows) == 1 and rows[0]["submission_id"] == grade_row["submission_id"] == current[0]
        assert b"<code>" + commit + b"</code>" in teacher.request(collection)
        _check_material(student, trial.course, material, received=True)
        _private_draft(student, trial, expected=private)
        base = "/student/api/course/" + trial.course
        final = trial.final, 100, trial.final_digest
        _check_portal(student, base, trial.assignment, current, final)
        csrf = student.request(base)["result"]["csrf"]
        claim = student.request(base + "/claims", form=dict(assignment_id=trial.assignment, csrf=csrf,
                                                            request_id=secrets.token_hex(16)))["result"]["claim"]
        assert claim["api_url"] == api.public_base_url
        client = demo["redeem"](api, claim["code"], trial.assignment)
        _check_history(client, trial.assignment, [current, final, (trial.first, 60, trial.first_digest)])
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    print("Rollback verified on HTTPS: 3 original sources, scores 60/100/60, draft, MFA and materials.", flush=True)
    return {"admin_readiness_checked": True, "short_lived_certificate_warnings": 2,
            "rollback": dict(transition=updated.REVERSE, program_only=True,
            stale_backup_blocked=True, backup_checks=2, configured_files_and_databases_equal=True,
            new_backup_verified=True, resubmission_preserved=True, submission_sources_verified=3,
            latest_score=60, previous_best=100, latest_and_best_exports_verified=True, draft_materials_and_mfa_verified=True)}
