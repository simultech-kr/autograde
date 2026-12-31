"""Opt-in delivery rehearsal. Only generated accounts and loopback HTTPS are used."""
from __future__ import annotations

from contextlib import closing, contextmanager
import base64
import csv
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
from html import unescape
import io
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit
import zipfile

import pytest

from autograde.assignment_admin import AssignmentAdminService
from autograde.course_admin import CourseAdminService
from autograde.instructor_sessions import totp
from autograde.platform_bundle import BUNDLE_MANIFEST_NAME, BundleStore
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from classroom_https import _certificate, _ports, _stop, ROOT
from test_python_https_classroom import _export, _login
from test_python_lesson_export import _expected_course_shell
from institution_capacity import enroll_one


_PORTAL_TEMPLATE = "config/nginx-autograde-portal.conf.example"
_SEMESTER_CHECK = "src/autograde/semester_check.py"
_DIRECT_CLAIM = "location ~ ^/courses/[a-z0-9_-]+/claims$ {"
_PRACTICE_MODULE = "src/autograde/instructor_check_feedback.py"
_WORKSHOP_CATALOG = "src/autograde/workshops/python_lessons.json"
_CAFE_BANK = "src/autograde/workshops/python_cafe.json"
_TERM_IMPORT = "src/autograde/python_term_import.py"
_RECEIPT_FEEDBACK = "src/autograde/instructor_feedback.py"
_STUDENT_ATTEMPTS = "src/autograde/student_attempt_view.py"
_RESULTS_SETTINGS = "src/autograde/instructor_results_settings.py"
_PORTAL_PRACTICE = "src/autograde/python_lab_sharing.py"
_PRACTICE_FRAME = "web/src/app/python-lab/frame/route.ts"
_PRACTICE_EDITOR = "web/src/features/student/PracticeEditor.tsx"
_TABLE_MODULE = "src/autograde/instructor_case_batch.py"


def _has_precheck(source):
    module = source / "src/autograde/instructor_teaching.py"
    return module.is_file() and b"def render_python_precheck(" in module.read_bytes()


def _has_term_schedule(source):
    module = source / _TERM_IMPORT
    return module.is_file() and b"def _schedule(" in module.read_bytes()


def _has_grading_progress(source):
    module = source / "src/autograde/instructor_results_query.py"
    return module.is_file() and b"progress_only" in module.read_bytes()


def _has_case_comparison(source):
    path = source / "src/autograde/instructor_case_insights.py"
    return path.is_file() and b"def _comparison(" in path.read_bytes()


def _check_adjacent(teacher, student, course, assignment, latest, change, *, feedback=False):
    """Inspect the actual single-learner course over HTTPS on either side of a switch."""
    results = f"/instructor/api/v1/courses/{course}/results?"
    detail = f"/courses/{course}/instructor/assignments/{assignment}"
    query = urlencode(dict(assignment_id=assignment, case_filter=f"{change}:3"))
    student.request(results + query, expected=(401,))
    snapshot = teacher.request(results + query)
    assert snapshot["total"] == 1 and [row["submission_id"] for row in snapshot["rows"]] == [latest]
    cases = snapshot["case_insights"]["cases"]
    case, = [item for item in cases if item["index"] == 3]
    assert case["compared"] == 1 and case[change] == 1
    assert sum(case[key] for key in ("resolved", "repeated", "regressed")) == 1
    assert f'case_filter={change}%3A3' in teacher.request(detail).decode()
    page = teacher.request(f"/courses/{course}/instructor/submissions?{query}&legacy=1").decode()
    anchor = "#review-case-3" if feedback else ""
    assert 'id="case-review"' in page and f'/submissions/{latest}{anchor}"' in page
    assert b'case-comparison-' not in teacher.request(detail + "/teach/3")
    print(f"Adjacent results verified · {change} and latest code, student denied", flush=True)


def _check_receipt_feedback(teacher, student, course, code, records, phase, *, restored=False):
    """Verify the exact selected attempt, including attempts written by the other release."""
    tests = json.loads((code / "tests.json").read_bytes())["tests"]
    base = f"/courses/{course}/instructor/submissions/"
    assert student.request(base + records[-1][0], expected=(303,)) == "/instructor/login"
    assert {score for _, score, _ in records} == {60, 100}
    for sid, score, digest in records:
        page = unescape(teacher.request(base + sid).decode())
        assert digest in page and "main.py" in page
        if restored:
            assert "위에서 확인할 파일을 선택하세요" in page and f"점수 {score} / 100" in page
            source = unescape(teacher.request(base + sid + "/files/0").decode())
            for text in (page, source):
                assert 'data-testid="submission-feedback"' not in text and "review-case-3" not in text
                assert tests[2]["hint"] not in text
        else:
            assert f"선택한 제출</span><strong>{score} / 100</strong>" in page
            assert 'data-testid="submission-feedback"' in page and 'id="review-case-3"' in page
            detail, source = page.split('id="review-source"', 1)
            assert ("실패 2 · 통과 3" if score == 60 else "통과 5") in detail
            for n, case in enumerate(tests, 1):
                assert case["evaluation"] in detail
                assert (case["hint"] in detail) == (score == 60 and n in (3, 4))
                # Authored hints are public even when the input and output are hidden.
                for value in (case["title"], "입력: " + case["input"].strip(),
                              "예상 출력: " + case["output"].strip()):
                    assert (value in detail) == case["public"]
        assert "print(rental_fee(minutes))" in source
        assert ("blocks += 1" in source) == (score == 100)
    if restored:
        print("Receipt feedback rollback verified · prior viewer, original scores and sources, student denied", flush=True)
    else:
        print(f"Receipt feedback verified · {phase} selected scores, hints, private cases and student denial", flush=True)


def _page_chunk(root, page, *, student):
    """Check the JS actually referenced by the live page, not a stale bundle on disk."""
    html = page.request("/app/student" if student else "/app").decode()
    folder = "student/" if student else ""
    path, = re.findall(rf'<script [^>]*src="(/app/_next/static/chunks/app/{folder}page-[a-f0-9]+\.js)"', html)
    chunk = page.request(path)
    assert chunk == (root / "source/web/.next" / path.removeprefix("/app/_next/")).read_bytes()
    return chunk


def _check_progress_assets(root, web, *, enabled):
    page = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))["Browser"](web)
    assert (b"grading-progress" in _page_chunk(root, page, student=False)) is enabled
    assert ("마감 전 공식 제출 접수 완료".encode() in _page_chunk(root, page, student=True)) is enabled


def _check_browser_practice(root, web, phase, *, enabled=True):
    page = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))["Browser"](web)
    chunk = _page_chunk(root, page, student=True)
    path = "/app/python-lab/frame"
    for marker in (b"practice-open", path.encode()):
        assert (marker in chunk) is enabled
    panel = root / "source" / _PRACTICE_EDITOR
    renewal = enabled and panel.is_file() and b"practice-editor-renew-submit" in panel.read_bytes()
    assert (b"practice-editor-renew-submit" in chunk) is renewal
    if not enabled:
        page.request(path, expected=(404,))
        print("Browser practice rollback verified · prior portal, frame absent", flush=True)
        return
    origin = urlsplit(web.public_base_url)
    assert origin.scheme == "https" and origin.hostname == "127.0.0.1" and origin.port
    with closing(http.client.HTTPSConnection(origin.hostname, origin.port, timeout=20,
                                              context=web.demo_tls_context)) as connection:
        connection.request("GET", path)
        response = connection.getresponse()
        body = response.read()
    assert response.status == 200 and response.getheader("Set-Cookie") is None
    assert response.headers.get_content_type() == "text/html"
    assert "no-store" in response.getheader("Cache-Control", "")
    assert response.getheader("X-Frame-Options") == "SAMEORIGIN"
    script, = re.findall(b"<script>(.*?)</script>", body, re.S)
    assert b"ag-python-ready-v1" in script
    digest = base64.b64encode(hashlib.sha256(script).digest()).decode("ascii")
    assert set(response.getheader("Content-Security-Policy", "").split("; ")) == {
        "default-src 'none'", "base-uri 'none'", "form-action 'none'", "connect-src 'none'",
        "frame-ancestors 'self'", "sandbox allow-scripts", "worker-src blob:",
        f"script-src 'sha256-{digest}' 'wasm-unsafe-eval'",
    }
    print(f"Browser practice verified · {phase} portal, isolated frame and script digest", flush=True)


def _check_student_assets(root, web, *, recovery, follow_up=None):
    page = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))["Browser"](web)
    chunk = _page_chunk(root, page, student=True)
    assert b"/student/api/bootstrap" in chunk
    for text in ("로그인 응답을 기다리고 있습니다", "비밀번호를 다시 보내지 않고 로그인 상태를 확인하고 있습니다"):
        assert (text.encode() in chunk) is recovery
    if follow_up is not None:
        for text in ("자동채점 만점입니다", "IDE에서 코드를 수정하고 저장한 뒤 공식 제출하세요"):
            assert (text.encode() in chunk) is follow_up


def _check_claim_limits(text):
    """Verify the direct form uses the course budget while logins retain their limits."""
    preamble, web_server, _ = text.split("\nserver {\n")

    def limits(location):
        assert web_server.count(location) == 1
        block = web_server.split(location, 1)[1].split("}", 1)[0]
        assert "proxy_pass http://127.0.0.1:18081;" in block
        return [line.strip() for line in block.splitlines() if line.strip().startswith("limit_req ")]

    assert "limit_req_zone $binary_remote_addr zone=portal_web:10m rate=10r/s;" in preamble
    assert "limit_req_zone $server_name zone=portal_signin:1m rate=8r/s;" in preamble
    assert "limit_req_zone $binary_remote_addr zone=portal_course:2m rate=10r/s;" in preamble
    assert limits(_DIRECT_CLAIM) == ["limit_req zone=portal_course burst=160 nodelay;"]
    web_limit = "limit_req zone=portal_web burst=100 nodelay;"
    assert limits("location = /student/api/login {") == [web_limit, "limit_req zone=portal_signin burst=64 delay=4;"]
    assert limits("location / {") == [web_limit]


def _extract_release(archive, digest, destination):
    # Run each installer's code only from the bytes checked against the
    # separate pin. Never trust a checksum supplied inside the same download.
    if not archive.is_absolute() or archive.is_symlink() or not archive.is_file():
        raise ValueError("Use an absolute path to a regular installation archive")
    data = archive.read_bytes()
    if not re.fullmatch("[0-9a-fA-F]{64}", digest) or hashlib.sha256(data).hexdigest() != digest.lower():
        raise ValueError("Institution archive checksum mismatch")
    kit = destination / "Autograde-Institution-Python"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        names = tar.getnames()
        if (len(set(names)) != len(names) or any(not member.isfile() or not member.name.startswith(kit.name + "/")
                or ".." in Path(member.name).parts for member in tar)):
            raise ValueError("Unexpected institution archive contents")
        tar.extractall(destination, filter="data")
    entries = {}
    for line in (kit / "SHA256SUMS").read_text().splitlines():
        checksum, path = line.split("  ", 1)
        if path in entries or not path or Path(path).is_absolute() or ".." in Path(path).parts:
            raise ValueError("Invalid release path")
        entries[path] = checksum
    actual = {p.relative_to(kit).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in kit.rglob("*") if p.is_file() and p != kit / "SHA256SUMS"}
    assert actual == entries and "source/scripts/deploy/deploy.py" in entries
    return kit / "source"


def _candidate_release(stage, env, archive, pin):
    if archive is None and pin is None:
        archive = stage / "kit.tar.gz"
        args = [sys.executable, "-I", "-B", ROOT / "scripts/build_python_institution.py", "--trial", "--output"]
        pin = json.loads(subprocess.check_output([*args, archive], env=env, timeout=120))["sha256"]
    elif not archive or not pin:
        raise pytest.UsageError("Provide both --candidate-archive and --candidate-sha256")
    candidate = _extract_release(Path(archive), pin, stage)
    print("Trial archive", pin.lower(), flush=True)
    return candidate


@contextmanager
def _proxy(root, conf, env, web):
    proxy = subprocess.Popen(["nginx", "-p", str(root) + "/", "-c", conf, "-g", "daemon off;"], env=env)
    try:
        browser = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))["Browser"](web)
        for attempt in range(100):
            if proxy.poll() is not None:
                raise RuntimeError("Trial proxy failed")
            try:
                browser.request("/readyz")
                break
            except ConnectionRefusedError:
                time.sleep(.1)
        else:
            raise RuntimeError("Trial proxy was not ready")
        yield
    finally:
        _stop(proxy)


def _init_account(command, env, password):
    """Use the real interactive CLI without ever sending credentials in argv or logs."""
    import pty
    import select
    import termios

    master, slave = pty.openpty()
    try:
        with subprocess.Popen(command, stdin=slave, stderr=slave, stdout=slave,
                              start_new_session=True, env=env) as proc:
            try:
                for _ in range(2):
                    output = b""
                    deadline = time.monotonic() + 15
                    while not output.endswith(b": "):
                        if proc.poll() is not None or time.monotonic() >= deadline:
                            raise RuntimeError("Administrator setup did not reach a password prompt")
                        if select.select([master], [], [], .1)[0]:
                            output += os.read(master, 4096)
                    if termios.tcgetattr(slave)[3] & termios.ECHO:
                        raise RuntimeError("Password prompt is not private")
                    os.write(master, password.encode() + b"\n")
                if proc.wait(timeout=15):
                    raise RuntimeError("Administrator setup failed")
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)


def _check_workshop_draft(teacher, demo, base, phase, saved, *, retained=False):
    """Read exact instructor files through the running server on both sides of a switch."""
    listing = teacher.request(base + "/assignments/new")
    marker = b'data-workshop="python-02-signal"'
    if phase != "rollback" or retained:
        assert listing.count(b'data-workshop="') == 5 and listing.count(marker) == 1
    else:
        assert marker not in listing
    if phase == "rollback":
        path, expected = saved
    else:
        signal = listing.split(marker)[1].split(b"</details>")[0]
        field = demo["field"]
        form = {key: field(signal, key) for key in ("csrf", "creation_key", "preset")}
        assert form["preset"] == "python-02-signal"
        path = teacher.request(base + "/drafts", expected=(303,), form=form)
        assert path.startswith(base + "/drafts/")
        assert teacher.request(base + "/drafts", expected=(303,), form=form) == path
    html = teacher.request(path).decode()
    assert "가장 긴 연속 수신 기록" in html and 'name="trusted_code"' in html
    files = _draft_hashes(teacher, path)
    if phase == "rollback":
        assert files == expected
        print("Workshop catalog rollback verified · private signal draft and files preserved", flush=True)
    else:
        saved.extend((path, files))
        print(f"Workshop catalog verified · {phase} private signal draft", flush=True)


def _draft_hashes(teacher, path):
    files = {}
    for role in ("starter", "solution", "negative", "grading"):
        # The synthetic client and editor share the 10 r/s portal_web budget.
        # Pace the automated review of the eight files between instructor saves.
        time.sleep(.11)
        raw = teacher.request(path + "/downloads/" + role + ".zip")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            assert not archive.testzip()
            if role == "grading":
                assert len(json.loads(archive.read("tests.json"))["tests"]) == 5
            else:
                assert archive.read("main.py")
        files[role] = hashlib.sha256(raw).hexdigest()
    assert len(set(files.values())) == 4
    return files


