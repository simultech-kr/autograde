"""One 20-recipient publication through a disposable HTTPS portal.

Use --classroom-nginx native for the checkout. For a kit, provide
--rehearse-institution-install --candidate-archive ABSOLUTE_PATH --candidate-sha256 PIN.
Both routes require --isolated-grading-image. The kit uses 18080–18082 internally.
This is distinct from the pinned mixed-score capacity/timing study.
Set AUTOGRADE_CHECK_FOLLOWUP=1 for the second 20-seat wave and instructor comparisons.
"""
import base64
from http.client import HTTPSConnection
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

import pytest

from classroom_https import LOOPBACK, ROOT, _certificate, _ports
from institution_capacity import _enroll, _guard, _login, _logout_portal, _roster
from institution_web_capacity import WebSeat, _PRIVATE, _acknowledge, _grant, _guidance_detail, _post
from python_class_load import _setup_seats, _timestamp
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401

N = 20
CASE = "failed:3"


def _stage(name):
    if os.environ.get("AUTOGRADE_CHECK_FOLLOWUP") == "1":
        print("FEEDBACK_STAGE", name, flush=True)


def _connect(demo, web, _api, course, student, pin, assignment):
    # An installed practice ZIP is not required for the file submission path.
    portal, csrf = _login(demo, web, student, pin)
    scope = f"/student/api/course/{course}/assignments/{assignment}"
    data = portal.request(scope)["result"]
    assert (data["student_key"], data["course"]["course_key"], data["assignment_scope"]) == (
        student, course, assignment)
    assert not data["overview"]["latest"] and not data["overview"]["history"]
    item, = data["overview"]["assignments"]
    assert item["assignment_id"] == assignment and re.fullmatch("[0-9a-f]{64}", item["web_submission_revision"])
    return WebSeat(portal, csrf, scope, data["csrf"], item["web_submission_revision"])


def _submit_group(admin, trial, students, seats, partial, *, prior=None):
    gate = threading.Barrier(N, timeout=30)
    score = 100 if prior else 60

    def submit(student, seat):
        code = partial + b"\n# " + secrets.token_hex(10).encode() + b"\n"
        form = dict(csrf=seat.course_csrf, revision=seat.revision, request_id=secrets.token_hex(16),
                    source=base64.urlsafe_b64encode(code).decode("ascii").rstrip("="))
        gate.wait()
        receipt = _post(seat, form)
        assert (receipt["student_key"], receipt["assignment_id"], receipt["course_key"], receipt["replayed"]) == (
            student, trial.assignment, trial.course, False)
        sid = receipt["submission_id"]
        stored = admin.state.get_bundle_receipt(sid)
        assert stored.runner_image == admin.runner_image
        deadline = time.monotonic() + 360
        while time.monotonic() < deadline:
            body = seat.portal.request(seat.scope)["result"]
            latest, = body["overview"]["latest"]
            assert (body["student_key"], latest["submission_id"], latest["code_version"]) == (
                student, sid, stored.source_digest)
            if prior:
                assert (latest["previous_best_id"], latest["previous_best_score"]) == (prior[student], 60)
                assert _PRIVATE not in json.dumps(body)
            if latest["published_at"]:
                assert (latest["state"], latest["score"], latest["max_score"]) == ("published", score, 100)
                if prior:
                    assert [(r["submission_id"], r["score"]) for r in body["overview"]["history"]] == [
                        (sid, 100), (prior[student], 60)]
                return sid, score, stored.source_digest, code
            assert latest["score"] is None
            time.sleep(3)
        raise TimeoutError("The submitted Python answer was not graded and released")

    with ThreadPoolExecutor(max_workers=N) as pool:
        records = list(pool.map(submit, students, seats))
    assert len({r[0] for r in records}) == len({r[2] for r in records}) == N
    return records


def _dashboard(teacher, trial, receipts):
    path = f"/instructor/api/v1/courses/{trial.course}/results?"
    def read(**params):
        page = teacher.request(path + urlencode(dict(assignment_id=trial.assignment, page_size=100, **params)))
        assert _PRIVATE not in json.dumps(page)
        assert len(page["rows"]) == page["total"]
        assert all(row["score"] == 60 and row["submission_id"] == receipts[row["student_key"]]
                   for row in page["rows"])
        return page
    return read


