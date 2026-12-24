"""Compare the instructor's actual semester exports across two disposable installations.

Use a new MFA session on each server. Only hashes of the synthetic exports and
private draft travel in the additional handover file. Never edit the backup.
"""
from dataclasses import replace
import csv
from hashlib import sha256
from html import unescape
import io
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import stat
import tempfile
import time
from urllib.parse import urlencode
import zipfile

from autograde.platform_bundle import BundleStore
from classroom_https import ROOT
from institution_capacity_export import _download, _object
from recovered_python_class import _check_history, _check_portal, _teacher


_CODE = ROOT / "src/autograde/workshops/python_bicycle/instructor"
_TITLE = "부호가 있는 두 정수의 합"


def _require(ok, stage):
    if not ok:
        raise RuntimeError("Synthetic semester recovery check failed: " + stage)


def _fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _report(grades, archive, state, policy, selected, latest_id):
    """Bind the signed download pair to the exact expected student receipt and file."""
    sid, score, digest, version, source = selected
    rows = csv.DictReader(io.StringIO(grades.decode("utf-8-sig"), newline=""), strict=True)
    row, = rows
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        _require(len(bundle.namelist()) == len(set(bundle.namelist())) == 5, "ZIP entries")
        _require(bundle.read("grades.csv") == grades, "embedded CSV")
        report = json.loads(bundle.read("manifest.json"), object_pairs_hook=_object)
        student, = report["students"]
        cell, = student["cells"]
        _require(row["학번"] == student["student_key"] == "990001" and student["active"] is True,
                 "roster")
        column, = report["assignments"]
        _require(report["course_key"] == state.course and report["policy"] == policy
                 and cell["assignment_id"] == column["assignment_id"] == state.assignment
                 and re.fullmatch("[a-f0-9]{64}", report["snapshot_id"]), "selection")
        _require(rows.fieldnames == ["학번", "이름", column["title"], "총점"] and len(row) == 4
                 and row["이름"] == student["name"]
                 and float(row[column["title"]]) == float(row["총점"]) == student["total"] == score,
                 "CSV grade")
        _require((cell["submission_id"], cell["score"], cell["source_digest"], cell["version"])
                 == (sid, score, digest, version) and cell["latest"]["submission_id"] == latest_id,
                 "manifest grade and receipts")
        _require(bundle.read(cell["directory"] + "/main.py") == source, "submitted source")
    # Each new preview has a new issue time. Keep all student timestamps and the
    # stable report snapshot ID so even a changed receipt with the same score fails.
    _require(report.pop("as_of"), "preview time")
    return _fingerprint((row, report, sha256(source).hexdigest()))


def _semester(teacher, state, *, resubmission=None):
    best = state.final, 100, state.final_digest, 2, (_CODE / "solution.py").read_bytes()
    latest = resubmission or best
    base = f"/courses/{state.course}/instructor/semester-results"
    return {policy: _report(*_download(teacher, base, policy), state, policy, selected, latest[0])
            for policy, selected in (("latest", latest), ("best", best))}


def _draft(teacher, course):
    """Find the existing checked table through the catalog, without creating or publishing a draft."""
    base = f"/courses/{course}/instructor"
    search = urlencode({"q": _TITLE, "visibility": "draft"})
    page = teacher.request(base + "/assignments?" + search).decode()
    paths = set(re.findall(r'href="(' + re.escape(base) + r'/drafts/draft_[A-Za-z0-9_-]+)(?:\?[^"]*)?"', page))
    _require(_TITLE in page and len(paths) == 1, "private table catalog")
    path, = paths
    editor = teacher.request(path).decode()
    _require("data-case-batch" in editor and _TITLE in editor, "table editor")
    links = re.findall(r'<a [^>]*data-student-preview-link[^>]*href="([^"]+)"', editor)
    _require(links and unescape(links[0]).split("?")[0] == path + "/student-preview", "preview link")
    preview = teacher.request(unescape(links[0])).decode()
    _require("기본 덧셈" in preview and "음수 결과를 그대로 출력하세요." in preview
             and re.search(r"\b60(?:\.0+)?\s*(?:점|/|／)", preview)
             and not any(private in preview for private in
                         ("부호 확인", "-10 1", "print(abs(x + y))", "print(x + y)")), "student preview")
    with zipfile.ZipFile(io.BytesIO(teacher.request(path + "/downloads/grading.zip"))) as bundle:
        files = {name: bundle.read(name) for name in ("tests.json", "solution/main.py", "negative/main.py")}
    public, hidden = json.loads(files["tests.json"])["tests"]
    _require((public["weight"], hidden["weight"]) == (60, 40) and public["practice"] and public["public"]
             and not hidden["public"] and not hidden.get("practice") and hidden["input"] == "-10 1"
             and hidden["output"] == "-9\n", "private grading tests")
    return _fingerprint([path, {name: sha256(data).hexdigest() for name, data in files.items()}])


