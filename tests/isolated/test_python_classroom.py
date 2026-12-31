"""Exercise the real instructor forms, claims, resubmissions and gradebook export."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import runpy
import subprocess


ROOT = Path(__file__).resolve().parents[2]


def _check_personal_materials(demo, web, api, course, pins, assignment):
    materials = web.facade.instructor.student_materials
    assert materials is web.facade.student_materials is api.facade.student_materials
    now = datetime.now(timezone.utc)
    sample = b"%PDF-1.4\nPython exercise notes\n%%EOF\n"
    draft = materials.create(course, title="개별 피드백", opens_at=now - timedelta(minutes=1),
                             closes_at=now + timedelta(hours=1), actor="demo instructor")
    draft = materials.upload(course, draft["material_id"], revision=draft["revision"],
                             filename="990001.pdf", data=sample, actor="demo instructor")
    materials.publish(course, draft["material_id"], revision=draft["revision"], actor="demo instructor")
    demo["Browser"](api).request("/v1/materials", expected=(401,))
    for student in ("990001", "990002"):
        client = demo["connect"](web, api, course, student, pins[student], assignment)
        try:
            catalog = client.request("/v1/materials")
            assert catalog["course_key"] == course and catalog["next_cursor"] is None
            if student == "990001":
                entry, = catalog["materials"]
                assert entry["filename"] == "990001.pdf"
                assert entry["sha256"] == hashlib.sha256(sample).hexdigest()
            else:
                assert catalog["materials"] == []
        finally:
            client.request("/v1/sessions/current", method="DELETE", expected=(204,))


def test_restored_python_class_accepts_resubmission_then_blocks_pre_archive_copy(isolated_image, isolated_runtime, capsys):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    report = demo["check_restore"](isolated_image, isolated_runtime)
    # The reference is the stopped installation, not a standalone closure record.
    # The synthetic class uses SQLite accounts and has no legacy CSV to discard.
    assert report == {
        "assignments": 1, "submission_receipts": 3, "material_objects": 1, "assignment_history_compared": True,
        "external_digest_checked": True, "closure_history_compared": True, "reference_closures": 0,
        "closure_history_source": "installation", "seat_history_compared": True,
        "identity_history_compared": True, "submission_history_compared": True, "legacy_roster_omitted": False,
    }
    output = capsys.readouterr().out
    assert "파기 이력 대조 통과" in output
    for sensitive in ("990001", "990002", "990003", "AK1-", "RC-", "Bearer ", "127.0.0.1:"):
        assert sensitive not in output


def test_teacher_to_classroom_and_semester_archive(isolated_image, isolated_runtime, request):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session:
        web, api, course, _, pins, admin, _ = session
        root = admin.paths.root
        assignment = demo["rehearse"](*session)
        app = request.config.getoption("--mac-ide-app")
        if app:
            resources = Path(app).resolve(strict=True) / "Contents/Resources"
            token = demo["claim"](web, course, "990003", pins["990003"], assignment)
            result = subprocess.run([
                resources / "runtime/bin/node", ROOT / "scripts/ide/check-python-workshop.cjs",
                resources / "editor/app/extensions/autograde",
            ], input=json.dumps({"origin": api.public_base_url, "claim": token, "assignment": assignment}),
                text=True, stdout=subprocess.PIPE, check=True, timeout=360)
            report = json.loads(result.stdout)
            assert report["scores"] == [60, 100] and report["localRequests"] == 0
            assert report["feedback"] == ["main.py:1:8", "main.py:3"]
            if report["version"] not in {"0.5.25", "0.5.26"}:
                assert report["material"] == {"downloaded": 1, "reused": 1}
            print("Mac IDE", report)
        _check_personal_materials(demo, web, api, course, pins, assignment)
    assert not root.exists()