def _selection(form):
    pairs = re.findall(r'name="(pick_[0-9]+)" value="(bsub_[A-Za-z0-9_-]+)"', form.decode())
    assert len(pairs) == len(dict(pairs)) == N
    return dict(pairs)


def _publish(demo, teacher, trial, receipts, read):
    target = f"/courses/{trial.course}/instructor/submissions/guidance-batch"
    scope = dict(assignment_id=trial.assignment, case_filter=CASE)
    path = target + "?" + urlencode(scope)
    field = demo["field"]
    message = "무료 시간 직후의 부분 구간을 확인하세요. " + _PRIVATE + secrets.token_hex(12)
    page = teacher.request(path)
    assert page.count(b'data-testid="batch-recipient"') == N
    chosen = _selection(page)
    assert set(chosen.values()) == set(receipts.values())
    preview = teacher.request(target, form=dict(scope, **chosen, csrf=field(page, "csrf"),
                                                action="preview", message=message))
    assert b'data-testid="batch-publish"' in preview
    assert field(preview, "message") == message
    reviewed = _selection(preview)
    assert set(reviewed.values()) == set(receipts.values())
    assert read(status="guidance_pending")["total"] == 0
    commit = dict(scope, **reviewed, csrf=field(preview, "csrf"), action="publish",
                  ticket=field(preview, "ticket"), message=message)
    redirect = teacher.request(target, form=commit, expected=(303,))
    assert redirect.startswith(target + "?") and _PRIVATE not in redirect
    assert f"{N}명에게 개별 공개했습니다.".encode() in teacher.request(redirect)
    assert b'data-testid="batch-success"' not in teacher.request(target, form=commit, expected=(409,))
    assert b'data-testid="batch-recipient"' not in teacher.request(path)
    return message


def _followup_page(teacher, trial, expected, view=None):
    """Match every student's old ID, explicit response time and latest ID in the same card."""
    route = f"/courses/{trial.course}/instructor/submissions"
    path = route + "/guidance-followup?" + urlencode(dict(assignment_id=trial.assignment))
    if view:
        path += "&view=" + view
    page = unescape(teacher.request(path).decode())
    assert _PRIVATE not in page and "extra_minutes" not in page
    rows = re.findall(r'<article [^>]*data-testid="followup-row"[^>]*>.*?</article>', page, re.S)
    assert len(rows) == len(expected)
    assert {re.search(r"<h4>([0-9]+)</h4>", row)[1] for row in rows} == set(expected)
    for row in rows:
        key = re.search(r"<h4>([0-9]+)</h4>", row)[1]
        sid, ack, retry = expected[key]
        assert f'href="{route}/{sid}#submission-guidance"' in row
        if ack:
            assert f'datetime="{ack}"' in row and "학생 확인" in row
        else:
            assert "확인 응답 없음" in row
        if not retry:
            assert 'data-state="waiting"' in row and 'data-testid="followup-compare"' not in row
            continue
        assert 'data-state="improved"' in row and '#1 · 60점 → #2 · 100점' in row and "+40점" in row
        assert "이번에 통과" in row and "테스트 3, 4" in row
        link, = re.findall(r'data-testid="followup-compare"[^>]*href="([^"]+)"', row)
        assert link == f"{route}/{retry}/compare/{sid}"
        diff = teacher.request(link).decode()
        assert f'id="compare-head" tabindex="-1">{key} · ' in diff
        assert all(f"<strong>{mark}</strong>" in diff for mark in ("60 / 100", "100 / 100", "+40"))
        assert re.search(r'class="diff-added">[^<]*extra_minutes % 10', diff)
        assert _PRIVATE not in diff
    return path