def _term_fixture():
    """Construct the v1 exchange independently of the import reader, from the installed wheel."""
    from autograde.assignment_admin import _archive_files
    from autograde.assignment_documents import starter_readme
    from autograde.python_workshop import _cafe_lessons, _lesson_document

    def encode(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()

    items, output = [], io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for index, (_, lesson) in enumerate(sorted(_cafe_lessons().items())):
            doc = _lesson_document(lesson)
            raw = encode(doc)
            archive.writestr(f"{index}/problem.json", raw)
            hashes = {}
            for role in ("starter", "negative", "solution"):
                files = {"main.py": lesson[role + ".py"].encode()}
                if role == "starter":
                    files["README.md"] = starter_readme(doc).encode()
                    if index == 0:
                        # Exceed the default 64 KiB request limit using a synthetic data file.
                        files["orders.txt"] = secrets.token_hex(64 << 10).encode()
                blob = _archive_files(files)
                archive.writestr(f"{index}/{role}.zip", blob)
                hashes[role] = hashlib.sha256(blob).hexdigest()
            items.append(dict(document=hashlib.sha256(raw).hexdigest(), uploads=hashes))
        archive.writestr("manifest.json", encode(dict(format="autograde.python.authoring.v1", items=items)))
    assert len(items) == 3 and output.tell() > 64 << 10
    return output.getvalue(), items


def _term_dates():
    # Keep the first opening on the previous UTC day. Exercise a skipped week
    # and a changed deadline rather than accepting a regenerated weekly series.
    first = (datetime.now(timezone(timedelta(hours=9))) + timedelta(days=14)).replace(hour=8, minute=5)
    return tuple((start.strftime("%Y-%m-%dT%H:%M"), (start + duration).strftime("%Y-%m-%dT%H:%M"))
                 for start, duration in ((first, timedelta(hours=2)),
                                         (first + timedelta(days=14), timedelta(days=1, hours=3, minutes=15))))


def _term_review(teacher, student, demo, course, phase, saved):
    print(f"Term import started · {phase}", flush=True)
    base = f"/courses/{course}/instructor"
    path = base + "/assignments/import-term"
    dates = saved.get("dates")
    if dates:
        print(f"Term schedule started · {phase}", flush=True)
    if phase == "rollback":
        if dates:
            # R10.43 still supports receipts. The schedule is stored as
            # ordinary draft fields and must remain editable on that release.
            teacher.request(path)
            html = teacher.request(saved["receipt"]).decode()
            assert all(f'href="{draft}"' in html for draft in saved["drafts"])
            assert student.request(saved["receipt"], expected=(303,)) == "/instructor/login"
        else:
            teacher.request(path, expected=(404,))
            teacher.request(saved["receipt"], expected=(404,))
    else:
        web = teacher.server
        origin = urlsplit(web.public_base_url)
        page = teacher.request(path)
        csrf = demo["field"](page, "csrf")
        data, items = _term_fixture()

        def upload(status, **fields):
            boundary = secrets.token_hex(24)
            part = f'--{boundary}\r\nContent-Disposition: form-data; name='
            fields["csrf"] = csrf
            body = "".join(f'{part}"{k}"\r\n\r\n{v}\r\n' for k, v in fields.items()).encode()
            body += f'{part}"file"; filename="lessons.zip"\r\nContent-Type: application/zip\r\n\r\n'.encode()
            body += data + f"\r\n--{boundary}--\r\n".encode()
            # The proxy shares the course's request budget. As in Browser.request,
            # retry only explicit rate limits, keeping the exact same creation key.
            for attempt in range(3):
                with closing(http.client.HTTPSConnection(origin.hostname, origin.port, timeout=20,
                                                         context=web.demo_tls_context)) as conn:
                    conn.request("POST", path, body, {"Origin": web.public_base_url, "Cookie": teacher.cookie,
                                 "Content-Type": f"multipart/form-data; boundary={boundary}"})
                    with conn.getresponse() as response:
                        if response.status != 429 or attempt == 2:
                            assert response.status == status, response.status
                            if status == 303:
                                return response.getheader("Location")
                            if status == 409:
                                return response.read().decode()
                            return json.loads(response.read())["preview"]
                        after = response.getheader("Retry-After", "")
                time.sleep(min(30, int(after)) if after.isdecimal() else .5 * 2**attempt)

        preview = upload(200, preview="yes")
        assert preview["sha256"] == hashlib.sha256(data).hexdigest()
        assert [item["index"] for item in preview["items"]] == [0, 1, 2]
        fields = dict(creation_key=demo["field"](page, "creation_key"), selection="0,2",
                      review_sha256=preview["sha256"], confirmed="yes")
        if dates:
            fields["schedule"] = ",".join(f"{i}@{start}/{due}"
                                          for i, (start, due) in zip((0, 2), dates, strict=True))
        receipt = saved["receipt"] = upload(303, **fields)
        assert receipt.startswith(path + "/receipts/") and upload(303, **fields) == receipt
        if dates:
            # A different, still-valid date under the same request key must
            # not count as a replay or silently edit the existing copies.
            new_due = datetime.fromisoformat(dates[-1][1]) + timedelta(minutes=1)
            changed = fields["schedule"].rsplit("/", 1)[0] + "/" + new_due.isoformat(timespec="minutes")
            assert "이미 처리한 요청" in upload(409, **dict(fields, schedule=changed))
        again = upload(200, preview="yes")
        assert again["available"] == preview["available"] - 2
        assert [bool(i["blocked"]) for i in again["items"]] == [True, False, True]
        assert student.request(receipt, expected=(303,)) == "/instructor/login"
        html = teacher.request(receipt).decode()
        if dates:
            assert re.findall(r'<small data-term-saved-dates>([^<]+)</small>', html) == [
                f"수령 시작 {start} · 제출 마감 {end}".replace("T", " ") for start, end in dates]
        paths = re.findall(r'href="(' + re.escape(base) + r'/drafts/[A-Za-z0-9_-]+)"', html)
        assert len(set(paths)) == len(paths) == 2
        saved["drafts"] = {p: _draft_hashes(teacher, p) for p in paths}
        assert {files["starter"] for files in saved["drafts"].values()} == {
            items[i]["uploads"]["starter"] for i in (0, 2)}
        for i, files in zip((0, 2), saved["drafts"].values(), strict=True):
            assert items[i]["uploads"].items() <= files.items()
    for index, (draft, hashes) in enumerate(saved["drafts"].items()):
        page = teacher.request(draft).decode()
        assert "캠퍼스 카페" in page
        if dates:
            for field, value in zip(("opens_at", "due_at"), dates[index], strict=True):
                assert f'name="{field}" type="datetime-local" value="{value}"' in page
        assert student.request(draft + "/downloads/solution.zip", expected=(303,)) == "/instructor/login"
        if phase == "rollback":
            assert _draft_hashes(teacher, draft) == hashes
    print(f"Term import verified · {phase} two private drafts, eight ZIPs and student denial", flush=True)
    if dates:
        action = "receipt retained" if phase == "rollback" else "changed replay rejected"
        print(f"Term schedule verified · {phase} two KST windows and {action}", flush=True)


def _cafe_review(teacher, student, demo, course, records, phase, saved):
    """New drafts and existing receipt pairs must remain usable by the prior server."""
    print(f"Cafe review started · {phase}", flush=True)
    base = f"/courses/{course}/instructor"
    listing = teacher.request(base + "/assignments/new")
    if phase == "rollback":
        assert b'data-cafe-preset=' not in listing
        path, files = saved
    else:
        assert listing.count(b'data-cafe-preset=') == 3
        card = listing.split(b'data-cafe-preset="python-cafe-02-validation"', 1)[1].split(b'</article>', 1)[0]
        form = {k: demo["field"](card, k) for k in ("csrf", "creation_key", "preset")}
        assert form["preset"] == "python-cafe-02-validation"
        path = teacher.request(base + "/drafts", form=form, expected=(303,))
        assert path.startswith(base + "/drafts/")
        assert teacher.request(base + "/drafts", form=form, expected=(303,)) == path
        teacher.request(path + "/checks", expected=(303,), form=dict(
            csrf=demo["field"](teacher.request(path), "csrf"), revision="1", trusted_code="yes"))
    limit = time.monotonic() + 100
    while True:
        editor = teacher.request(path).decode()
        assert "주문 수량 검증" in editor
        links = re.findall(r'<a [^>]*data-student-preview-link[^>]*href="([^"]+)"', editor)
        if links:
            break
        assert phase != "rollback" and time.monotonic() < limit
        time.sleep(1)
    assert "학생에게 과제 공개</button>" in editor
    preview = teacher.request(unescape(links[0])).decode()
    assert "주문 수량 검증" in preview and "60 / 100점" in preview
    assert student.request(path + "/downloads/solution.zip", expected=(303,)) == "/instructor/login"
    current = _draft_hashes(teacher, path)
    if phase == "rollback":
        assert current == files
    else:
        saved.extend((path, current))
    # Compare the original two attempts even after the latest score falls to 60.
    newer, older = records[-2:]
    assert (newer[1], older[1]) == (100, 60)
    route = base + f"/submissions/{newer[0]}/compare/{older[0]}"
    assert student.request(route, expected=(303,)) == "/instructor/login"
    diff = teacher.request(route).decode()
    assert "+40" in diff and "main.py" in diff
    assert ('data-testid="submission-case-changes"' in diff) == (phase != "rollback")
    if phase == "rollback":
        # R10.41 requires the instructor to select even a single source file.
        assert f'href="{route}/files/0">main.py</a>' in diff
        diff = teacher.request(route + "/files/0").decode()
    else:
        assert "새로 통과 2개" in diff and "계속 통과 3개" in diff
    assert "blocks += 1" in diff and "+40" in diff
    print(f"Cafe review verified · {phase} private preview, four ZIPs, selected comparison and student denial",
          flush=True)


def _publish_bicycle(demo, teacher, base, key, admin, source):
    """Exercise the release's HTTPS routes without changing the demo publish sequence."""
    if not (source / "src/autograde/instructor_student_preview.py").is_file():
        # The upgrade rehearsal first installs the older, pre-preview release.
        return demo["publish"](teacher, base, key, admin), None

    bicycle = source / "src/autograde/workshops/python_bicycle"
    tests = json.loads((bicycle / "instructor/tests.json").read_bytes())["tests"]
    files = {}
    preview_url = None

    def request(path, **options):
        nonlocal preview_url
        if path.endswith("/publish"):
            draft = path.removesuffix("/publish")
            page = teacher.request(draft).decode()
            link, = re.findall(r'<a [^>]*data-student-preview-link[^>]*href="([^"]+)"', page)
            preview_url = unescape(link)
            assert preview_url.startswith(draft + "/student-preview?")
            preview = teacher.request(preview_url).decode()
            before, result = preview.split("data-preview-result>", 1)
            assert "0 / 100점" in result and tests[0]["hint"] in result
            for case in tests:
                assert case["hint"] not in before
                if not case["public"]:
                    assert case["title"] not in preview
            for name, marker in (("README.md", "readme"), ("main.py", "source")):
                content, = re.findall(rf"<code data-preview-{marker}>(.*?)</code>", before, re.S)
                files[name] = unescape(content).encode()
            assert files["main.py"] == (bicycle / "starter/main.py").read_bytes()
            assert all(case["title"].encode() in files["README.md"] for case in tests if case.get("practice"))
        return teacher.request(path, **options)

    assignment = demo["publish"](SimpleNamespace(request=request), base, key, admin)
    assert preview_url
    teacher.request(preview_url, expected=(409,))
    downloads = f"{base}/assignments/{assignment}/downloads"
    delivery = downloads + "/delivery.zip"
    assert f'href="{delivery}"'.encode() in teacher.request(downloads)
    with zipfile.ZipFile(io.BytesIO(teacher.request(delivery))) as archive:
        assert sorted(archive.namelist()) == ["README.md", "main.py"]
        assert {name: archive.read(name) for name in files} == files
    print("HTTPS · validated preview matches published student ZIP; stale preview refused", flush=True)
    return assignment, files


def _redeem_with_preview(demo, api, code, assignment, files):
    """Compare the same single authenticated download a student would receive."""
    if files is None:
        return demo["redeem"](api, code, assignment)
    student = demo["Browser"](api)
    accepted = demo["_authorize_claim"](student, code, assignment)
    assert accepted["environment_package"] == "python-3.12" and accepted["remote_practice_enabled"] is False
    data = student.request(f"/v1/assignments/{assignment}/starter")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        assert sorted(archive.getnames()) == sorted([BUNDLE_MANIFEST_NAME, "README.md", "main.py"])
        assert all(member.isfile() for member in archive)
        for name in ("README.md", "main.py"):
            assert archive.extractfile(name).read() == files[name], name
    print("HTTPS · student IDE archive matches preview and delivery ZIP for README.md and main.py", flush=True)
    return student


def _check_public_tls(root, env):
    """The private fixture has exactly two hours of validity and no public DNS."""
    call = [root / ".venv/bin/python", "-I", "-m", "autograde.operations_cli",
            "public-check", "--config", root / "pilot.csv"]
    response = subprocess.run(call, env=env, cwd=root, capture_output=True, timeout=45)
    assert response.returncode == 2
    record = json.loads(response.stdout)
    assert record["ok"] is False and record["result"]["state"] == "warning"
    paths = record["result"]["checks"]
    assert set(paths) == {"public_next", "public_web", "public_api", "ide_api"}
    assert all(row["state"] == "ok" and row["http_status"] == 200
               and 0 < row["tls_not_after"] - time.time() < 7300 for row in paths.values())
    assert b"127.0.0.1" not in response.stdout
    print("Short-lived TLS warning verified across four HTTPS routes", flush=True)


def _check_practice(teacher, portal, course, assignment, code):
    """Exercise the installed HTTPS tab with owner and student sessions."""
    detail = f"/courses/{course}/instructor/assignments/{assignment}"
    path = detail + "/practice/"
    link, = re.findall(r'<a [^>]*data-testid="practice-teach"[^>]*>', teacher.request(detail).decode())
    assert f'href="{path}1"' in link and 'rel="noopener noreferrer"' in link
    denied = portal.request(path + "1", expected=(401,)).decode()
    assert "수업 설명을 열 수 없습니다" in denied and "lesson-input" not in denied
    cases = json.loads((code / "tests.json").read_bytes())["tests"]
    public = [case for case in cases if case.get("public") and case.get("practice")]
    assert len(public) == 3 and len(cases) == 5
    for n, example in enumerate(public, 1):
        page = unescape(teacher.request(path + str(n)).decode())
        assert f"연습 예제 {n}" in page and 'data-testid="lesson-output"' in page
        assert re.findall(r"<code>(.*?)</code>", page, re.S) == [example["input"], example["output"]]
        assert re.findall(r'<a href="([^"]+)"', page) == ["1", "2", "3"]
        assert all(s not in page for s in ("990001", "모의 학생", "<form", "<script", "csrf",
                                           "bsub_", "main.py", "<details open", "lesson-hint"))
        for case in cases:
            assert (case["title"] in page) == (case is example)
            assert case["hint"] not in page and case["evaluation"] not in page
    assert b"lesson-input" not in teacher.request(path + "4", expected=(404,))
    print("HTTPS classroom · pre-submission practice, hidden tests and student denial verified", flush=True)


def _check_practice_zip(root, code, payload):
    """Every byte must be the reviewed runtime or a public field of the bicycle exercise."""
    def page(data):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entry, = archive.infolist()
            assert entry.filename == "Autograde-Python-Lab.html" and 0 < entry.file_size <= 24 << 20
            return archive.read(entry)

    stock = (root / "source/release/Autograde-Python-Lab.zip").read_bytes()
    assert hashlib.sha256(stock).hexdigest() == "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
    template = page(stock)
    assert hashlib.sha256(template).hexdigest() == "977834131912361fe2cb2753da340e841537bf7e932b58db28d1634c15bfa49c"
    cases = json.loads((code / "tests.json").read_bytes())["tests"]
    public = [dict(name=c["title"], input=c["input"], output=c["output"])
              for c in cases if c.get("public") and c.get("practice")]
    assert len(public) == 3 and len(cases) == 5
    starter = code.parent / "starter"
    task = (starter / "README.md").read_text(encoding="utf-8").strip()
    lesson = dict(id="assigned", topic="수업 과제", title=task.splitlines()[0].removeprefix("# "), task=task,
                  starter=(starter / "main.py").read_text(encoding="utf-8"), cases=public)
    marker = b'<script type="application/json" id="data">{"lessons":'
    start = template.index(marker) + len(marker)
    end = template.index(b',"worker":', start)
    # Account independently for every executable byte, including the guidance
    # and its CSP hash. Rollback restores the prior shell and guidance.
    html = page(payload)
    offset = html.index(marker) + len(marker)
    stop = html.index(b',"worker":', offset)
    shell = hashlib.sha256(html[:offset])
    shell.update(memoryview(html)[stop:])
    provider = root / "source/src/autograde/python_lab_browser.py"
    source = provider.read_bytes() if provider.is_file() else b""
    if b"_COURSE_NOTICES_SHA256" in source:
        assert shell.digest() == _expected_course_shell(source)
        block = html.index(b',"notices":', stop) + 1
        notices = json.loads(b"{" + html[block:html.index(b"</script>", block)])["notices"]
        encoded = json.dumps(notices, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        assert len(notices) == 14 and hashlib.sha256(encoded).hexdigest() == (
            "40ce3caf1d297a8a29604deb964316e51974e7854255a734b8f90f01e1f951ff")
    elif (root / "source/src/autograde/python_faculty.py").is_file():
        assert shell.hexdigest() == "4409a8d1a1c388aa2423cec2e843b76d4636661ce6b2806abde61e213a9e5046"
    else:
        prior = hashlib.sha256(template[:start])
        prior.update(memoryview(template)[end:])
        assert shell.digest() == prior.digest()
    assert html[offset:stop] == json.dumps([lesson], ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c").encode()


def _check_portal_practice(demo, root, teacher, portal, course, assignment, code, phase, *, reverted=False):
    detail = f"/courses/{course}/instructor/assignments/{assignment}"
    scope = f"/student/api/course/{course}/assignments/{assignment}"
    download = scope + "/practice.zip"
    assert (b"practice-download" in _page_chunk(root, portal, student=True)) is not reverted

    def projection(shared):
        result = portal.request(scope)["result"]
        assert result["student_key"] == "990001" and result["assignment_scope"] == assignment
        item, = result["overview"]["assignments"]
        assert item["assignment_id"] == assignment and item.pop("practice_zip", False) is shared
        return {"csrf": result["csrf"]}, result["overview"]

    def share(state):
        form, = re.findall(rb'<form [^>]*data-testid="practice-sharing".*?</form>', teacher.request(detail), re.S)
        fields = {key: demo["field"](form, key) for key in ("csrf", "revision", "state")}
        assert fields["state"] == state
        if state == "on":
            fields["confirm"] = "yes"
        target = teacher.request(detail + "/practice-sharing", form=fields, expected=(303,))
        assert target.endswith("#practice-sharing")

    retained = phase == "rollback" and not reverted
    fields, before = projection(retained)
    if reverted:
        portal.request(download, form=fields, expected=(404,))
        assert b'data-testid="practice-sharing"' not in teacher.request(detail)
        assert not (root / "source/release/Autograde-Python-Lab.zip").exists()
        print("Portal practice rollback verified · prior portal and denied student ZIP despite prior grant", flush=True)
        return
    if not retained:
        assert portal.request(download, form=fields, expected=(404,))["error"]["code"] == "practice_not_available"
        share("on")
    fields, shared = projection(True)
    assert shared == before
    portal.request(download, form={"csrf": "invalid"}, expected=(403,))
    payload = portal.request(download, form=fields)
    teacher_digest = hashlib.sha256(teacher.request(detail + "/downloads/practice.zip")).digest()
    assert hashlib.sha256(payload).digest() == teacher_digest
    _check_practice_zip(root, code, payload)
    share("off")
    assert portal.request(download, form=fields, expected=(404,))["error"]["code"] == "practice_not_available"
    assert projection(False)[1] == before
    if phase == "upgrade":
        # Roll back the application with a live grant retained in the data backup.
        share("on")
        assert projection(True)[1] == before
    print(f"Portal practice verified · {phase} grant, public ZIP, unchanged grades and withdrawal", flush=True)


def _check_projected_lesson(teacher, portal, course, assignment, submission, code):
    """Verify the instructor-only handoff on the installed HTTPS host with real session cookies."""
    detail = f"/courses/{course}/instructor/assignments/{assignment}"
    public = detail + "/teach/3"
    links = re.findall(r'<a [^>]*data-testid="case-teach"[^>]*>', teacher.request(detail).decode())
    assert links and f'href="{public}"' in links[0] and 'rel="noopener noreferrer"' in links[0]
    denied = portal.request(public, expected=(401,)).decode()
    assert "수업 설명을 열 수 없습니다" in denied and "lesson-input" not in denied
    tests = json.loads((code / "tests.json").read_text("utf-8"))["tests"]
    for index in (3, 4):
        html = unescape(teacher.request(f"{detail}/teach/{index}").decode())
        assert all(term not in html for term in ("990001", "모의 학생", submission, "<form", "<script",
                                                 "csrf", "bsub_", "학생 명단", "main.py", "60 / 100"))
        for number, case in enumerate(tests, 1):
            assert case["title"] not in html
            assert (case["evaluation"] in html) == (index == number)
            assert (case["hint"] in html) == (index == number)
        if index == 3:
            assert 'data-testid="lesson-input"' in html and 'data-testid="lesson-output"' in html
            assert re.findall(r"<code>(.*?)</code>", html, re.S) == ["31\n", "500\n"]
        else:
            assert "lesson-input" not in html and "lesson-output" not in html and "<code>" not in html
            assert all(value not in html for value in ("63\n", "2000\n"))
    print("HTTPS classroom · instructor example, hidden tests and student denial verified", flush=True)


def _submit_with_progress(submit, client, assignment, bundles, source, teacher, portal, course, phase, *, web=False):
    """Sample the installed aggregate once on receipt, then reconcile it with the final table."""
    path = f"/instructor/api/v1/courses/{course}/results?assignment_id={assignment}"
    aggregate = path + "&progress_only=1"
    portal.request(aggregate, expected=(401,))
    receipts = []
    complete = dict(assignment_id=assignment, submitted=1, completed=1, waiting=0, running=0,
                    awaiting_publication=0, oldest_pending_at=None)

    def snapshot():
        response = teacher.request(aggregate)
        assert set(response) == {"contract_version", "request_id", "server_time", "course_key",
                                 "version", "grading_progress"}
        assert response["course_key"] == course
        return response

    def accepted(receipt):
        receipts.append(receipt["submission_id"])
        pending = dict(complete, completed=0, oldest_pending_at=receipt["received_at"])
        # A fast grader may already have finished before the instructor's HTTPS read.
        observed = snapshot()["grading_progress"]
        assert observed in (dict(pending, waiting=1), dict(pending, running=1),
                            dict(complete, awaiting_publication=1), complete)

    def request(route, **kwargs):
        reply = client.request(route, **kwargs)
        if route == f"/v1/assignments/{assignment}/submissions":
            assert "archive" in kwargs and not reply["replayed"]
            accepted(reply["submission"])
        return reply

    if web:
        # Use the portal to submit and the existing IDE session to cross-check grading.
        scope = f"/student/api/course/{course}/assignments/{assignment}"
        current = portal.request(scope)["result"]
        item, = current["overview"]["assignments"]
        assert "web_submission_revision" not in item
        detail = f"/courses/{course}/instructor/assignments/{assignment}"
        field = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))["field"]

        def grant(enabled):
            form, = re.findall(rb'<form [^>]*data-testid="web-submission".*?</form>', teacher.request(detail), re.S)
            fields = {key: field(form, key) for key in ("csrf", "revision", "state")}
            assert fields["state"] == ("on" if enabled else "off")
            if enabled:
                fields["confirm"] = "yes"
            teacher.request(detail + "/web-submission", form=fields, expected=(303,))

        grant(True)
        item, = portal.request(scope)["result"]["overview"]["assignments"]
        form = dict(csrf=current["csrf"], revision=item["web_submission_revision"], request_id=secrets.token_hex(16),
                    source=base64.urlsafe_b64encode(source).decode("ascii").rstrip("="))
        receipt = portal.request(scope + "/submissions", form=form, expected=(202,))["result"]
        assert not receipt["replayed"]
        accepted(receipt)
        sid = receipt["submission_id"]
        assert portal.request(scope + "/submissions", form=form, expected=(202,))["result"] == dict(receipt, replayed=True)
        grant(False)
        portal.request(scope + "/submissions", form=form, expected=(409,))
        deadline = time.monotonic() + 90
        while client.request(f"/v1/submissions/{sid}")["submission"]["state"] != "published":
            assert time.monotonic() < deadline
            time.sleep(.25)
        result = client.request(f"/v1/submissions/{sid}/result")["result"]
        assert result["submission_id"] == sid
        print(f"Web submission verified · {phase}, replay, withdrawal and IDE result", flush=True)
    else:
        sid, result = submit(SimpleNamespace(request=request), assignment, bundles, source)
    assert receipts == [sid]
    final = snapshot()
    table = teacher.request(path)
    assert table["version"] == final["version"]
    assert table["grading_progress"] == final["grading_progress"] == complete
    row, = table["rows"]
    assert row["submission_id"] == sid and row["state"] == "published" and row["score"] == result["score"]
    print(f"Grading progress verified · {phase} receipt, publication, student denial and portal assets", flush=True)
    return sid, result


def _start_course(teacher, base, csrf):
    """Review this section just before opening it, including on older installed releases."""
    settings = teacher.request(base + "/settings")
    form = dict(csrf=csrf, confirm="yes", status="active")
    if b'name="opening_review"' in settings:
        review, = re.findall(rb'name="opening_review" value="([0-9a-fA-F]{64})"', settings)
        form["opening_review"] = review.decode("ascii")
    teacher.request(base + "/status", expected=(303,), form=form)


def _results_form(page, settings, field):
    """Read only the controls from the single section's opt-in form."""
    panel, = re.findall(rb'<section id="results-screen"[^>]*>(.*?)</section>', page, re.S)
    form, = re.findall(rb'<form method="post" action="' + re.escape(settings.encode()) +
                       rb'/results-screen"[^>]*>(.*?)</form>', panel, re.S)
    values = {name: field(form, name) for name in ("csrf", "action", "revision", "confirm")}
    assert values["confirm"] == "yes"
    return values


def _check_results_navigation(teacher, base, key, *, enabled):
    """Check the normal portal link and bookmarked HTML route against the live API."""
    bootstrap = "/instructor/api/v1/bootstrap"
    results = base + "/submissions"
    next_url = "/app?" + urlencode(dict(course_key=key))
    menu = teacher.request(base)
    if enabled:
        courses = teacher.request(bootstrap)["courses"]
        assert [row["course_key"] for row in courses] == [key]
        assert f'href="{next_url}"'.encode() in menu
        assert teacher.request(results, expected=(303,)) == next_url
        assert b"/app/_next/static/chunks/app/page-" in teacher.request(next_url)
        teacher.request(results + "?legacy=1")
    else:
        teacher.request(bootstrap, expected=(404,))
        assert f'href="{results}"'.encode() in menu and f'href="{next_url}"'.encode() not in menu
        teacher.request(results)


def _check_results_settings(teacher, base, key, field):
    settings = base + "/settings"
    for action in ("enable", "disable", "enable"):
        form = _results_form(teacher.request(settings), settings, field)
        assert form["action"] == action
        location = teacher.request(settings + "/results-screen", expected=(303,), form=form)
        assert location == settings + "#results-screen"
        _check_results_navigation(teacher, base, key, enabled=action == "enable")
    print("HTTPS classroom · admin settings switched scoped Next.js results on, off and on with navigation verified",
          flush=True)


def _assignment_admin(root, image):
    paths = AppPaths(root / "data")
    state = PlatformStateStore(paths.database, initialize=False)
    return AssignmentAdminService(state, paths, course_status=CourseAdminService(state).get_course,
                                  grading_runtime="docker", runner_image=image, languages=("python",))


def _prepare_syntax_lesson(demo, teacher, admin):
    student_key = "991001"
    csrf = demo["field"](teacher.request("/instructor/admin"), "csrf")
    base = teacher.request("/instructor/courses", expected=(303,), form=dict(
        csrf=csrf, code="py102", name="Python 문법", year="2026", semester="2", section="02", description="합성 수업"))
    key = base.split("/")[2]
    _start_course(teacher, base, csrf)
    pin = enroll_one(demo, teacher, key, student_key)
    assignment = demo["publish"](teacher, base, key, admin)
    return base, key, pin, assignment


def _check_precheck_lesson(demo, teacher, root, web, api, admin, phase, saved, *, prepared=None):
    """Keep this learner outside the timed class and the four-version grade comparison."""
    print(f"Syntax lesson started · {phase}", flush=True)
    student_key = "991001"
    broken = b'if True\n    print("private-syntax-sample")\n'
    chunk = _page_chunk(root, demo["Browser"](web), student=False)
    if phase == "rollback":
        key, assignment, record = saved
        detail = f"/courses/{key}/instructor/assignments/{assignment}"
        assert b"precheck-teach" not in chunk and b"precheck-teach" not in teacher.request(detail)
        teacher.request(detail + "/teach/precheck", expected=(404,))
        _check_grade_files(teacher, key, "latest", record, broken, student_key=student_key)
        print("Syntax lesson rollback verified · old view, original file and zero score", flush=True)
        return
    assert b"precheck-teach" in chunk
    base, key, pin, assignment = prepared or _prepare_syntax_lesson(demo, teacher, admin)
    detail = f"{base}/assignments/{assignment}"
    url = detail + "/teach/precheck"
    teacher.request(url, expected=(404,))
    portal = demo["Browser"](web)
    token = portal.request("/student/api/bootstrap")["result"]["csrf"]
    auth = portal.request("/student/api/login", form=dict(student_key=student_key, password=pin, csrf=token))
    assert auth["result"]["student"] == {"student_key": student_key, "verified": True}
    course = "/student/api/course/" + key
    selected = portal.request(course)["result"]
    issued = portal.request(course + "/claims", form=dict(assignment_id=assignment, csrf=selected["csrf"],
                            request_id=secrets.token_hex(16)))["result"]["claim"]
    assert issued["api_url"] == api.public_base_url
    client = demo["redeem"](api, issued["code"], assignment)
    with tempfile.TemporaryDirectory() as tmp:
        bundles = BundleStore(Path(tmp).resolve())
        sid, result = demo["submit"](client, assignment, bundles, broken)
        assert result["score"] == 0
        record = sid, 0, result["source_sha256"]
        _check_grade_files(teacher, key, "latest", record, broken, student_key=student_key)
        assert f'href="{url}" target="_blank" rel="noopener noreferrer"' in teacher.request(detail).decode()
        for viewer in (portal, demo["Browser"](web)):
            assert b"python-precheck" not in viewer.request(url, expected=(401,))
        from autograde.instructor_teaching import render_python_precheck
        document = teacher.request(url).decode()
        assert document == render_python_precheck()
        html = unescape(document)
        assert 'data-testid="python-precheck"' in html and html.count('type="radio"') == 4
        assert html.count("수정 예시 보기") == 4 and html.count("힌트 보기") == 4
        assert all(term not in html for term in (student_key, sid, "문법 모의 학생", "private-syntax-sample",
                                                 "csrf", "<form", "<script", "bsub_"))
        if phase == "fresh":
            answer = root / "source/src/autograde/workshops/python_bicycle/instructor/solution.py"
            updated, result = demo["submit"](client, assignment, bundles, answer.read_bytes())
            assert sid != updated and result["score"] == 100 and result["previous_best"]["score"] == 0
            assert b"precheck-teach" not in teacher.request(detail)
            teacher.request(url, expected=(404,))
        else:
            saved.extend([key, assignment, record])
    client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    portal.request("/student/api/logout", form=dict(csrf=auth["result"]["csrf"]))
    print(f"Syntax lesson verified · {phase} zero score, four examples and student denial", flush=True)


def _check_student_attempts(portal, course, assignment, code, records, *, reverted=False):
    """Check every receipt after IDE logout, including ones issued by another release."""
    student_api = f"/student/api/course/{course}"
    history = portal.request(student_api + "/assignments/" + assignment)["result"]["overview"]["history"]
    assert [(row["submission_id"], row["score"], row["code_version"]) for row in history] == records
    if not reverted:
        assert all(row["feedback_policy"] == "details_allowed" for row in history)
    results = f"/courses/{course}/results"
    overview = unescape(portal.request(results).decode())
    hint = json.loads((code / "tests.json").read_bytes())["tests"][2]["hint"]
    assert hint and hint not in overview
    chronological = list(reversed(records))
    for version, (sid, mark, digest) in enumerate(chronological, 1):
        response = portal.request(student_api + "/submissions/" + sid)["result"]
        assert response["assignment_id"] == assignment and response["feedback_available"]
        assert response["submission_id"] == sid
        result = response["result"]
        assert (result["submission_id"], result["score"], result["source_sha256"]) == (sid, mark, digest)
        assert (hint in json.dumps(result["rubric"], ensure_ascii=False)) == (mark == 60)
        path = results + "/" + sid
        if reverted:
            # The older portal already supports the detail API but has no per-receipt HTML route.
            assert f'href="{path}"' not in overview
            portal.request(path, expected=(404,))
            continue
        assert f'href="{path}"' in overview
        page = unescape(portal.request(path).decode())
        assert f"버전 {version} · " in page and f'class="attempt-total">{mark} / 100점' in page
        assert (hint in page) == (mark == 60)
        if version == 1:
            assert 'class="attempt-change"' not in page
        else:
            delta = mark - chronological[version - 2][1]
            label = f"{delta:+g}점" if delta else "변동 없음"
            assert f'직전 버전 {version - 1} 대비 <strong>{label}</strong>' in page
    mode = "prior API without new HTML" if reverted else "HTML and API"
    print(f"HTTPS classroom · {len(records)} student attempts verified after IDE logout · {mode}", flush=True)


def _course(source, root, env, web, api, owner, image, *, class_size=None, web_class_size=None,
            workers=None, precheck=False, browser=None, retained=None, case_review=None):
    from recovered_python_class import TrialClass

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    teacher, path = _login(demo, web, "owner", owner)
    assert path == "/instructor/account"
    field = demo["field"]
    account = teacher.request(path)
    setup = teacher.request(path + "/mfa", form=dict(csrf=field(account, "csrf")))
    seed = re.search(rb"<code>([A-Z2-7]{32})</code>", setup)[1].decode()
    counter = int(time.time()) // 30
    codes = teacher.request(path + "/mfa/confirm",
                            form=dict(csrf=field(setup, "csrf"), factor=totp(seed, counter)))
    if codes.count(b"RC-") != 8:
        raise RuntimeError("MFA enrollment did not finish")
    csrf = field(teacher.request("/instructor/admin"), "csrf")
    readiness = "/instructor/operations/readiness"
    assert b'name="python_check"' in teacher.request("/instructor/operations")
    teacher.request(readiness, expected=(303,), form=dict(csrf=csrf, python_check="yes"))
    deadline = time.monotonic() + 90
    while True:
        report = teacher.request(readiness + "/status")
        if not report["checking"]:
            break
        assert time.monotonic() < deadline, "Python sample grading did not finish"
        time.sleep(.5)
    validation, = [card for card in report["checks"] if card["id"] == "validation"]
    assert validation["state"] == "ok" and "정답 100점, 오답 0점" in validation["summary"], validation
    if (source / "src/autograde/instructor_export_cache.py").is_file():
        exports, = [card for card in report["checks"] if card["id"] == "exports"]
        assert exports["state"] == "ok" and "모의 ZIP" in exports["summary"], exports
        print("Administrator export readiness passed without student data", flush=True)
    if (source / "src/autograde/operations_public.py").is_file():
        external, = [card for card in report["checks"] if card["id"] == "external"]
        assert external["state"] == "warning" and "14일 이내" in external["summary"], external
        assert sum("24시간 미만 남음" in item for item in external["details"]) == 2
        print("Administrator TLS warning matches the two short-lived listeners", flush=True)
    print("Admin Python grading probe passed before the first course was registered", flush=True)
    base = teacher.request("/instructor/courses", expected=(303,), form=dict(csrf=csrf, code="py101",
                           name="Python 입문", year="2026", semester="2", section="01", description="합성 수업"))
    key = base.split("/")[2]
    _start_course(teacher, base, csrf)
    pin = enroll_one(demo, teacher, key, "990001")
    bootstrap = "/instructor/api/v1/bootstrap"
    teacher.request(bootstrap, expected=(404,))
    policy = [root / ".venv/bin/python", "-I", root / "source/scripts/configure_portal_ui.py",
              "--config", root / "pilot.csv"]
    def change(*args):
        return json.loads(subprocess.check_output([*policy, *args], env=env, cwd=root, timeout=20))
    assert [row["course_key"] for row in change("--list")["courses"]] == [key]
    assert not change("--enable", key)["applied"]
    teacher.request(bootstrap, expected=(404,))
    if (source / _RESULTS_SETTINGS).is_file():
        _check_results_settings(teacher, base, key, field)
        assert change("--disable", key, "--apply")["applied"]
        teacher.request(bootstrap, expected=(404,))
    assert change("--enable", key, "--apply")["applied"]
    assert key in json.dumps(teacher.request(bootstrap))
    assert change("--disable", key, "--apply")["applied"]
    teacher.request(bootstrap, expected=(404,))
    assert change("--enable", key, "--apply")["applied"]
    assert key in json.dumps(teacher.request(bootstrap))
    print("Fresh installation · MFA, new course, registration, scoped Next.js enable/disable/re-enable", flush=True)
    admin = _assignment_admin(root, image)
    assignment, starter = _publish_bicycle(demo, teacher, base, key, admin, source)
    if (source / _WORKSHOP_CATALOG).is_file():
        _check_workshop_draft(teacher, demo, base, "fresh", [])
    portal = demo["Browser"](web)
    csrf = portal.request("/student/api/bootstrap")["result"]["csrf"]
    auth = portal.request("/student/api/login", form=dict(student_key="990001", password=pin, csrf=csrf))
    if auth["result"]["student"] != {"student_key": "990001", "verified": True}:
        raise RuntimeError("Verified student login failed")
    code = source / "src/autograde/workshops/python_bicycle/instructor"
    if (source / _PRACTICE_MODULE).is_file():
        _check_practice(teacher, portal, key, assignment, code)
    if (source / _PORTAL_PRACTICE).is_file():
        _check_portal_practice(demo, root, teacher, portal, key, assignment, code, "fresh")
    student_course = "/student/api/course/" + key
    selected = portal.request(student_course)["result"]
    issued = portal.request(student_course + "/claims", form=dict(
        assignment_id=assignment, csrf=selected["csrf"], request_id=secrets.token_hex(16)))["result"]["claim"]
    if issued["api_url"] != api.public_base_url:
        raise RuntimeError("The campus and IDE origins differ")
    student = _redeem_with_preview(demo, api, issued["code"], assignment, starter)
    client_bundles = BundleStore(root.parent / "client-bundles")
    partial = (code / "partial.py").read_bytes()
    if (source / "src/autograde/python_web_submission.py").is_file():
        first, result = _submit_with_progress(demo["submit"], student, assignment, client_bundles, partial,
                                              teacher, portal, key, "fresh", web=True)
    else:
        first, result = demo["submit"](student, assignment, client_bundles, partial)
    assert result["score"] == 60
    first_digest = result["source_sha256"]
    if (source / "src/autograde/instructor_teaching.py").is_file():
        _check_projected_lesson(teacher, portal, key, assignment, first, code)
    answer = (code / "solution.py").read_bytes()
    if _has_grading_progress(source):
        _check_progress_assets(root, web, enabled=True)
        final, result = _submit_with_progress(demo["submit"], student, assignment, client_bundles, answer,
                                              teacher, portal, key, "fresh")
    else:
        final, result = demo["submit"](student, assignment, client_bundles, answer)
    assert final != first and result["score"] == 100 and result["previous_best"]["score"] == 60
    feedback = (source / _RECEIPT_FEEDBACK).is_file()
    if _has_case_comparison(source):
        _check_adjacent(teacher, portal, key, assignment, final, "resolved", feedback=feedback)
    if feedback:
        _check_receipt_feedback(teacher, portal, key, code,
                                [(final, 100, result["source_sha256"]), (first, 60, first_digest)], "fresh")
    if (source / _CAFE_BANK).is_file():
        _cafe_review(teacher, portal, demo, key, [(final, 100, result["source_sha256"]),
                                                (first, 60, first_digest)], "fresh", [])
    if (source / _TERM_IMPORT).is_file():
        _term_review(teacher, portal, demo, key, "fresh", {"dates": _term_dates()} if _has_term_schedule(source) else {})
    recent = portal.request(student_course + "/assignments/" + assignment)["result"]["overview"]["latest"]
    assert len(recent) == 1 and recent[0]["submission_id"] == final
    assert recent[0]["score"] == 100 and recent[0]["previous_best_score"] == 60
    _export(teacher, base, submitted=1, missing=0)
    student.request("/v1/sessions/current", method="DELETE", expected=(204,))
    if (source / _STUDENT_ATTEMPTS).is_file():
        _check_student_attempts(portal, key, assignment, code,
                                [(final, 100, result["source_sha256"]), (first, 60, first_digest)])
    print("Fresh installation · course claim, 60 -> 100, previous 60, export verified", flush=True)
    trial = TrialClass(owner, seed, counter, pin, key, assignment, first, first_digest, final, result["source_sha256"])
    if browser:
        from python_web_classroom import rehearse
        pin_web = enroll_one(demo, teacher, key, "990002")
        inline = (source / _PRACTICE_EDITOR).is_file()
        renew = inline and b"practice-editor-renew-submit" in (source / _PRACTICE_EDITOR).read_bytes()
        def enroll_inline():
            return enroll_one(demo, teacher, key, "990003")
        rehearse(browser, root, teacher, portal, key, assignment, code, pin_web,
                 _check_practice_zip, _check_grade_files, enroll_inline if inline else None, renew=renew)
        _export(teacher, base, submitted=3 if inline else 2, missing=0)
    if class_size is not None:
        from institution_capacity import exercise_capacity
        portal.request("/student/api/logout", form=dict(csrf=auth["result"]["csrf"]))
        metrics = exercise_capacity(demo, teacher, web, api, admin, trial, code, starter, class_size, workers=workers)
        print("CLASS_METRICS", json.dumps(metrics, allow_nan=False), flush=True)
    if web_class_size is not None:
        from institution_web_capacity import exercise_web_capacity
        portal.request("/student/api/logout", form=dict(csrf=auth["result"]["csrf"]))
        # Earlier institution kits predate the restore endpoint.
        submission_api = source / "src/autograde/python_web_submission.py"
        check_restore = submission_api.is_file() and b"def restore(" in submission_api.read_bytes()
        check_guidance = (source / "src/autograde/submission_guidance.py").is_file()
        metrics = exercise_web_capacity(demo, teacher, web, api, admin, trial, code, web_class_size,
                                        _check_practice_zip, workers=workers, check_restore=check_restore,
                                        check_guidance=check_guidance)
        print("WEB_CLASS_METRICS", json.dumps(metrics, allow_nan=False), flush=True)
    # Check the completed class, not just its warm-up student. In particular,
    # don't burst eight attachment requests ahead of the roster upload.
    if (source / _SEMESTER_CHECK).is_file():
        print("Semester verification started · fresh", flush=True)
        count = (class_size or web_class_size or 0) + 1
        if browser:
            count += 2 if inline else 1
        for policy in ("latest", "best"):
            _check_grade_files(teacher, key, policy, (final, 100, result["source_sha256"]), answer,
                               checker=True, count=count)
        print("Semester verification · fresh HTTPS grade, source and checker digests for both policies", flush=True)
    if precheck:
        _check_precheck_lesson(demo, teacher, root, web, api, admin, "fresh", [])
    if retained is not None:
        # A validation writes a permanent recipe even for a private draft.
        # Exercise those of the prior install after switching. Fresh installation
        # separately validates the new recipes before this transition is tried.
        retained["syntax"] = _prepare_syntax_lesson(demo, teacher, admin)
    if case_review is not None:
        case_review.exercise(_table_draft, teacher, demo, key, "fresh")
    elif (source / _TABLE_MODULE).is_file():
        _table_draft(teacher, demo, key, "fresh", retained.setdefault("table", []) if retained is not None else [])
    return trial


def _check_grade_files(teacher, course, policy, record, source, *, student_key="990001", count=1, checker=None):
    base = f"/courses/{course}/instructor/semester-results"
    page = teacher.request(base + "?policy=" + policy).decode()
    urls = [unescape(url) for url in re.findall(r'href="([^"]+)"', page)]

    def download(name):
        return teacher.request(next(u for u in urls if u.startswith(f"{base}/{name}?") and "scope=all" in u))

    grades = download("grades.csv")
    # This fixture publishes one assignment. Keep receipt IDs and version
    # metadata in the ZIP manifest, with only its grade in the visible CSV.
    header, *rows = csv.reader(io.StringIO(grades.decode("utf-8-sig")))
    assert len(rows) == count and all(len(row) == 4 for row in rows)
    row, = [row for row in rows if row[0] == student_key]
    sid, score, digest = record
    assert float(row[2]) == float(row[3]) == score
    assert sid.encode() not in grades
    payload = download("submissions.zip")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert archive.read("grades.csv") == grades
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["policy"] == policy
        assignment, = manifest["assignments"]
        assert header == ["학번", "이름", assignment["title"], "총점"]
        assert len(manifest["students"]) == count
        student, = [item for item in manifest["students"] if item["student_key"] == student_key]
        item, = student["cells"]
        assert (item["submission_id"], item["score"], item["source_digest"]) == (sid, score, digest)
        assert archive.read(item["directory"] + "/main.py") == source
        if checker is not None:
            found = any(u.startswith(base + "/check.html?") for u in urls)
            assert found == checker and ("file_inventory" in manifest) == checker
            if checker:
                raw = download("check.html")
                pins, _ = json.JSONDecoder().raw_decode(raw.decode().split("\nconst settings=", 1)[1])
                assert pins == {"expected": {"scope": "all", "policy": policy,
                               "csv": "sha256:" + hashlib.sha256(grades).hexdigest(),
                               "archive": "sha256:" + hashlib.sha256(payload).hexdigest()}}
                assert all(v not in raw for v in (sid.encode(), source, student_key.encode()))
                inventory = manifest["file_inventory"]
                assert inventory["schema"] == "autograde.semester-files.v1"
                names = {n for n in archive.namelist() if n.startswith("students/") and not n.endswith("/")}
                assert len(inventory["files"]) == len(names)
                for entry in inventory["files"]:
                    names.remove(entry["path"])
                    data = archive.read(entry["path"])
                    assert entry["size"] == len(data)
                    assert entry["sha256"] == "sha256:" + hashlib.sha256(data).hexdigest()
                assert not names
    return grades, payload


def _table_draft(teacher, demo, course, phase, saved, *, retained=False, fractional=False):
    """Use the same HTTPS forms as the tested browser editor, keeping the new draft private."""
    print("Table draft started · " + phase, flush=True)
    base = f"/courses/{course}/instructor"
    private = ("부호 확인", "-10 1", "print(abs(x + y))", "print(x + y)")
    shared = "x, y = map(int, input().split())\n"
    solution = shared + "print(x + y)\n"
    negative = shared + "print(abs(x + y))\n"
    corrected = "음수 결과를 그대로 출력하세요."
    negative_score, weights = (0.3, (0.1, 0.7, 0.2)) if fractional else (60, (60, 40))
    reading_previous = phase == "upgrade" and bool(saved)
    if phase == "rollback" or reading_previous:
        path, prior = saved
        page = teacher.request(path)
        assert (b"data-case-batch" in page) == (reading_previous or retained)
    else:
        new = teacher.request(base + "/assignments/new")
        field = demo["field"]
        path = teacher.request(base + "/drafts", expected=(303,), form=dict(
            csrf=field(new, "csrf"), creation_key=field(new, "creation_key"),
            mode="direct", language="python", platform="linux", no_deadline="yes",
            title="부호가 있는 두 정수의 합" + (" · 소수 배점" if fractional else ""),
            description="두 정수의 합을 한 줄로 출력하세요."))
        assert path.startswith(base + "/drafts/")
        page = teacher.request(path)
        assert b"<details data-case-batch" in page and b"data-batch-apply" in page
        csrf = field(page, "csrf")

        def save(action, revision, **values):
            fields = dict(csrf=csrf, revision=str(revision), inline_save="yes",
                          save_request=secrets.token_hex(16), **values)
            try:
                receipt = teacher.request(path + action, form=fields)
            except demo["DemoHTTPError"] as exc:
                if exc.status != 429:
                    raise
                # The editor route has a smaller burst budget than downloads.
                # Wait once for that budget. Never issue a different save key.
                print(f"Table draft delayed · {phase} HTTP 429", flush=True)
                time.sleep(2)
                receipt = teacher.request(path + action, form=fields)
            assert receipt["ok"] and receipt["path"] == path and receipt["revision"] == revision + 1
            return receipt

        save("/python-code/starter", 1, starter=shared, starter_confirm="yes")
        save("/python-code/grading", 2, solution=solution, negative=negative)
        # abs(x + y) passes two cases worth 0.1 and 0.2. The teacher enters 0.3.
        extra = (dict(test_2_title="큰 양수", test_2_weight=str(weights[2]), test_2_input="321 8",
                      test_2_output="329\n") if fractional else {})
        receipt = save("", 3, tests_present="yes", negative_score=str(negative_score),
            test_0_title="기본 덧셈", test_0_weight=str(weights[0]), test_0_input="2 3", test_0_output="5\n",
            test_0_public="yes", test_0_practice="yes",
            test_1_title=private[0], test_1_weight=str(weights[1]), test_1_input=private[1], test_1_output="-9\n",
            test_1_hint=corrected, test_1_evaluation="음수 합", **extra)
        assert receipt["can_check"] and receipt["values"]["test_0_practice"] is True
        assert not receipt["values"]["test_1_public"] and not receipt["values"]["test_1_practice"]
        public_text = receipt["practice_preview"]["text"]
        assert "기본 덧셈" in public_text and not any(word in public_text for word in (*private, corrected))
        teacher.request(path + "/checks", expected=(303,), form=dict(csrf=csrf, revision="4", trusted_code="yes"))

    deadline = time.monotonic() + (10 if phase == "rollback" else 120)
    while time.monotonic() < deadline:
        page = teacher.request(path).decode()
        links = re.findall(r'<a [^>]*data-student-preview-link[^>]*href="([^"]+)"', page)
        if links:
            break
        time.sleep(1)
    else:
        raise AssertionError("Checked table draft unavailable")
    preview = teacher.request(unescape(links[0])).decode()
    assert "기본 덧셈" in preview and corrected in preview
    if fractional:
        assert "<strong>0.3 / 1점</strong>" in preview and "321 8" not in preview
    else:
        assert re.search(r"\b60(?:\.0+)?\s*(?:점|/|／)", preview)
    assert not any(word in preview for word in private)
    with zipfile.ZipFile(io.BytesIO(teacher.request(path + "/downloads/grading.zip"))) as grading:
        content = {name: grading.read(name) for name in ("tests.json", "solution/main.py", "negative/main.py")}
    assert content["solution/main.py"] == solution.encode() and content["negative/main.py"] == negative.encode()
    policy = json.loads(content["tests.json"])
    example, hidden = policy["tests"][:2]
    assert policy["negative_score"] == negative_score and tuple(t["weight"] for t in policy["tests"]) == weights
    if fractional:
        last = policy["tests"][2]
        assert not last["public"] and last["input"] == "321 8" and last["output"] == "329\n"
    assert example["public"] and example["practice"] and example["output"] == "5\n"
    assert not hidden["public"] and not hidden.get("practice") and hidden["hint"] == corrected
    assert hidden["input"] == private[1] and hidden["output"] == "-9\n"
    if phase == "rollback":
        assert prior == content
        print("Table rollback verified · draft, preview and private grading files preserved", flush=True)
    else:
        if reading_previous:
            assert prior == content
            print("Retained grading draft verified · original private files and preview", flush=True)
        else:
            saved.extend((path, content))
        if not fractional:
            print(f"Table draft verified · {phase} two tests, private grader and student preview", flush=True)
    return page


def _check_draft_round_trip(teacher, demo, course, saved, phase):
    # This is the only new stored value for this transition. Keep the draft
    # private and ensure that the old portal can still read its check.
    if phase == "upgrade":
        base = f"/courses/{course}/instructor"
        page = teacher.request(base + "/assignments/new")
        field = demo["field"]
        path = teacher.request(base + "/drafts", expected=(303,), form=dict(
            csrf=field(page, "csrf"), creation_key=field(page, "creation_key"), preset="python-bicycle"))
        saved.append(path)
        teacher.request(path + "/checks", expected=(303,), form=dict(
            csrf=field(teacher.request(path), "csrf"), revision="1", trusted_code="yes"))
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            html = teacher.request(path).decode()
            links = re.findall(r'<a [^>]*data-student-preview-link[^>]*href="([^"]+)"', html)
            if links:
                assert "0 / 100점" in teacher.request(unescape(links[0])).decode()
                return
            time.sleep(1)
        raise AssertionError("A new preview could not be opened after updating")
    html = teacher.request(saved[0]).decode()
    assert "학생에게 과제 공개</button>" in html and "data-student-preview-link" not in html
    print("Rolled-back app reads the newer draft and validation record", flush=True)


def _exercise_changed_server(trial, records, web, api, code, previous_code, phase, preview_draft, *,
                             checker=None, cafe_draft=None, term_drafts=None, case_review=None,
                             workshop_draft=None, table_draft=None, feedback=False, feedback_reverted=False, precheck=None,
                             adding_results_settings=False, retained_catalog=False, student_attempts=False, attempts_reverted=False,
                             practice_root=None, practice_reverted=False, web_transition=False,
                             teaching=False, teaching_removed=False, practice=False, mismatch=None,
                             comparison=False, comparison_reverted=False, progress=False, progress_reverted=False):
    """Use new sessions on both HTTPS origins, including after reverting the application."""
    from recovered_python_class import _check_history, _check_portal, _teacher

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    teacher, csrf = _teacher(demo, trial, web)
    trial = replace(trial, counter=int(time.time()) // 30)
    if adding_results_settings:
        base = f"/courses/{trial.course}/instructor"
        settings = base + "/settings"
        page = teacher.request(settings)
        if phase == "upgrade":
            assert _results_form(page, settings, demo["field"])["action"] == "disable"
        else:
            assert b'id="results-screen"' not in page and b"/settings/results-screen" not in page
        _check_results_navigation(teacher, base, trial.course, enabled=True)
    if preview_draft is not None:
        _check_draft_round_trip(teacher, demo, trial.course, preview_draft, phase)
    if workshop_draft is not None:
        _check_workshop_draft(teacher, demo, f"/courses/{trial.course}/instructor", phase, workshop_draft,
                              retained=retained_catalog)
    _check_grade_files(teacher, trial.course, "latest", records[0], previous_code)
    portal = demo["Browser"](web)
    token = portal.request("/student/api/bootstrap")["result"]["csrf"]
    auth = portal.request("/student/api/login", form=dict(student_key="990001", password=trial.pin, csrf=token))
    assert auth["result"]["student"] == {"student_key": "990001", "verified": True}
    denied = demo["Browser"](web)
    denied.cookie = portal.cookie
    denied.request("/instructor/api/v1/bootstrap", expected=(401,))
    if practice:
        _check_practice(teacher, portal, trial.course, trial.assignment, code)
    if practice_root is not None:
        _check_portal_practice(demo, practice_root, teacher, portal, trial.course, trial.assignment, code,
                               phase, reverted=practice_reverted)
    if progress_reverted:
        path = f"/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}"
        teacher.request(path + "&progress_only=1", expected=(400,))
        restored = teacher.request(path)
        assert "grading_progress" not in restored and [row["submission_id"] for row in restored["rows"]] == [records[0][0]]
        print("Grading progress rollback verified · old table, query rejection and portal assets", flush=True)
    if comparison:
        _check_adjacent(teacher, portal, trial.course, trial.assignment, records[0][0],
                        "resolved" if phase == "upgrade" else "regressed", feedback=feedback)
    elif comparison_reverted:
        path = f"/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}"
        teacher.request(path + "&case_filter=regressed%3A3", expected=(400,))
        restored = teacher.request(path + "&case_filter=failed%3A3")
        assert [row["submission_id"] for row in restored["rows"]] == [records[0][0]]
        assert all("compared" not in case for case in restored["case_insights"]["cases"])
        print("Adjacent results rollback verified · old filter preserved and new filter rejected", flush=True)
    if mismatch is not None:
        from recovered_python_class import check_mismatch_round_trip
        check_mismatch_round_trip(teacher, demo, trial.course, mismatch, phase)
        if phase == "rollback":
            detail = f"/courses/{trial.course}/instructor/assignments/{trial.assignment}"
            assert not practice and b"practice-teach" not in teacher.request(detail)
            teacher.request(detail + "/practice/1", expected=(404,))
            print("HTTPS classroom · prior version restored without practice and newer check record preserved", flush=True)
    course = "/student/api/course/" + trial.course
    _check_portal(portal, course, trial.assignment, records[0], records[1])
    selected = portal.request(course)["result"]
    if web_transition and phase == "rollback":
        item, = selected["overview"]["assignments"]
        assert "web_submission_revision" not in item
        portal.request(course + "/assignments/" + trial.assignment + "/submissions",
                       form={"csrf": selected["csrf"]}, expected=(404,))
        print("Web rollback verified · previous course reads web receipt, rejects portal submissions", flush=True)
    issued = portal.request(course + "/claims", form=dict(assignment_id=trial.assignment,
                           csrf=selected["csrf"], request_id=secrets.token_hex(16)))["result"]["claim"]
    assert issued["api_url"] == api.public_base_url
    client = demo["redeem"](api, issued["code"], trial.assignment)
    _check_history(client, trial.assignment, records)

    # A low score written on the new version must survive rolling back. Write
    # another on the old version to prove its worker can still grade the course.
    partial = (code / "partial.py").read_bytes() + f"\n# after {phase}\n".encode()
    with tempfile.TemporaryDirectory() as tmp:
        bundles = BundleStore(Path(tmp).resolve())
        if progress:
            sid, result = _submit_with_progress(demo["submit"], client, trial.assignment, bundles, partial,
                                                teacher, portal, trial.course, phase,
                                                web=web_transition and phase == "upgrade")
        else:
            sid, result = demo["submit"](client, trial.assignment, bundles, partial)
    assert sid not in {r[0] for r in records} and result["score"] == 60
    records.insert(0, (sid, 60, result["source_sha256"]))
    if comparison:
        _check_adjacent(teacher, portal, trial.course, trial.assignment, sid,
                        "regressed" if phase == "upgrade" else "repeated", feedback=feedback)
    if feedback or feedback_reverted:
        _check_receipt_feedback(teacher, portal, trial.course, code, records, phase, restored=feedback_reverted)
    if cafe_draft is not None:
        _cafe_review(teacher, portal, demo, trial.course, records, phase, cafe_draft)
    if term_drafts is not None:
        _term_review(teacher, portal, demo, trial.course, phase, term_drafts)
    best = trial.final, 100, trial.final_digest
    _check_history(client, trial.assignment, records)
    _check_portal(portal, course, trial.assignment, records[0], best)
    if checker is not None:
        print(f"Semester verification started · {phase}", flush=True)
    _check_grade_files(teacher, trial.course, "latest", records[0], partial, checker=checker)
    _check_grade_files(teacher, trial.course, "best", best, (code / "solution.py").read_bytes(), checker=checker)
    if checker is True:
        print(f"Semester verification · {phase} HTTPS grade, source and checker digests for both policies", flush=True)
    elif checker is False:
        print("Semester verification · rollback preserved prior exports without checker", flush=True)
    if teaching:
        _check_projected_lesson(teacher, portal, trial.course, trial.assignment, records[0][0], code)
    elif teaching_removed:
        detail = f"/courses/{trial.course}/instructor/assignments/{trial.assignment}"
        assert b'case-teach' not in teacher.request(detail)
        teacher.request(detail + "/teach/3", expected=(404,))
        print("HTTPS classroom · prior version restored without projection", flush=True)
    client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    client.request("/v1/accepted-assignments", expected=(401,))
    if student_attempts or attempts_reverted:
        _check_student_attempts(portal, trial.course, trial.assignment, code, records, reverted=attempts_reverted)
    portal.request("/student/api/logout", form=dict(csrf=auth["result"]["csrf"]))
    if precheck is not None:
        precheck(demo, teacher, phase)
    if case_review is not None:
        case_review.exercise(_table_draft, teacher, demo, trial.course, phase)
    elif table_draft is not None:
        _table_draft(teacher, demo, trial.course, phase, table_draft)
    teacher.request("/instructor/logout", form=dict(csrf=csrf), expected=(303,))
    print(f"After {phase} · MFA, {len(records)} sources, latest 60 / best 100 in portal, CSV and ZIP", flush=True)
    return trial, partial


def _check_release(root, expected, release, env):
    # Check the files actually imported by the installed interpreter in
    # addition to the release record. A metadata-only switch must fail.
    meta = json.loads((root / "installation.json").read_bytes())
    manifest = json.loads((expected / ".autograde-source-manifest.json").read_bytes())
    assert meta["status"] == "installed" and meta["release_id"] == release
    assert meta["source_manifest"] == json.loads((root / "source/.autograde-source-manifest.json").read_bytes()) == manifest
    import_dir = subprocess.check_output([root / ".venv/bin/python", "-I", "-c",
        "import autograde, pathlib; print(pathlib.Path(autograde.__file__).parent.parent)"], cwd=root, env=env, timeout=20)
    site = Path(import_dir.decode().strip())
    wheel, = (expected / "release").glob("*.whl")
    with zipfile.ZipFile(wheel) as package:
        assert "autograde/__init__.py" in package.namelist()
        for name in package.namelist():
            if name.startswith("autograde/") and not name.endswith("/"):
                assert (site / name).read_bytes() == package.read(name), name


def _reject_broken_frontend(root, candidate, env, profile, snapshot):
    # Only change the temporary test installation. Simulate missing CSS after
    # the build, and exercise the real local web server and recovery code.
    inject = """
import sys
sys.path.insert(0, "scripts/deploy")
import deploy, upgrade_release
probe = upgrade_release._check_next
# R10.35 builds an isolated environment inside the probe. Older probes
# receive it from their caller. Forward the actual arguments unchanged.
def missing_css(tool, web, node, *args):
    sheets = list((web / '.next/static').rglob('*.css'))
    assert sheets
    for sheet in sheets:
        sheet.rename(sheet.with_suffix('.missing'))
    try:
        probe(tool, web, node, *args)
    finally:
        for sheet in sheets:
            sheet.with_suffix('.missing').rename(sheet)
upgrade_release._check_next = missing_css
raise SystemExit(deploy.main())
"""
    result = subprocess.run([sys.executable, '-B', '-c', inject, 'rollback', '--profile', profile,
                             '--backup', snapshot['archive'], '--backup-sha256', snapshot['sha256']],
                            cwd=candidate, env=env, capture_output=True, timeout=300)
    assert result.returncode == 1 and b'css_http_404' in result.stderr, result.stderr[-400:]
    assert not (root / 'run/upgrade.json').exists()
    print("Missing CSS blocked release switch, recovered installed application", flush=True)


def _verify_restore_publications(root, env):
    """Exercise the installed CLI, using separate synthetic records outside the running class."""
    from openpyxl import Workbook
    from autograde.course_gradebook import CourseGradebook
    from autograde.deployment_backup import create_snapshot
    from autograde.platform_auth import create_or_load_auth_secret

    with tempfile.TemporaryDirectory(dir=root.parent) as private:
        work = Path(private)
        paths = AppPaths(work / "sample").ensure()
        create_or_load_auth_secret(paths.platform_auth_secret)
        state = PlatformStateStore(paths.database)
        CourseAdminService(state)
        key = "come2201"
        password = secrets.token_hex(12)
        demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
        demo["seed_members"](state, key, {"990001": password})
        credential = state.get_student_password_credential(student_key="990001", course_key=key)
        workbook = Workbook()
        workbook.active.append(["학번", "기말"])
        workbook.active.append(["990001", 72])
        stream = io.BytesIO()
        workbook.save(stream)
        workbook.close()
        books = CourseGradebook(state)
        draft = books.import_workbook(key, stream.getvalue(), "synthetic.xlsx")
        book = books.publish(key, draft["draft_id"], draft["revision"])
        assert books.student_view(key, credential)["items"][0]["value"] == 72
        old = create_snapshot(paths, work)
        books.hide(key, book["draft_id"], book["revision"])
        fresh = create_snapshot(paths, work)
        reference = paths.root.rename(work / "reference")
        command = [root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli"]

        def run(action, record, args, *, denied=None):
            call = [*command, action, record["archive"], "--sha256", record["sha256"], *args]
            if action == "restore":
                call.extend(["--target", paths.root])
            output = subprocess.run(call, env=env, cwd=root, capture_output=True, timeout=60)
            result = json.loads(output.stdout)
            assert output.returncode == int(bool(denied)) and result["ok"] == (not denied)
            if denied:
                assert result["error"] == denied and not paths.root.exists()
                assert b"990001" not in output.stdout and password.encode() not in output.stdout
            else:
                return result["result"]

        automatic = ["--compare-data-root", reference]
        for action in ("rehearse-restore", "restore"):
            run(action, old, automatic, denied="student_publication_mismatch")
        print("Restore blocked withdrawn grade in rehearsal and activation", flush=True)
        audit = run("rehearse-restore", fresh, [])
        assert audit["access_review_required"] and audit["snapshot_id"] == fresh["snapshot_id"]
        manual = ["--confirm-external-closure-review"]
        run("restore", fresh, manual, denied="access_review_required")
        run("restore", fresh, [*manual, "--confirm-access-review", old["snapshot_id"]],
            denied="access_review_mismatch")
        restored = run("restore", fresh, automatic)
        assert restored["restored"] and restored["checks"]["identity_history_compared"]
        assert not restored["access_review_confirmed"] and not restored["access_review_required"]
        assert CourseGradebook(PlatformStateStore(paths.database)).student_view(key, credential) is None
        print("Restore rejected missing and wrong manual attestation and preserved hidden grade", flush=True)


def _grade_continuity(root, env, cmd, previous):
    """Read one synthetic, verbose 50-case grade through the installed wheels."""
    if cmd == "upgrade":
        assert previous is None
        rubric = {"compile": dict(title="문법 검사", status="passed", feedback="문법 통과")}
        for n in range(1, 51):
            rubric[f"case_{n}"] = dict(title=f"테스트 {n}", score=0 if n <= 20 else 2, max_score=2,
                                       status="failed" if n <= 20 else "passed", feedback="평가 기준 " * 150,
                                       hint="경계 조건 " * 100, stdout="DO_NOT_EXPOSE")
        data = dict(score=60, max_score=100, rubric=rubric, diagnostics=[])
    else:
        assert cmd == "rollback" and previous
        data = previous
    # Import the active release, never the checker or the source checkout.
    # The old reader receives the new compact result, not another fixture.
    code = """
import json, sys
from autograde.platform_grader import sanitize_grade_result
result = sanitize_grade_result(json.load(sys.stdin.buffer), assignment_max_score=100)
sys.stdout.buffer.write(json.dumps(result.as_dict(), ensure_ascii=False, separators=(',', ':')).encode())
"""
    raw = subprocess.check_output(
        [root / ".venv/bin/python", "-IB", "-c", code], env=env, cwd=root,
        input=json.dumps(data).encode(), timeout=30)
    assert len(raw) <= 64 * 1024 and b"DO_NOT_EXPOSE" not in raw
    result = json.loads(raw)
    assert result["rubric"]["compile"]["status"] == "passed"
    cases = [result["rubric"][f"case_{n}"] for n in range(1, 51)]
    assert [case["status"] for case in cases] == ["failed"] * 20 + ["passed"] * 30
    assert sum(case["score"] for case in cases) == result["score"] == 60
    assert sum(case["max_score"] for case in cases) == result["max_score"] == 100
    assert all("평가 기준" in case["feedback"] and "경계 조건" in case["hint"] for case in cases)
    if cmd == "rollback":
        assert result == previous
    print("Grade continuity verified ·", cmd, flush=True)
    return result


def _switch_and_revert(root, source, candidate, env, profile, trial, web, api, snapshot, image, *,
                       retained=None, case_review=None):
    entry = [sys.executable, "-B", candidate / "scripts/deploy/deploy.py"]

    def run(cmd, *args, reject=False):
        runtime = env if cmd not in ('rollback', 'rollback-plan') else dict(env, DOCKER_HOST='unix:///unavailable-during-rollback',
                                                      PIP_NO_INDEX='1', npm_config_offline='true')
        result = subprocess.run([*entry, cmd, "--profile", profile, *args], env=runtime, cwd=candidate,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE if reject else None, timeout=500)
        if reject:
            assert result.returncode == 1 and b"backup_mismatch" in result.stderr, result.stderr[-400:]
            return
        result.check_returncode()
        reply = json.loads(result.stdout.decode().strip().splitlines()[-1])
        assert reply["ok"]
        return reply["result"]

    settings = {root / path: (root / path).read_bytes() for path in (
        "deployment.json", "pilot.csv", "config/nginx.conf", "config/nginx-next.locations.conf")}
    records = [(trial.final, 100, trial.final_digest), (trial.first, 60, trial.first_digest)]
    code = source / "src/autograde/workshops/python_bicycle/instructor"
    previous_code = (code / "solution.py").read_bytes()
    plan = run("upgrade-plan")
    assert plan["status"] == "upgrade-available"
    if case_review is not None:
        from institution_case_review import TRANSITION
        assert plan["compatibility"]["reviewed_transition"] == TRANSITION
        assert not plan["compatibility"]["migration_required"]
        assert "semester_rollback_notice" not in plan["compatibility"]
        print("Reviewed transition verified ·", TRANSITION, flush=True)
    grader = "src/autograde/platform_grader.py"
    grade_continuity = (b"def _shorten_rubric(" in (candidate / grader).read_bytes()
                        and b"def _shorten_rubric(" not in (source / grader).read_bytes())
    compact_result = None
    budget = retained is not None
    if budget:
        info = plan["compatibility"]
        assert info["reviewed_transition"] == "grading-budget-r10.47-r10.48"
        assert not info["migration_required"] and "requires_r1047_recipe_check" not in info
        assert "proxy_policy" not in info and "student_rollback_notice" not in info
        print("Reviewed transition verified · grading-budget-r10.47-r10.48", flush=True)
    if grade_continuity:
        assert plan["compatibility"]["reviewed_transition"] == "grade-continuity-r10.46-r10.47"
        assert not plan["compatibility"]["migration_required"]
        assert "proxy_policy" not in plan["compatibility"] and "student_rollback_notice" not in plan["compatibility"]
        print("Reviewed transition verified · grade-continuity-r10.46-r10.47", flush=True)
    editor = "src/autograde/python_faculty.py"
    if (candidate / editor).is_file() and not (source / editor).exists():
        assert plan["compatibility"]["reviewed_transition"] == "faculty-editor-r10.34-r10.35"
        assert "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · faculty-editor-r10.34-r10.35", flush=True)
    draft = "src/autograde/workshops/faculty/author_draft.js"
    if (source / editor).is_file() and (candidate / draft).is_file() and not (source / draft).exists():
        assert plan["compatibility"]["reviewed_transition"] == "faculty-draft-r10.35-r10.36"
        assert not plan["compatibility"]["migration_required"]
        assert "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · faculty-draft-r10.35-r10.36", flush=True)
    supervisor = "scripts/deploy/supervisor.py"
    if (b"supports_stop_report" in (candidate / supervisor).read_bytes()
            and b"supports_stop_report" not in (source / supervisor).read_bytes()):
        assert plan["compatibility"]["reviewed_transition"] == "portal-drain-r10.36-r10.37"
        assert not plan["compatibility"]["migration_required"]
        print("Reviewed transition verified · portal-drain-r10.36-r10.37", flush=True)
    studio = "src/autograde/python_faculty_studio.py"
    if (candidate / studio).is_file() and not (source / studio).exists():
        assert plan["compatibility"]["reviewed_transition"] == "faculty-studio-r10.37-r10.38"
        assert not plan["compatibility"]["migration_required"]
        assert "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · faculty-studio-r10.37-r10.38", flush=True)
    policy = "src/autograde/python_web_policy.py"
    if ((source / policy).is_file() and (candidate / policy).is_file()
            and b"def enable_browser(" not in (source / policy).read_bytes()
            and b"def enable_browser(" in (candidate / policy).read_bytes()):
        assert plan["compatibility"]["reviewed_transition"] == "browser-setup-r10.33-r10.34"
        assert "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · browser-setup-r10.33-r10.34", flush=True)
    if ((source / _PRACTICE_EDITOR).is_file() and (candidate / _PRACTICE_EDITOR).is_file()
            and b"practice-editor-renew-submit" not in (source / _PRACTICE_EDITOR).read_bytes()
            and b"practice-editor-renew-submit" in (candidate / _PRACTICE_EDITOR).read_bytes()):
        assert plan["compatibility"]["reviewed_transition"] == "browser-handoff-r10.32-r10.33"
        assert "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · browser-handoff-r10.32-r10.33", flush=True)
    driver = "src/autograde/fixed_stdio_container_driver.py"
    adding_first_case = (b"python_first" in (candidate / driver).read_bytes()
                         and b"python_first" not in (source / driver).read_bytes())
    if adding_first_case:
        assert plan["compatibility"]["reviewed_transition"] == "python-first-case-r9.5-r9.6"
        assert "requires_legacy_recipe_check" not in plan["compatibility"]
        print("Reviewed transition verified · python-first-case-r9.5-r9.6", flush=True)
    teaching_module = "src/autograde/instructor_teaching.py"
    adding_teaching = not (source / teaching_module).is_file() and (candidate / teaching_module).is_file()
    if adding_teaching:
        assert plan["compatibility"]["reviewed_transition"] == "instructor-teaching-r8.5-r8.6"
        print("Reviewed transition verified · instructor-teaching-r8.5-r8.6", flush=True)
    preview_module = "src/autograde/instructor_student_preview.py"
    upgrading_preview = not (source / preview_module).is_file() and (candidate / preview_module).is_file()
    if upgrading_preview:
        assert plan["compatibility"].get("reviewed_transition") == "python-preview-r5-r8.1"
        print("Reviewed transition verified · python-preview-r5-r8.1", flush=True)
    if (candidate / "src/autograde/operations_public.py").is_file() and not (source / "src/autograde/operations_public.py").is_file():
        assert plan["compatibility"].get("reviewed_transition") == "public-tls-r8.2-r8.3"
        print("Reviewed transition verified · public-tls-r8.2-r8.3", flush=True)
    if plan["compatibility"].get("reviewed_transition") == "restore-review-r8.3-r8.4":
        print("Reviewed transition verified · restore-review-r8.3-r8.4", flush=True)
    old_proxy, new_proxy = ((version / _PORTAL_TEMPLATE).read_text() for version in (source, candidate))
    has_attempts = (candidate / _STUDENT_ATTEMPTS).is_file()
    adding_attempts = has_attempts and not (source / _STUDENT_ATTEMPTS).is_file()
    module = "src/autograde/python_web_submission.py"
    adding_web = (candidate / module).is_file() and not (source / module).is_file()
    if adding_web:
        assert plan["compatibility"]["reviewed_transition"] == "python-web-r10.27-r10.30"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · python-web-r10.27-r10.30", flush=True)
    if adding_attempts:
        assert plan["compatibility"]["reviewed_transition"] == "student-feedback-r10.23-r10.27"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · student-feedback-r10.23-r10.27", flush=True)
    table_draft = None
    if (candidate / _TABLE_MODULE).is_file() and not (source / _TABLE_MODULE).is_file():
        assert plan["compatibility"]["reviewed_transition"] == "python-table-r10.8-r10.10"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · python-table-r10.8-r10.10", flush=True)
        table_draft = []
    adding_precheck = _has_precheck(candidate) and not _has_precheck(source)
    if adding_precheck:
        assert plan["compatibility"]["reviewed_transition"] == "python-precheck-r10.4-r10.8"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · python-precheck-r10.4-r10.8", flush=True)
    syntax_record = []

    def precheck(demo, teacher, phase):
        if phase == "upgrade" or adding_precheck:
            admin = _assignment_admin(root, image) if phase == "upgrade" else None
            _check_precheck_lesson(demo, teacher, root, web, api, admin, phase, syntax_record,
                                   prepared=retained["syntax"] if budget else None)

    adding_portal_practice = (candidate / _PORTAL_PRACTICE).is_file() and not (source / _PORTAL_PRACTICE).is_file()
    if adding_portal_practice:
        assert plan["compatibility"]["reviewed_transition"] == "python-portal-practice-r9.8-r10.4"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · python-portal-practice-r9.8-r10.4", flush=True)
    adding_results_settings = (candidate / _RESULTS_SETTINGS).is_file() and not (source / _RESULTS_SETTINGS).is_file()
    if adding_results_settings:
        assert plan["compatibility"]["reviewed_transition"] == "results-scope-r9.6-r9.8"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · results-scope-r9.6-r9.8", flush=True)
    adding_feedback = (candidate / _RECEIPT_FEEDBACK).is_file() and not (source / _RECEIPT_FEEDBACK).is_file()
    if adding_feedback:
        assert plan["compatibility"]["reviewed_transition"] == "receipt-feedback-r9.3-r9.5"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · receipt-feedback-r9.3-r9.5", flush=True)
    has_catalog = (candidate / _WORKSHOP_CATALOG).is_file()
    adding_catalog = has_catalog and not (source / _WORKSHOP_CATALOG).is_file()
    workshop_draft = [] if has_catalog else None
    if adding_catalog:
        assert plan["compatibility"]["reviewed_transition"] == "workshop-catalog-r9.2-r9.3"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · workshop-catalog-r9.2-r9.3", flush=True)
    adding_progress = _has_grading_progress(candidate) and not _has_grading_progress(source)
    if adding_progress:
        assert plan["compatibility"]["reviewed_transition"] == "grading-progress-r9.1-r9.2"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · grading-progress-r9.1-r9.2", flush=True)
    adding_comparison = _has_case_comparison(candidate) and not _has_case_comparison(source)
    if adding_comparison:
        assert plan["compatibility"]["reviewed_transition"] == "case-comparison-r9.0-r9.1"
        assert old_proxy == new_proxy and "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · case-comparison-r9.0-r9.1", flush=True)
    adding_practice = not (source / _PRACTICE_MODULE).is_file() and (candidate / _PRACTICE_MODULE).is_file()
    mismatch = [] if adding_practice else None
    if adding_practice:
        assert plan["compatibility"]["reviewed_transition"] == "instructor-practice-r8.9-r9.0"
        assert old_proxy == new_proxy and _DIRECT_CLAIM in old_proxy
        assert "proxy_policy" not in plan["compatibility"]
        print("Reviewed transition verified · instructor-practice-r8.9-r9.0", flush=True)
    classroom_start = _DIRECT_CLAIM not in old_proxy and _DIRECT_CLAIM in new_proxy
    practice = "src/autograde/python_lab_browser.py"
    cafe_draft = None
    if (candidate / _CAFE_BANK).is_file() and not (source / _CAFE_BANK).exists():
        assert plan["compatibility"]["reviewed_transition"] == "cafe-review-r10.41-r10.42"
        assert old_proxy == new_proxy and not plan["compatibility"]["migration_required"]
        assert "semester_rollback_notice" not in plan["compatibility"]
        cafe_draft = []
        print("Reviewed transition verified · cafe-review-r10.41-r10.42", flush=True)
    if ((candidate / practice).is_file() and (source / practice).is_file()
            and b"_COURSE_NOTICES_SHA256" in (candidate / practice).read_bytes()
            and b"_COURSE_NOTICES_SHA256" not in (source / practice).read_bytes()):
        assert plan["compatibility"]["reviewed_transition"] == "resume-practice-r10.40-r10.41"
        assert new_proxy == old_proxy and not plan["compatibility"]["migration_required"]
        print("Reviewed transition verified · resume-practice-r10.40-r10.41", flush=True)
    progress_ui = "web/src/features/student/PendingReceipt.tsx"
    if ((candidate / progress_ui).is_file() and (source / progress_ui).is_file()
            and b"WebSubmissionProgress" in (candidate / progress_ui).read_bytes()
            and b"WebSubmissionProgress" not in (source / progress_ui).read_bytes()):
        assert plan["compatibility"]["reviewed_transition"] == "receipt-recovery-r10.39-r10.40"
        assert new_proxy == old_proxy and not plan["compatibility"]["migration_required"]
        print("Reviewed transition verified · receipt-recovery-r10.39-r10.40", flush=True)
    term_drafts = term_proxy = None
    if _has_term_schedule(candidate) and not _has_term_schedule(source):
        assert (source / _TERM_IMPORT).is_file()
        assert plan["compatibility"]["reviewed_transition"] == "term-schedule-r10.43-r10.44"
        assert new_proxy == old_proxy and not plan["compatibility"]["migration_required"]
        assert "semester_rollback_notice" not in plan["compatibility"]
        term_drafts = {"dates": _term_dates()}
        print("Reviewed transition verified · term-schedule-r10.43-r10.44", flush=True)
    elif (candidate / _TERM_IMPORT).is_file() and not (source / _TERM_IMPORT).is_file():
        assert plan["compatibility"]["reviewed_transition"] == "python-term-import-r10.42-r10.43"
        assert plan["compatibility"]["proxy_policy"] == "manual-review-required"
        assert not plan["compatibility"]["migration_required"]
        assert "semester_rollback_notice" not in plan["compatibility"]
        # Apply only the extra location on a disposable copy of the test proxy.
        anchor = "    # Instructor-only full assignment archive"
        block = new_proxy[new_proxy.index("    # Instructor semester archive"):new_proxy.index(anchor)]
        cms_note = "    # Git-backed CMS files: 25 MiB each, plus multipart overhead.\n"
        assert old_proxy.replace(cms_note, "").replace(anchor, block + anchor) == new_proxy.replace(cms_note, "")
        installed = (root / "config/nginx.conf").read_text()
        assert installed.count(anchor) == 1
        upstream = re.search(r"proxy_pass (http://127\.0\.0\.1:\d+);", installed.split(anchor)[1])[1]
        block = block.replace("http://127.0.0.1:18081", upstream)
        term_proxy = root / "config/test-import.conf"
        term_proxy.write_text(installed.replace(anchor, block + anchor))
        term_drafts = {}
        print("Reviewed transition verified · python-term-import-r10.42-r10.43", flush=True)
    elif (candidate / _SEMESTER_CHECK).is_file() and not (source / _SEMESTER_CHECK).is_file():
        assert new_proxy == old_proxy.replace(r"grades\.csv|submissions\.zip", r"grades\.csv|submissions\.zip|check\.html")
        assert old_proxy != new_proxy and not plan["compatibility"]["migration_required"]
        assert plan["compatibility"]["reviewed_transition"] == "semester-check-r10.38-r10.39"
        assert plan["compatibility"]["proxy_policy"] == "manual-review-required"
        print("Reviewed transition verified · semester-check-r10.38-r10.39", flush=True)
    elif old_proxy != new_proxy and "zone=portal_course:" in new_proxy:
        if "zone=portal_course_reads:" in new_proxy and "zone=portal_course_reads:" not in old_proxy:
            assert _DIRECT_CLAIM in old_proxy and _DIRECT_CLAIM in new_proxy
            assert "zone=portal_course_reads:" not in (root / "config/nginx.conf").read_text()
            _check_claim_limits(new_proxy)
            transition = "web-class-r10.30-r10.31"
        elif classroom_start:
            assert all((version / teaching_module).is_file() for version in (source, candidate))
            assert "zone=portal_course:" in old_proxy
            assert _DIRECT_CLAIM not in (root / "config/nginx.conf").read_text()
            _check_claim_limits(new_proxy)
            transition = "classroom-start-r8.6-r8.9"
        else:
            assert "zone=portal_course:" not in old_proxy
            transition = "classroom-proxy-r8.4-r8.5"
        assert plan["compatibility"]["reviewed_transition"] == transition
        assert plan["compatibility"]["proxy_policy"] == "manual-review-required"
        print("Reviewed transition verified ·", transition, flush=True)
    preview_draft = [] if upgrading_preview else None
    previous, current = plan["current_release"], plan["target_release"]
    assert previous != current
    _check_release(root, source, previous, env)
    if b"def _verify_installed_package(" in (candidate / "scripts/deploy/upgrade_release.py").read_bytes():
        # On the stopped throwaway installation, simulate a partial R5 venv.
        # Leave the original source manifest and its own wheel untouched.
        lesson, = (root / ".venv/lib").glob(
            "python*/site-packages/autograde/workshops/python_bicycle/instructor/tests.json")
        parked = root.parent / "parked-tests.json"
        assert not parked.exists()
        lesson.rename(parked)
        original = (root / "installation.json").read_bytes()
        try:
            for command in (["upgrade-plan"], ["upgrade", "--backup", snapshot["archive"],
                                                "--backup-sha256", snapshot["sha256"]]):
                rejected = subprocess.run([*entry, *command, "--profile", profile], env=env, cwd=candidate,
                                          capture_output=True, timeout=90)
                assert rejected.returncode == 1
                assert "설치된 .venv" in json.loads(rejected.stderr)["message"]
                assert (root / "installation.json").read_bytes() == original
                assert not (root / "run/upgrade.json").exists()
        finally:
            parked.rename(lesson)
        _check_release(root, source, previous, env)
        print("Missing installed lesson blocked planning and upgrade before switching", flush=True)
    for cmd, expected, target, release in (("upgrade", "upgraded", candidate, current),
                                            ("rollback", "rolled-back", source, previous)):
        feedback_notice = None
        if cmd == "rollback":
            if has_attempts and b"rollback-plan" in (candidate / "scripts/deploy/deploy.py").read_bytes():
                # Plan from the saved slot without passing a backup or contacting Docker.
                paths = [root / "installation.json", root / "data/state.sqlite3", *settings]
                before = {p: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).digest()) for p in paths}
                undo = run("rollback-plan")
                assert undo["status"] == "rollback-available"
                assert (undo["current_release"], undo["target_release"]) == (current, previous)
                assert not undo["will_change"] and not undo["started"]
                assert undo["backup_required"] and undo["backup_verified"] is False
                assert not (root / "run/upgrade.json").exists()
                assert {p: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).digest()) for p in paths} == before
                compatibility = undo["compatibility"]
                if case_review is not None:
                    assert compatibility["reviewed_transition"] == TRANSITION
                    assert compatibility["storage_sha256"] == plan["compatibility"]["target_sha256"]
                    assert compatibility["target_sha256"] == plan["compatibility"]["storage_sha256"]
                    assert compatibility["edition"] == plan["compatibility"]["edition"]
                    feedback_notice = compatibility["semester_rollback_notice"]
                    assert "R10.49.2" in feedback_notice and "소수 배점" in feedback_notice
                    assert "기존 제출과 점수" in feedback_notice
                if term_drafts is not None and "dates" in term_drafts:
                    assert compatibility["reviewed_transition"] == "term-schedule-r10.43-r10.44"
                    assert compatibility.get("proxy_policy") != "manual-review-required"
                    feedback_notice = compatibility["semester_rollback_notice"]
                    assert "일정" in feedback_notice
                elif term_drafts is not None:
                    assert compatibility["reviewed_transition"] == "python-term-import-r10.42-r10.43"
                    assert compatibility["proxy_policy"] == "manual-review-required"
                    feedback_notice = compatibility["semester_rollback_notice"]
                    assert "학기 ZIP" in feedback_notice and "기존 초안" in feedback_notice
                if cafe_draft is not None:
                    assert compatibility["reviewed_transition"] == "cafe-review-r10.41-r10.42"
                    feedback_notice = compatibility["semester_rollback_notice"]
                    assert "기존 초안" in feedback_notice and "평가 항목 비교" in feedback_notice
                if adding_attempts:
                    assert compatibility["reviewed_transition"] == "student-feedback-r10.23-r10.27"
                    assert compatibility["requires_feedback_check"] is True
                    feedback_notice = compatibility["student_rollback_notice"]
                    assert "R10.23" in feedback_notice and "제출 기록" in feedback_notice
                elif adding_web:
                    assert "웹 공식 제출" in compatibility["student_rollback_notice"]
                elif budget:
                    assert compatibility["reviewed_transition"] == "grading-budget-r10.47-r10.48"
                    assert compatibility["requires_r1047_recipe_check"] is True
                    assert compatibility["storage_sha256"] == plan["compatibility"]["target_sha256"]
                    assert compatibility["target_sha256"] == plan["compatibility"]["storage_sha256"]
                    feedback_notice = compatibility["student_rollback_notice"]
                    assert "전체 채점 시간" in feedback_notice and "기존 점수" in feedback_notice
                elif grade_continuity:
                    assert compatibility["reviewed_transition"] == "grade-continuity-r10.46-r10.47"
                    assert compatibility["storage_sha256"] == plan["compatibility"]["target_sha256"]
                    assert compatibility["target_sha256"] == plan["compatibility"]["storage_sha256"]
                    assert not compatibility.get("requires_feedback_check")
                    feedback_notice = compatibility["student_rollback_notice"]
                    assert "로그인 연장" in feedback_notice and "평가 항목" in feedback_notice
                else:
                    assert not compatibility.get("requires_feedback_check")
                    assert "student_rollback_notice" not in compatibility
                print("Read-only rollback plan verified · saved release and backup requirement", flush=True)
            if adding_first_case or budget:
                # Temporarily substitute only a synthetic recipe on this
                # stopped, disposable installation. Never write the DB.
                db = (root / "data/state.sqlite3").as_uri() + "?mode=ro&immutable=1"
                with closing(sqlite3.connect(db, uri=True)) as conn:
                    (path,) = conn.execute("SELECT assessment_path FROM bundle_submission_receipts LIMIT 1").fetchone()
                recipe = Path(path) / "fixed-stdio.json"
                assert recipe.resolve(strict=True) == recipe
                assert recipe.parent.parent == root / "data/instructor-inputs/assessment"
                # Stay in the same directory. Moving a read-only directory
                # across parents would require writing its ".." entry on macOS.
                parked = recipe.parent.with_name(".parked-assessment")
                assert not parked.exists()
                newer = subprocess.check_output(
                    [root / ".venv/bin/python", "-IB", "-c",
                     "import sys; from autograde.fixed_stdio_grader import RECIPE; sys.stdout.buffer.write(RECIPE)"],
                    env=env, timeout=30)
                assert newer != recipe.read_bytes()
                if budget:
                    assert hashlib.sha256(recipe.read_bytes()).hexdigest() == "1b1e694f98b595f6d6423b3dc0fd7d384a21ab74a4c2ad9c4ef467abfca34bc2"
                    assert hashlib.sha256(newer).hexdigest() == "342894e7bb40739f40b86843330e28b7667d5f62585b53e6162c0f2f3258313b"
                record = (root / "installation.json").read_bytes()
                # Published trees are read-only. Swap the whole fixture
                # without changing its contents or weakening any permissions.
                recipe.parent.rename(parked)
                try:
                    recipe.parent.mkdir(mode=0o700)
                    (recipe.parent / "grade.py").write_bytes((parked / "grade.py").read_bytes())
                    recipe.write_bytes(newer)
                    if budget:
                        denied = subprocess.run([*entry, "rollback-plan", "--profile", profile],
                                                env=env, cwd=candidate, capture_output=True, timeout=90)
                        assert denied.returncode == 1
                        assert "incompatible_grading_recipe" in json.loads(denied.stderr)["message"]
                        assert (root / "installation.json").read_bytes() == record
                        assert not (root / "run/upgrade.json").exists()
                        print("Newer grading recipe blocked rollback planning", flush=True)
                    rejected = subprocess.run(
                        [*entry, "rollback", "--profile", profile, "--backup", snapshot["archive"],
                         "--backup-sha256", snapshot["sha256"]],
                        env=env, cwd=candidate, capture_output=True, timeout=90)
                    assert rejected.returncode == 1
                    assert "incompatible_grading_recipe" in json.loads(rejected.stderr)["message"]
                    assert (root / "installation.json").read_bytes() == record
                    assert not (root / "run/upgrade.json").exists()
                finally:
                    if recipe.parent.exists():
                        recipe.parent.rename(root.parent / "simulated-assessment")
                    parked.rename(recipe.parent)
                print("Newer grading recipe blocked rollback before switching", flush=True)
            _reject_broken_frontend(root, candidate, env, profile, snapshot)
            _check_release(root, candidate, current, env)
        reply = run(cmd, "--backup", snapshot["archive"], "--backup-sha256", snapshot["sha256"])
        if feedback_notice:
            assert feedback_notice in reply["next_steps"]
        assert reply["portal_assets_verified"] and not reply["data_restored"]
        if plan["compatibility"].get("proxy_policy") == "manual-review-required":
            nginx, = (step for step in reply["next_steps"] if "Nginx" in step)
            if term_drafts is not None:
                assert "assignments/import-term" in nginx and "65m" in nginx
        assert reply["status"] == expected and not run("status")["running"]
        _check_release(root, target, release, env)
        assert all(p.read_bytes() == original for p, original in settings.items())
        if grade_continuity or budget:
            compact_result = _grade_continuity(root, env, cmd, compact_result)
        if cmd == "upgrade":
            stale = run("backup", "--destination", root.parent / "backups")
            assert stale["backup"] == "completed"
        try:
            assert all(run("start")["checks"].values())
            config = term_proxy if cmd == "upgrade" and term_proxy is not None else root / "config/nginx.conf"
            with _proxy(root, config, env, web):
                checks = run("check")
                assert all(len(checks[k]) == 8 and all(checks[k].values()) for k in ("internal", "https"))
                if (target / "src/autograde/operations_public.py").is_file():
                    _check_public_tls(root, env)
                if classroom_start:
                    _check_student_assets(root, web, recovery=cmd == "upgrade")
                if adding_practice:
                    _check_student_assets(root, web, recovery=True, follow_up=cmd == "upgrade")
                if (candidate / _PRACTICE_FRAME).is_file():
                    _check_browser_practice(root, web, cmd, enabled=(target / _PRACTICE_FRAME).is_file())
                progress = _has_grading_progress(target)
                if adding_progress or progress:
                    _check_progress_assets(root, web, enabled=progress)
                trial, previous_code = _exercise_changed_server(
                    trial, records, web, api, code, previous_code, cmd, preview_draft,
                    cafe_draft=cafe_draft, term_drafts=term_drafts, case_review=case_review,
                    checker=((target / _SEMESTER_CHECK).is_file() if (candidate / _SEMESTER_CHECK).is_file() else None),
                    precheck=precheck if _has_precheck(candidate) else None,
                    table_draft=(retained["table"] if budget and cmd == "upgrade"
                                 else [] if cmd == "upgrade" and (target / _TABLE_MODULE).is_file()
                                 and table_draft is None else table_draft),
                    workshop_draft=workshop_draft if cmd == "upgrade" or adding_catalog or has_attempts else None,
                    retained_catalog=(target / _WORKSHOP_CATALOG).is_file(),
                    adding_results_settings=adding_results_settings, student_attempts=(target / _STUDENT_ATTEMPTS).is_file(),
                    attempts_reverted=adding_attempts and cmd == "rollback",
                    web_transition=adding_web,
                    practice_root=root if adding_portal_practice or (target / _PORTAL_PRACTICE).is_file() else None,
                    practice_reverted=adding_portal_practice and cmd == "rollback",
                    feedback=(target / _RECEIPT_FEEDBACK).is_file(),
                    feedback_reverted=adding_feedback and cmd == "rollback",
                    progress=progress, progress_reverted=adding_progress and cmd == "rollback",
                    comparison=_has_case_comparison(target),
                    comparison_reverted=adding_comparison and cmd == "rollback",
                    practice=(target / _PRACTICE_MODULE).is_file(), mismatch=mismatch,
                    teaching=(target / teaching_module).is_file(),
                    teaching_removed=adding_teaching and cmd == "rollback")
        finally:
            assert not run("stop")["running"]
        if cmd == "upgrade":
            # Same application release, but missing the third submission.
            run("rollback", "--backup", stale["archive"], "--backup-sha256", stale["sha256"], reject=True)
            _check_release(root, candidate, current, env)
            print("Rollback rejected stale backup from same release", flush=True)
            snapshot = run("backup", "--destination", root.parent / "backups")
            assert snapshot["backup"] == "completed" and snapshot["sha256"] != stale["sha256"]
    if adding_results_settings:
        print("HTTPS classroom · settings rollout and rollback preserved scoped results navigation", flush=True)
    if classroom_start:
        print("HTTPS classroom · projection and student retry assets verified across upgrade and rollback", flush=True)
    if adding_first_case or budget:
        print("Legacy grading recipe verified across upgrade and rollback", flush=True)


