"""Exercise frozen media bindings and synthetic receipt boundaries without booting a VM."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys

import pytest

pytest.importorskip("pwd")
previous = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_publication_lesson as lesson
finally:
    sys.path[:] = previous


@pytest.fixture
def trial(tmp_path, monkeypatch):
    names = [f"Autograde-Classroom-{lesson.base.kit.RELEASE}-{edition}-arm64.zip" for edition in ("standard", "google")]
    pins = {name: sha256(name.encode()).hexdigest() for name in names}
    pins["offline_install_guest.py"] = sha256(lesson.guest()).hexdigest()
    expected = lesson.expected(pins, "1" * 64, "2" * 64)
    monkeypatch.setattr(lesson.base, "material", lambda media, driver, *, release: (pins, deepcopy(expected)))
    return lesson.transport(tmp_path), pins, expected


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("field,value", [
    ("official_counts", [0, 1, 2]), ("published_scores", [60, 100]),
    ("latest_csv", 100), ("best_csv", 60), ("previous_best", 60), ("api_revoked", False),
    ("ready_students", [1, 1]), ("admin_mfa", 1), ("student_logged_out", False),
    ("distinct_sources", False), ("starter_verified", False), ("credential", "unexpected"),
])
def test_rehashed_receipt_rejects_partial_lessons_or_identifiers(trial, tmp_path, edition, field, value):
    transport, pins, expected = trial
    path = tmp_path / "receipt.json"
    path.write_bytes(transport.encode(transport.receipt(pins, expected)))
    assert transport.verify(tmp_path, "both", path) == expected
    expected["editions"][edition]["lesson"][field] = value
    path.write_bytes(transport.encode(transport.receipt(pins, expected)))
    with pytest.raises(ValueError):
        transport.verify(tmp_path, "both", path)


def test_previous_installation_only_record_cannot_pass_as_a_lesson(trial, tmp_path):
    transport, pins, _ = trial
    old = lesson.installer_expected(pins, "1" * 64, "2" * 64)
    path = tmp_path / "old.json"
    path.write_bytes(transport.encode(transport.receipt(pins, old)))
    with pytest.raises(ValueError):
        transport.verify(tmp_path, "both", path)


@pytest.mark.parametrize("change", ["omitted", "swapped", "duplicate", "wrong_edition"])
def test_success_requires_lesson_after_login_in_both_guests(trial, change):
    transport, pins, expected = trial
    lines = ["VZ OK", "Linux test aarch64", 'PRETTY_NAME="Ubuntu 24.04 LTS"']
    lines += [name + ": OK" for name in pins]
    lines += ["linux/arm64", "v26.15.1", "AG-START both", "AG-CACHE verified"]
    for edition in ("standard", "google"):
        lines.extend(f"AG-{stage} {edition}" for stage in (
            "SETUP", "PREFLIGHT", "INSTALLED", "GRADER", "ADMIN", "LESSON", "VERIFIED"))
    lines += ["AG-REPORT " + sha256(transport._raw(expected)).hexdigest(), "FINISHED", "[VM] trial result 0",
              "0", "[VM] complete", "[VM] stopping engine", "STOP"]
    transport.transcript(lines, pins, expected)
    index = lines.index("AG-LESSON google")
    if change == "omitted":
        lines.pop(index)
    elif change == "swapped":
        lines[index - 1], lines[index] = lines[index], lines[index - 1]
    elif change == "duplicate":
        lines.insert(index, lines[index])
    else:
        lines[index] = "AG-LESSON standard"
    with pytest.raises(ValueError):
        transport.transcript(lines, pins, expected)


def test_guest_is_isolated_and_uses_installer_credentials_only():
    code = lesson.driver()
    assert "InstructorIdentityStore" not in code and "store.create" not in code
    assert 'username="owner"' in code and "sys.stdin.buffer" in code
    assert "HTTPSConnection" in code and "ssl.create_default_context" in code
    assert "portal.student" in code and "client_secret" not in code
    assert "exercise_python" in lesson.guest().decode()
    assert "AG-LESSON" not in lesson.installer_guest().decode()


def test_legacy_install_and_course_guest_bytes_are_unchanged():
    assert sha256(lesson.installer_guest()).hexdigest() == "2f43366384fcb593062eeab931afbf2bb9256254a7d6c371e4045a8c130fb7b0"
    assert sha256(lesson.guest()).hexdigest() == "5d9c65c89e2145c5d12cbb83b26c920e203a2c2cad5985f55650cc9c847c73b4"
    code = lesson.guest(release=lesson.base.COURSE)
    assert b"43753621c90a" not in code
    assert b"AG-REHEARSAL" in code and b"rehearse-restore" in code
    assert b"course-lessons" in code
    for digest in lesson.base.resolve(lesson.base.COURSE).manifests.values():
        assert digest.encode() in code
    with pytest.raises(ValueError):
        lesson.guest(release="unreviewed")


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("change", ["acceptance", "resubmission", "recovery", "submissions", "wrong_pin", "manifest"])
def test_course_release_rejects_rehashed_partial_progress_and_restore(tmp_path, monkeypatch, edition, change):
    release = lesson.base.COURSE
    names = [f"Autograde-Classroom-{release}-{ed}-arm64.zip" for ed in ("standard", "google")]
    pins = {name: sha256(name.encode()).hexdigest() for name in names}
    pins["offline_install_guest.py"] = sha256(lesson.guest(release=release)).hexdigest()
    good = lesson.expected(pins, "1" * 64, "2" * 64, release=release)
    monkeypatch.setattr(lesson.base, "material", lambda media, driver, *, release: (pins, deepcopy(good)))
    channel = lesson.transport(tmp_path, release=release)
    path = tmp_path / "receipt.json"
    path.write_bytes(channel.encode(channel.receipt(pins, good)))
    assert channel.verify(tmp_path, "both", path) == good
    row = good["editions"][edition]
    if change == "acceptance":
        row["lesson"]["overview"][1] = [1, 1]
    elif change == "resubmission":
        row["lesson"]["overview"][-1] = [1, 2]
    elif change == "recovery":
        del row["rehearsal"]
    elif change == "submissions":
        row["rehearsal"]["counts"]["receipts"] = 1
    elif change == "wrong_pin":
        row["rehearsal"]["wrong_pin_rejected"] = False
    else:
        row["source_manifest_sha256"] = lesson.base.kit.MANIFESTS[edition]
    path.write_bytes(channel.encode(channel.receipt(pins, good)))
    with pytest.raises(ValueError):
        channel.verify(tmp_path, "both", path)


@pytest.mark.parametrize("accepted,submitted", [(0, 0), (1, 0), (1, 1)])
def test_guest_recognizes_real_rendered_progress_only_for_expected_assignment(accepted, submitted):
    from types import SimpleNamespace
    from autograde.instructor_course_start import open_lessons

    script = lesson.driver(release=lesson.base.COURSE)
    # Only exercise the read-only panel assertion on the host, never the guest client.
    part = script[script.index("def progress("):script.index('"""Guest-only first-lesson probe.')]
    env = {"STUDENT": "990001"}
    exec(part, env)
    course = "/courses/intro/instructor"
    item = dict(title="캠퍼스 자전거 대여료 계산하기", title_context="", assignment_id="bicycle",
                submitted_students=submitted, enrolled=1, accepted_students=accepted, due_at=None,
                waiting=0, errors=0)
    html = open_lessons(course, dict(count=1, items=[item], generated_at="2026-01-01T00:00:00Z"),
                        "2026-01-01 09:00", results=True)
    instructor = SimpleNamespace(request=lambda _: html.encode())
    args = (instructor, course, "bicycle", accepted, submitted)
    assert env["progress"](*args) == [accepted, submitted]
    for bad in (html.replace("assignment_id=bicycle", "assignment_id=other"),
                html.replace("과제 1개", "과제 2개"), html.replace("IDE 수락", "처리 오류")):
        html = bad
        with pytest.raises(AssertionError):
            env["progress"](*args)