def _followup_wave(demo, teacher, web, trial, admin, source, pins, seats, records, stamps, message):
    students = list(pins)
    old = dict(zip(students, (r[0] for r in records), strict=True))
    _followup_page(teacher, trial, {}, "unconfirmed")
    _followup_page(teacher, trial, {key: (sid, stamps[key], None) for key, sid in old.items()}, "waiting")
    solution = (source / "src/autograde/workshops/python_bicycle/instructor/solution.py").read_bytes()
    _stage("retry")
    retries = _submit_group(admin, trial, students, seats, solution, prior=old)
    current = dict(zip(students, (r[0] for r in retries), strict=True))
    assert not set(current.values()).intersection(old.values())
    _stage("comparison")
    path = _followup_page(teacher, trial, {key: (old[key], stamps[key], current[key]) for key in students},
                          "improved")
    _followup_page(teacher, trial, {}, "waiting")
    _followup_page(teacher, trial, {}, "review")
    dashboard = teacher.request(f"/instructor/api/v1/courses/{trial.course}/results?" +
                                urlencode(dict(assignment_id=trial.assignment, page_size=100)))
    assert _PRIVATE not in json.dumps(dashboard)
    rows = {r["student_key"]: r for r in dashboard["rows"]}
    _stage("access")
    for key, seat, first, retry in zip(students, seats, records, retries, strict=True):
        row = rows[key]
        assert (row["submission_id"], row["score"], row["previous_best"]["submission_id"],
                row["previous_best"]["score"]) == (current[key], 100, old[key], 60)
        assert "instructor_guidance" not in row
        note = _guidance_detail(seat, trial, key, first)
        assert note["message"] == message and note["acknowledged_at"] == stamps[key]
        assert _guidance_detail(seat, trial, key, retry) is None
        # A student's own session cannot open the instructor-only cohort, even
        # if that student is one of the recipients. Do not replace their cookie.
        viewer = demo["Browser"](web)
        viewer.cookie = seat.portal.cookie
        # Personal instructor accounts send a browser to sign-in. Inspect
        # the un-followed redirect too, not only the eventual login page.
        target = urlsplit(web.public_base_url)
        assert target.scheme == "https" and target.hostname == LOOPBACK
        conn = HTTPSConnection(LOOPBACK, target.port, timeout=15, context=web.demo_tls_context)
        try:
            conn.request("GET", path, headers={"Cookie": viewer.cookie})
            response = conn.getresponse()
            assert response.status == 303 and response.getheader("Location") == "/instructor/login"
            # The portal encodes a 303 with no payload as the empty JSON object.
            assert response.read(1024) in (b"", b"{}")
        finally:
            conn.close()
        forbidden = viewer.request(f"/instructor/api/v1/courses/{trial.course}/results", expected=(401,))
        assert "rows" not in forbidden and _PRIVATE not in json.dumps(forbidden)
        login = viewer.request("/instructor/login")
        assert "교수자 로그인".encode() in login and b"followup-row" not in login
        assert _PRIVATE.encode() not in login and all(sid.encode() not in login for sid in old.values())
    print("HTTPS · 20 retries, confirmed feedback on the original, +40 and code comparisons, private list",
          flush=True)
    return dict(followup_retries=N, followup_improved=N, followup_compared=N,
                followup_confirmed=N, followup_private_denials=N)