def _requested_workers(workers, class_size, web_class_size):
    if workers is not None and (type(workers) is not int or not 1 <= workers <= 16
                                or (class_size is None) == (web_class_size is None)):
        raise pytest.UsageError("--institution-workers requires 1..16 and exactly one fresh institution class")
    if class_size is None and web_class_size is None:
        return None
    return 4 if workers is None else workers


def _installed_workers(root, web, api, expected):
    """Check the installed CSV and the live portal's startup report, not the input profile alone."""
    with (root / "pilot.csv").open(newline="", encoding="utf-8-sig") as stream:
        counts = [row["value"] for row in csv.DictReader(stream) if row["key"] == "bundle_worker_count"]
    if counts != [str(expected)]:
        raise AssertionError("Installed worker count does not match the rehearsal profile")
    starts = []
    with (root / "logs/portal.log").open(encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if (isinstance(row, dict) and row.get("ok") is True and row.get("grading") == "docker"
                    and row.get("web") == web.public_base_url and row.get("api") == api.public_base_url):
                starts.append(row.get("workers"))
    if starts != [expected] or type(starts[0]) is not int:
        raise AssertionError("Running portal worker count is missing, ambiguous or differs from the installed CSV")
    return starts[0]


def _verify_install_pair(run):
    """Allow a cold frontend build more time than an idempotency check."""
    for step, limit, expected in (("initial", 900, "installed"), ("repeat", 120, "already-installed")):
        try:
            reply = run("install", limit)
        except subprocess.TimeoutExpired:
            # Never echo the command, local paths or captured process output.
            print(f"INSTALL_TIMEOUT {step} {limit}", flush=True)
            raise AssertionError("Installation check exceeded its time limit") from None
        assert reply["status"] == expected


@contextmanager
def _running_installation(run, source):
    """Always attempt cleanup, even when start fails before spawning a portal."""
    started = False
    try:
        reply = run("start")
        started = True
        assert all(reply["checks"].values())
        yield
    finally:
        before = time.monotonic()
        stopped = run("stop")
        assert not stopped["running"]
        if (source / "src/autograde/workshops/faculty/author_draft.js").is_file():
            # A released lock alone does not establish a clean shutdown.
            elapsed = time.monotonic() - before
            grace = runpy.run_path(str(source / "scripts/deploy/deployment_config.py"))["ASGI_PORTAL_GRACE"]
            print(f"Portal stop completed in {elapsed:.3f}s (guard deadline {grace}s)", flush=True)
            assert elapsed < grace, "Portal stop reached forced termination window; inspect before accepting"
            # A refused start (e.g. occupied port) followed by the exact idle
            # response has no shutdown report. Preserve the original error.
            if ((started or stopped != {"running": False})
                    and b"supports_stop_report" in (source / "scripts/deploy/supervisor.py").read_bytes()):
                assert stopped.get("portal_shutdown") == "clean"
                print("Portal process acknowledged a clean exit", flush=True)


def test_python_institution_from_clean_archive(request, isolated_image, tmp_path):
    if not request.config.getoption("--rehearse-institution-install") or os.name != "posix":
        pytest.skip("Run only on a dedicated installation rehearsal host")
    if request.config.getoption("--isolated-grading-runtime") != "docker" or sys.version_info < (3, 12):
        pytest.skip("Installation rehearsal requires Docker and Python 3.12+")
    from classroom_https import LOOPBACK
    prior = request.config.getoption("--upgrade-from-archive")
    prior_pin = request.config.getoption("--upgrade-from-sha256")
    class_size = request.config.getoption("--institution-class-size")
    web_class_size = request.config.getoption("--institution-web-class-size")
    requested = request.config.getoption("--institution-workers")
    workers = _requested_workers(requested, class_size, web_class_size)
    browser = request.config.getoption("--python-editor-browser")
    if web_class_size is not None and (prior or prior_pin or class_size or browser):
        raise pytest.UsageError("A portal-only class trial requires its own fresh installation")
    if browser and (prior or class_size):
        raise pytest.UsageError("Web receipt verification needs its own fresh installation")
    if class_size is not None and (prior or prior_pin):
        raise pytest.UsageError("Concurrent class trials require a fresh installation")
    if (prior is not None or prior_pin is not None) and not (prior and prior_pin):
        raise pytest.UsageError("Provide both --upgrade-from-archive and --upgrade-from-sha256")
    env = dict(os.environ, NEXT_TELEMETRY_DISABLED="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    env.pop("PYTHONPATH", None)
    env.pop("VIRTUAL_ENV", None)
    with tempfile.TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as tmp:
        stage = Path(tmp).resolve()
        previous = _extract_release(Path(prior), prior_pin, stage / "previous") if prior else None
        if previous:
            print("Previous archive", prior_pin, flush=True)
        candidate = _candidate_release(stage, env, request.config.getoption("--candidate-archive"),
                                       request.config.getoption("--candidate-sha256"))
        source = previous or candidate
        review_module = "src/autograde/assignment_case_review.py"
        case_review = None
        if previous and (candidate / review_module).is_file() and not (previous / review_module).exists():
            from institution_case_review import CaseReview
            case_review = CaseReview()
        fixed = "src/autograde/fixed_stdio_grader.py"
        marker = b"PRE_BUDGET_RECIPE_SHA256"
        retained = ({} if previous and (previous / fixed).is_file() and (candidate / fixed).is_file()
                    and marker in (candidate / fixed).read_bytes() and marker not in (previous / fixed).read_bytes()
                    else None)
        host = "macos" if sys.platform == "darwin" else "ubuntu"
        root = stage / "server"
        tls = _certificate(stage)
        env["SSL_CERT_FILE"] = str(stage / "ca.pem")
        ports = _ports(2)
        web, api = [SimpleNamespace(public_base_url=f"https://{LOOPBACK}:{port}", demo_tls_context=tls) for port in ports]
        profile = stage / "test.json"
        entry = [sys.executable, "-B", source / "scripts/deploy/deploy.py"]
        def run(cmd, timeout=120):
            out = subprocess.check_output([*entry, cmd, "--profile", profile], env=env, cwd=source, timeout=timeout)
            return json.loads(out.decode().strip().splitlines()[-1])["result"]
        for platform in ("ubuntu", "windows-wsl2", "macos"):
            values = json.loads((source / f"config/deployment/institution-{platform}.example.json").read_text())
            if requested is not None and host == platform:
                values["worker_count"] = workers
            values.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                          runner_image=isolated_image, web_url=web.public_base_url, api_url=api.public_base_url,
                          allowed_cidrs=["127.0.0.1/32"])
            profile.write_text(json.dumps(values))
            assert not run("plan")["will_change"] and not root.exists()
            if host == platform:
                local = profile.read_bytes()
        profile.write_bytes(local)
        if workers is not None:
            assert json.loads(local)["worker_count"] == workers
        _verify_install_pair(run)
        manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
        release = json.loads(local)["installation_id"] + "-" + hashlib.sha256(
            json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
        _check_release(root, source, release, env)
        print("Installed runtime matches archive wheel ·", release, flush=True)
        print("Installed locked wheel, compiled Next and confirmed repeat install", flush=True)
        probe = json.loads(subprocess.check_output([root / ".venv/bin/python", "-I", "-m",
            "autograde.operations_cli", "python-check", "--config", root / "pilot.csv"], env=env, cwd=root, timeout=90))
        assert probe["ok"] and probe["result"]["solution_score"] == 100
        assert probe["result"]["negative_score"] == 0 and probe["result"]["tests_per_answer"] == 5
        password = secrets.token_urlsafe(28)
        _init_account([*entry, "init-admin", "--profile", profile, "--username", "owner",
                       "--name", "시험 관리자"], env, password)
        # Restrict the proxy to the ephemeral loopback ports even on a shared test host.
        conf = root / "config/nginx.conf"
        text = re.sub(r"^user [^\n]+;\n", "", conf.read_text(), flags=re.MULTILINE)
        for port in ports:
            text = text.replace(f"listen {port} ssl;", f"listen 127.0.0.1:{port} ssl;")
        assert re.findall(r"^\s*listen\s+([^;]+);", text, flags=re.M) == [f"127.0.0.1:{p} ssl" for p in ports]
        conf.write_text(text)
        with _running_installation(run, source):
            # Simulate a common partial deployment, with both HTML pages still
            # served successfully and only public CSS assets returning 404.
            locations = root / "config/nginx-next.locations.conf"
            original = locations.read_text()
            route = "location ^~ /app/_next/static/ {"
            assert original.count(route) == 1
            try:
                locations.write_text(original.replace(route, route + "\n    if ($uri ~* [.]css$) { return 404; }"))
                with _proxy(root, conf, env, web):
                    bad = subprocess.run([*entry, "check", "--profile", profile], env=env, cwd=source,
                                         stdout=subprocess.PIPE, timeout=90)
                    assert bad.returncode == 2
                    reply = json.loads(bad.stdout)
                    assert not reply["ok"] and all(reply["result"]["internal"].values())
                    assert reply["result"]["portal_asset_errors"] == {
                        "https": {"instructor_portal": "css_http_404", "student_portal": "css_http_404"}}
                    print("HTTPS-only CSS loss correctly reported for both portals", flush=True)
            finally:
                locations.write_text(original)
            # Both Python listeners serve /readyz. Sending the API origin to
            # the web listener must fail before a student uses a claim code.
            upstream = "proxy_pass http://127.0.0.1:18080;"
            assert upstream in text
            try:
                conf.write_text(text.replace(upstream, "proxy_pass http://127.0.0.1:18081;"))
                with _proxy(root, conf, env, web):
                    bad = subprocess.run([*entry, "check", "--profile", profile], env=env, cwd=source,
                                         stdout=subprocess.PIPE, timeout=90)
                    assert bad.returncode == 2
                    reply = json.loads(bad.stdout)
                    report = reply["result"]
                    assert not reply["ok"] and all(report["internal"].values())
                    assert report["https"]["api"] and not report["https"]["api_route"]
                    assert {k for k, ok in report["https"].items() if not ok} == {"api_route"}
                    assert "18080" in report["api_route_guidance"]
                    print("Detected IDE traffic routed to portal despite passing /readyz", flush=True)
            finally:
                conf.write_text(text)
            with _proxy(root, conf, env, web):
                checks = run("check")
                assert all(all(checks[k].values()) and len(checks[k]) == 8 and checks[k]["api_route"]
                           for k in ("internal", "https"))
                assert "portal_asset_errors" not in checks
                assert "api_route_guidance" not in checks
                print("8 internal and 8 external checks including IDE API, JS and CSS verified on loopback HTTPS", flush=True)
                if (source / "src/autograde/operations_public.py").is_file():
                    _check_public_tls(root, env)
                if (source / _PRACTICE_FRAME).is_file():
                    _check_browser_practice(root, web, "fresh")
                if workers is not None:
                    workers = _installed_workers(root, web, api, workers)
                    print(f"Installed grading workers verified at startup · {workers}", flush=True)
                trial = _course(source, root, env, web, api, password, isolated_image, class_size=class_size,
                                web_class_size=web_class_size, workers=workers,
                                precheck=not previous and _has_precheck(source), retained=retained, case_review=case_review,
                                browser=(browser, tmp_path) if browser else None)
                if _DIRECT_CLAIM in (source / _PORTAL_TEMPLATE).read_text():
                    _check_claim_limits(conf.read_text())
                    _check_student_assets(root, web, recovery=True, follow_up=(source / _PRACTICE_MODULE).is_file())
                    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
                    starter = source / "src/autograde/workshops/python_bicycle/starter/main.py"
                    client = demo["connect"](web, api, trial.course, "990001", trial.pin, trial.assignment,
                                             starter_source=starter.read_bytes())
                    assert client.web_retries_429 == 0
                    client.request("/v1/sessions/current", method="DELETE", expected=(204,))
                    print("HTTPS classroom · direct claim route and login limits verified", flush=True)
        (stage / "backups").mkdir(mode=0o700)
        backup = subprocess.check_output([*entry, "backup", "--profile", profile, "--destination", stage / "backups"],
                                         env=env, cwd=source, timeout=90)
        snapshot = json.loads(backup)["result"]
        assert snapshot["backup"] == "completed"
        replay = json.loads(subprocess.check_output([
            root / ".venv/bin/python", "-I", "-m", "autograde.operations_cli", "rehearse-restore", snapshot["archive"],
            "--sha256", snapshot["sha256"], "--compare-data-root", root / "data"], env=env, cwd=root, timeout=120))
        assert replay["ok"] and replay["result"]["offline_checks_passed"] and not replay["result"]["services_started"]
        print("Stopped installation · backup and offline rehearsal verified", flush=True)
        if previous:
            _switch_and_revert(root, previous, candidate, env, profile, trial, web, api, snapshot, isolated_image,
                               retained=retained, case_review=case_review)
            return
        if b"--confirm-access-review" in (source / "src/autograde/operations_cli.py").read_bytes():
            _verify_restore_publications(root, env)
        with _running_installation(run, source):
            assert run("status")["running"]