def _baseline(teacher, state):
    result = _semester(teacher, state)
    if (ROOT / "src/autograde/instructor_case_batch.py").is_file():
        result["draft"] = _draft(teacher, state.course)
    return result


def _consume(path):
    with open(path, encoding="ascii", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW)) as stream:
        info = os.fstat(stream.fileno())
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not info.st_mode & 0o077
                 and info.st_uid == os.getuid() and info.st_size <= 1024, "private evidence file")
        data = json.load(stream, object_pairs_hook=_object)
    path.unlink()
    return data


def capture(state, web, transfer):
    """Run on the source while it is still live, before creating either backup."""
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    teacher, csrf = _teacher(demo, state, web)
    state = replace(state, counter=int(time.time()) // 30)
    evidence = _baseline(teacher, state)
    teacher.request("/instructor/logout", form=dict(csrf=csrf), expected=(303,))
    teacher.request("/instructor/api/v1/bootstrap", expected=(401,))
    with open(transfer / "semester.json", "x", encoding="ascii",
              opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        json.dump(evidence, stream)
    print("Recovery baseline verified · latest and best CSV and ZIP", flush=True)
    return state


def verify_recovered(state, web, api, transfer):
    """Verify the replacement before any new submission, then rerun both report policies."""
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    teacher, csrf = _teacher(demo, state, web)
    print("Recovery login verified", flush=True)
    evidence = _baseline(teacher, state)
    _require(evidence == _consume(transfer / "semester.json"), "cross-server snapshot comparison")
    if "draft" in evidence:
        print("Recovered table verified · private tests, source and student preview", flush=True)
    portal = demo["Browser"](web)
    token = portal.request("/student/api/bootstrap")["result"]["csrf"]
    auth = portal.request("/student/api/login", form=dict(student_key="990001", password=state.pin, csrf=token))
    _require(auth["result"]["student"] == {"student_key": "990001", "verified": True}, "student login")
    course = "/student/api/course/" + state.course
    first = state.first, 60, state.first_digest
    final = state.final, 100, state.final_digest
    _check_portal(portal, course, state.assignment, final, first)
    selected = portal.request(course)["result"]
    claim = portal.request(course + "/claims", form=dict(assignment_id=state.assignment,
                            csrf=selected["csrf"], request_id=secrets.token_hex(16)))["result"]["claim"]
    _require(claim["api_url"] == api.public_base_url, "restored API origin")
    student = demo["redeem"](api, claim["code"], state.assignment)
    _check_history(student, state.assignment, [final, first])
    source = (_CODE / "partial.py").read_bytes() + b"\n# after recovery\n"
    with tempfile.TemporaryDirectory() as folder:
        sid, result = demo["submit"](student, state.assignment, BundleStore(Path(folder).resolve()), source)
    previous = result["previous_best"]
    _require(sid not in {state.first, state.final} and result["score"] == 60
             and (previous["submission_id"], previous["score"]) == final[:2], "new grade and previous best")
    current = sid, 60, result["source_sha256"]
    _check_portal(portal, course, state.assignment, current, final)
    _check_history(student, state.assignment, [current, final, first])
    _semester(teacher, state, resubmission=(*current, 3, source))
    print("Recovered semester verified · latest and best CSV and ZIP before and after resubmission", flush=True)
    student.request("/v1/sessions/current", method="DELETE", expected=(204,))
    student.request("/v1/accepted-assignments", expected=(401,))
    portal.request("/student/api/logout", form=dict(csrf=auth["result"]["csrf"]))
    _require(not portal.request("/student/api/bootstrap")["result"]["authenticated"], "student logout")
    teacher.request("/instructor/logout", form=dict(csrf=csrf), expected=(303,))
    teacher.request("/instructor/api/v1/bootstrap", expected=(401,))
    print("Recovered installation · MFA, gradebook, 3 verified sources, 60 -> 100 -> 60, previous 100, logout", flush=True)