def _exercise(demo, teacher, web, api, admin, trial, source):
    assert teacher.server is web and admin.grading_runtime == "docker"
    assert all(re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", s.public_base_url) for s in (web, api))
    capabilities = teacher.request("/instructor/api/v1/bootstrap")["capabilities"]
    assert "results.guidance.batch" in capabilities
    followup = os.environ.get("AUTOGRADE_CHECK_FOLLOWUP") == "1"
    if followup:
        assert "results.guidance.followup" in capabilities
    _stage("enroll")
    pins = _roster(N, trial.pin)
    _enroll(demo, teacher, web, trial.course, pins)
    _grant(demo, teacher, f"/courses/{trial.course}/instructor/assignments/{trial.assignment}", "web-submission")
    seats, _ = _setup_seats(lambda *args: _connect(demo, *args), web, api,
                            trial.course, trial.assignment, pins, True)
    print("Batch feedback · 20 synthetic seats ready", flush=True)
    partial = (source / "src/autograde/workshops/python_bicycle/instructor/partial.py").read_bytes()
    _stage("first")
    records = _submit_group(admin, trial, pins, seats, partial)
    receipts = dict(zip(pins, (r[0] for r in records), strict=True))
    read = _dashboard(teacher, trial, receipts)
    initial = read(case_filter=CASE)
    assert initial["total"] == N and all("instructor_guidance" not in row for row in initial["rows"])
    assert next(row for row in initial["case_insights"]["cases"] if row["index"] == 3)["failed"] == N
    _stage("send")
    message = _publish(demo, teacher, trial, receipts, read)
    if followup:
        _followup_page(teacher, trial, {key: (sid, None, None) for key, sid in receipts.items()}, "unconfirmed")
    published = read(case_filter=CASE)
    assert published["version"] == initial["version"]
    assert published["guidance_version"] != initial.get("guidance_version")

    # Each student tests the next student's receipt, wrapping at the last seat.
    # Test every foreign acknowledgment before owners respond, so a leaked
    # write cannot hide behind an already-confirmed receipt.
    def deny(seat, other):
        path = f"/student/api/course/{trial.course}/submissions/{other[0]}"
        denied = seat.portal.request(path, expected=(404,))
        assert denied["error"]["code"] == "result_not_available" and "result" not in denied
        assert _PRIVATE not in json.dumps(denied)
        _acknowledge(seat, trial.course, other[0], 1, 404)

    def confirm(student, seat, record):
        sid = record[0]
        note = _guidance_detail(seat, trial, student, record)
        assert note["message"] == message and note["acknowledged_at"] is None
        assert note["revision"] == note["version"] == 1
        # The signed-in student overview must not expose message text or any
        # other recipient's receipt, even when every recipient got the same hint.
        overview = seat.portal.request(seat.scope)["result"]["overview"]
        assert _PRIVATE not in json.dumps(overview)
        assert all(not (set(receipts.values()) - {sid}).intersection(row["submission_id"] for row in overview[key])
                   for key in ("history", "latest"))
        reply = _acknowledge(seat, trial.course, sid, 1)
        stamp = reply["instructor_guidance"]["acknowledged_at"]
        assert _timestamp(stamp) >= _timestamp(note["updated_at"])
        assert reply == dict(student_key=student, course_key=trial.course, assignment_id=trial.assignment,
                             submission_id=sid, instructor_guidance=dict(note, acknowledged_at=stamp))
        return stamp

    with ThreadPoolExecutor(max_workers=N) as pool:
        _stage("acknowledge")
        list(pool.map(deny, seats, records[1:] + records[:1]))
        assert read(status="guidance_pending")["total"] == N
        stamps = dict(zip(pins, pool.map(confirm, pins, seats, records), strict=True))
        assert read(status="guidance_pending")["total"] == 0
        checked = read(case_filter=CASE)
        assert checked["version"] == initial["version"]
        assert checked["guidance_version"] != published["guidance_version"]
        assert {row["student_key"]: row["instructor_guidance"]["acknowledged_at"]
                for row in checked["rows"]} == stamps
        more = _followup_wave(demo, teacher, web, trial, admin, source, pins, seats, records, stamps,
                              message) if followup else {}
        _stage("logout")
        list(pool.map(_logout_portal, seats))
    return dict(students=N, same_case_failures=N, publications=1, recipients=N, acknowledgements=N,
                foreign_reads_denied=N, foreign_acknowledgements_denied=N, duplicate_denied=1,
                latest_scores_unchanged=N, pending_after=0, verified_logouts=N, **more)


@contextmanager
def _installed(archive, pin, image, workers):
    """Install only the independently supplied archive. Never target a live school."""
    import test_python_institution_install as suite
    from recovered_python_class import _teacher
    from test_institution_outage import _check, _loopback

    if sys.platform not in {"darwin", "linux"} or os.geteuid() == 0 or sys.version_info < (3, 12):
        raise pytest.UsageError("Use a non-root macOS or Linux rehearsal host with Python 3.12+")
    # The packaged checker owns this entire private tree. Leave it and its
    # control socket available to the parent if pytest is interrupted.
    if (os.environ.get("AUTOGRADE_BATCH_STAGE") == str(archive.parent)
            and archive.name == "kit.tar.gz" and archive.parent.parent == Path("/tmp").resolve()
            and archive.parent.name.startswith("ag-feedback-") and archive.parent == archive.parent.resolve()):
        work = archive.parent / "ag-setup-batch"
        work.mkdir(mode=0o700)
        install = nullcontext(work)
    else:
        install = tempfile.TemporaryDirectory(prefix="ag-setup-", dir="/tmp")
    with install as tmp:
        stage = Path(tmp).resolve()
        source = suite._extract_release(archive, pin, stage / "kit")
        if not (source / "src/autograde/instructor_batch_guidance.py").is_file():
            raise pytest.UsageError("The supplied release predates case-based feedback")
        metadata = json.loads((source.parent / "RELEASE.json").read_bytes())
        edition = "google" if metadata.get("google_client_available") is True else "standard"
        root, profile = stage / "server", stage / "local.json"
        tls, ports = _certificate(stage), _ports(2)
        web, api = (SimpleNamespace(public_base_url=f"https://{LOOPBACK}:{p}", demo_tls_context=tls) for p in ports)
        host = "macos" if sys.platform == "darwin" else "ubuntu"
        values = json.loads((source / f"config/deployment/institution-{host}.example.json").read_bytes())
        assert values["http_server"] == "uvicorn-asgi"
        values.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                      runner_image=image, web_url=web.public_base_url, api_url=api.public_base_url,
                      allowed_cidrs=["127.0.0.1/32"], worker_count=workers)
        profile.write_text(json.dumps(values))
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV", "PIP_"))
               or k in {"PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_CERT", "PIP_CLIENT_CERT"}}
        env.update(NEXT_TELEMETRY_DISABLED="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
                   PIP_CONFIG_FILE=os.devnull, SSL_CERT_FILE=str(stage / "ca.pem"))
        try:
            runpy.run_path(str(ROOT / "scripts/feedback_check.py"))["_wheelhouse"](env)
        except (OSError, ValueError) as exc:
            raise pytest.UsageError("Use a single absolute local wheelhouse directory or file URI") from exc

        def command(action, *args):
            return [sys.executable, "-B", source / "scripts/deploy/deploy.py", action, "--profile", profile, *args]

        def run(action):
            data = subprocess.check_output(command(action), cwd=source, env=env, timeout=550)
            return json.loads(data.decode().strip().splitlines()[-1])["result"]

        print("Batch feedback · installing", edition, flush=True)
        assert run("install")["status"] == "installed"
        manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
        release = values["installation_id"] + "-" + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
        suite._check_release(root, source, release, env)
        password = secrets.token_urlsafe(28)
        suite._init_account(command("init-admin", "--username", "owner", "--name", "시험 관리자"), env, password)
        conf = _loopback(root, ports)
        marker = stage / ".stop-required"
        marker.touch(exist_ok=False)
        try:
            assert all(run("start")["checks"].values())
            with suite._proxy(root, conf, env, web):
                _check(run)
                suite._installed_workers(root, web, api, workers)
                trial = suite._course(source, root, env, web, api, password, image)
                admin = suite._assignment_admin(root, image)
                _guard(web, api, admin.paths.root, N)
                demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
                teacher, _ = _teacher(demo, trial, web)
                yield (demo, teacher, web, api, admin, trial, source), edition
        finally:
            assert run("stop")["portal_shutdown"] == "clean"
            marker.unlink()


