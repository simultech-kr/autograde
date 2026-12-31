"""Exercise the dashboard upgrade evidence without starting servers or Docker."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import shutil
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(os.name != "posix", reason="institution server runs on POSIX")


@pytest.fixture
def checks(monkeypatch):
    suite = ROOT / "tests/isolated"
    monkeypatch.syspath_prepend(str(ROOT))
    monkeypatch.syspath_prepend(str(suite))
    return SimpleNamespace(**runpy.run_path(str(suite / "test_python_dashboard_upgrade.py")))


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_web_only_upgrade_requires_exact_prior_and_same_edition_practice_build(checks, edition, other):
    from scripts import build_classroom_update as classroom
    from test_institution_own_lesson import OUTPUT_LOCATION, PUBLIC_REVIEW

    assert classroom.PRACTICE == PUBLIC_REVIEW
    assert classroom.FEEDBACK == OUTPUT_LOCATION
    assert checks._transition(classroom.PORTAL[edition], OUTPUT_LOCATION[edition]) == (checks.FEEDBACK, edition)
    assert checks._transition(OUTPUT_LOCATION[edition], PUBLIC_REVIEW[edition]) == (checks.PRACTICE, edition)
    for pair in ((classroom.PORTAL[edition], PUBLIC_REVIEW[edition]), (OUTPUT_LOCATION[edition], PUBLIC_REVIEW[other]),
                 (PUBLIC_REVIEW[edition], OUTPUT_LOCATION[edition]), (PUBLIC_REVIEW[edition], PUBLIC_REVIEW[edition]),
                 (OUTPUT_LOCATION[edition], None), (OUTPUT_LOCATION[edition], "f" * 64)):
        with pytest.raises(pytest.UsageError):
            checks._transition(*pair)


def test_reviewed_practice_rejects_prior_release_comparator(checks, tmp_path, monkeypatch):
    prior_tool = tmp_path.resolve() / "tool.pyz"
    prior_tool.write_bytes(b"prior comparison")
    monkeypatch.setitem(checks.COMPARATORS, checks.FEEDBACK, ("R10.49.30", sha256(prior_tool.read_bytes()).hexdigest(), "index"))
    monkeypatch.setenv("AUTOGRADE_TEST_RECEIPT_COMPARATOR", str(prior_tool))
    with pytest.raises(pytest.UsageError):
        checks._receipt_comparator(tmp_path, checks.PRACTICE)
    assert not (tmp_path / "Autograde-Compare.pyz").exists()


def test_portal_practice_requires_all_reviewed_features_in_the_served_chunk(checks, tmp_path):
    # Exercise the real HTTPS tag parser and local bundle comparison with a tiny fixture.
    relative = "static/chunks/app/student/page-1a.js"
    file = tmp_path / "source/web/.next" / relative
    file.parent.mkdir(parents=True)
    old = "practice-editor-guidance practice-editor-compare 복습하러 가기".encode()
    features = ("practice-difference", "practice-editor-first-failure", "web-submission-resume",
                "마지막 줄바꿈 수가 다릅니다", "다른 .py 파일 선택")
    updated = old + " ".join(features).encode()
    served = {
        "/app/student": f'<script defer src="/app/_next/{relative}"></script>'.encode(),
        "/app/_next/" + relative: old,
    }
    portal = SimpleNamespace(request=served.__getitem__)
    file.write_bytes(old)
    checks._guided_assets(tmp_path, portal, enabled=True, practice=False)
    file.write_bytes(updated)
    with pytest.raises(AssertionError):
        checks._guided_assets(tmp_path, portal, enabled=True, practice=True)
    served["/app/_next/" + relative] = updated
    checks._guided_assets(tmp_path, portal, enabled=True, practice=True)
    with pytest.raises(AssertionError):
        checks._guided_assets(tmp_path, portal, enabled=True, practice=False)
    for marker in features:
        partial = updated.replace(marker.encode(), b"")
        served["/app/_next/" + relative] = partial
        file.write_bytes(partial)
        with pytest.raises(AssertionError):
            checks._guided_assets(tmp_path, portal, enabled=True, practice=True)


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_only_consecutive_vendor_updates_of_the_same_edition(checks, edition, other):
    pins = runpy.run_path(str(checks.PREPARE))
    prior, base, new = (pins[key] for key in ("GUIDED", "MAINTENANCE", "WEB_VENDOR"))
    assert checks._transition(prior[edition], base[edition]) == (checks.MAINTENANCE, edition)
    assert checks._transition(base[edition], new[edition]) == (checks.WEB_VENDOR, edition)
    assert pins["TRANSITIONS"][19] == checks.WEB_VENDOR
    for pair in ((base[edition], new[other]), (new[edition], base[edition]),
                 (prior[edition], new[edition]), (new[edition], new[edition])):
        with pytest.raises(pytest.UsageError):
            checks._transition(*pair)


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_bulk_studio_upgrade_requires_the_reviewed_same_edition_pair(checks, edition, other):
    pins = runpy.run_path(str(checks.PREPARE_READINESS))
    previous, current, candidate = (pins[key] for key in ("DELIVERY", "COHORT", "BULK"))
    assert checks._transition(previous[edition], current[edition]) == (checks.COHORT, edition)
    assert checks._transition(current[edition], candidate[edition]) == (checks.BULK, edition)
    assert pins["BULK_TRANSITION"] == checks.BULK
    for pair in ((previous[edition], candidate[edition]), (current[edition], candidate[other]),
                 (candidate[edition], current[edition]), (candidate[edition], candidate[edition]),
                 (current[edition], None), (current[edition], "f" * 64)):
        with pytest.raises(pytest.UsageError):
            checks._transition(*pair)


@pytest.mark.parametrize("edition", ["readiness", "delivery", "bulk"])
def test_download_check_opens_only_the_reviewed_bulk_studio(checks, monkeypatch, edition):
    env = checks._delivery_check.__globals__
    pages = {"readiness": b"ready", "delivery": b"delivery", "bulk": b'<dialog id="bulk-dialog"></dialog>'}
    for label, contents in pages.items():
        monkeypatch.setitem(env, label.upper() + "_STUDIO", sha256(contents).hexdigest())
    opened, denied = [], []
    monkeypatch.setitem(env, "_bulk_modal", opened.append)
    updated = edition != "readiness"
    bulk = edition == "bulk"
    sent = pages[edition]

    def teacher(path, *, form=None, expected=(200,)):
        if path.endswith("/assignments"):
            return "Python 배포 점검".encode() if updated else b""
        if path.endswith("/import"):
            return "3 채점 기준 → 여러 테스트 추가".encode() if bulk else b""
        if path.endswith("?review=delivery"):
            return ('현재 페이지에서 1개 점검 · 검토 필요 0개 · 확인 불가 0개 '
                    '자동 점검에서 발견된 항목 없음 id="delivery-review"').encode()
        assert path.endswith("/tools/python-editor") and form["studio"] == "yes"
        if form["private_copy"] == "no":
            assert expected == (400,)
            denied.append("confirmation")
            return b""
        assert form == dict(csrf="instructor-only", private_copy="yes", studio="yes")
        return sent

    def student(path, *, expected, form=None):
        if path.endswith("/tools/python-editor"):
            assert expected == (401, 403) and form["csrf"] != "instructor-only"
            denied.append("student")
            return b""
        assert path.endswith("?review=delivery") and expected == (303,)
        return "/instructor/login"

    def check():
        checks._delivery_check({"field": lambda *args: "instructor-only"},
                               SimpleNamespace(request=teacher), SimpleNamespace(request=student),
                               SimpleNamespace(course="test"), updated=updated, bulk=bulk)

    check()
    assert opened == ([sent] if bulk else [])
    assert denied == (["student", "confirmation"] if bulk else [])
    opened.clear()
    sent += b"unreviewed change"
    with pytest.raises(pytest.fail.Exception, match="Incorrect installed instructor editor"):
        check()
    assert not opened


def test_reopened_group_validates_each_student_against_the_original_answer(checks):
    from autograde.instructor_guidance_followup import _entry, _url

    trial = SimpleNamespace(course="test", assignment="bicycle")
    base = f"/courses/{trial.course}/instructor"
    stamp = "2026-05-01T11:12:13Z"
    recipients = {}
    rows = []
    for key, passed in (("990002", True), ("990003", False)):
        record = dict(submission_id="old-" + key, instructor_guidance=dict(acknowledged_at=stamp))
        recipients[key] = None, None, record
        rows.append(_entry(base, dict(
            student_key=key, status="improved" if passed else "waiting",
            updated_at=stamp, acknowledged_at=stamp, latest_received_at=stamp if passed else None,
            submission_id=record["submission_id"], version=1, score=60, latest_id="new-" + key,
            latest_score=100, latest_version=2, delta=40 if passed else None, repeated=[], regressed=[],
            resolved=[3, 4], focus="passed" if passed else None), "테스트 3"))

    def request(path):
        if path.endswith("&view=groups"):
            link = _url(base, trial.assignment, token="reopened")
            return (f'<a href="{link}" data-testid="followup-reopen" '
                    'aria-label="테스트 3 · 실패 · 2명 변화 보기">2명 변화 보기</a>').encode()
        assert path == base + "/submissions/guidance-followup?assignment_id=bicycle&batch=reopened"
        return "".join(rows).encode()

    teacher = SimpleNamespace(request=request)
    retries = {"990002": dict(submission_id="new-990002")}
    checks._saved_group(teacher, trial, recipients, retries)
    rows[0] = rows[0].replace("new-990002", "new-990003")
    with pytest.raises(pytest.fail.Exception, match="original note"):
        checks._saved_group(teacher, trial, recipients, retries)


@pytest.fixture
def installation(tmp_path):
    root = tmp_path.resolve()
    bundle = root / "source/scripts/deploy/web_vendor/semver"
    runtime = root / "source/web/node_modules/next/dist/compiled/semver"
    for destination in (bundle, runtime):
        shutil.copytree(ROOT / "scripts/deploy/web_vendor/semver", destination)
    (root / "installation.json").write_text(json.dumps({"binaries": {"node": shutil.which("node")}}))
    return root, bundle, runtime


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node.js")
def test_installed_next_resolves_the_reviewed_files(checks, installation):
    root, _, _ = installation
    checks._installed_vendor(root, updated=True)
    with pytest.raises(AssertionError):
        checks._installed_vendor(root, updated=False)


@pytest.mark.parametrize("index", [1, 2], ids=["packaged", "installed"])
@pytest.mark.parametrize("damage", ["index.js", "LICENSE", "package.json", "symlink", "hardlink", "extra"])
def test_receipt_rejects_incomplete_or_substituted_semver(checks, installation, index, damage):
    folder = installation[index]
    if damage in ("symlink", "hardlink"):
        file = folder / "index.js"
        moved = file.rename(installation[0] / "external.js")
        if damage == "symlink":
            file.symlink_to(moved)
        else:
            file.hardlink_to(moved)
    else:
        (folder / damage).write_bytes(b"incorrect")
    with pytest.raises(AssertionError):
        checks._installed_vendor(installation[0], updated=True)