def test_python_batch_capacity(request, isolated_image, tmp_path):
    option = request.config.getoption
    archive, pin = option("--candidate-archive"), option("--candidate-sha256")
    if not __debug__ or option("--isolated-grading-runtime") != "docker":
        pytest.skip("The feedback rehearsal requires Docker and enabled assertions")
    if archive or pin or option("--rehearse-institution-install"):
        if not (archive and pin and option("--rehearse-institution-install")):
            raise pytest.UsageError("Use --rehearse-institution-install and both --candidate-archive and --candidate-sha256")
        with _installed(Path(archive), pin, isolated_image, option("--classroom-workers")) as (context, edition):
            report = dict(_exercise(*context), target=edition, kit_sha256=pin.lower())
    else:
        demo, _, session, teacher, base = request.getfixturevalue("classroom_tls")
        web, api, course, _, pins, admin, _ = session
        assert admin.paths.root.parent.name.startswith("autograde-python-demo-")
        assignment = demo["publish"](teacher, base, course, admin)
        trial = SimpleNamespace(course=course, assignment=assignment, pin=pins["990001"])
        report = dict(_exercise(demo, teacher, web, api, admin, trial, ROOT), target="checkout")
    metrics = json.dumps(report, sort_keys=True, allow_nan=False)
    (tmp_path / "batch-capacity.json").write_text(metrics + "\n", encoding="utf-8")
    print("WEB_BATCH_GUIDANCE_METRICS", metrics, flush=True)
