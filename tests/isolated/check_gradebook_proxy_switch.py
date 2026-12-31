"""Verify gradebook downloads and the .38/.39 draft POST on a disposable TLS listener.

PYTHONPATH=src python3.12 -B tests/isolated/check_gradebook_proxy_switch.py --kit NEW_KIT
For .38 also run with --previous 37 --edition google to exercise an unchanged proxy.
For .39 use --previous 38 with each server edition.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, closing, contextmanager
from hashlib import sha256
from http.client import HTTPSConnection
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import urlencode

from autograde.gradebook_excel import parse_workbook
from classroom_https import LOOPBACK, ROOT, RUNTIME_DIRECTORIES, _certificate, _ports, _stop, render_installation
from check_bicycle_proxy_switch import IMAGE, TEMPLATE, INCLUDE

sys.path.insert(0, str(ROOT / "tests/integration"))
try:
    from test_course_portal import cookie, portal
    from test_instructor_download_http import attach_admin
    from test_instructor_semester_web import ROOT as RESULTS, _find, _grade, _resubmit
    from test_instructor_submission_review import AUTH, submit
    from test_instructor_web import Forms
finally:
    sys.path.pop(0)

PRIOR = {
    (36, "standard"): "66ca31be089478b4b0a36db47f71b83ae8431fcd62f36918d2d779edc5a39ebf",
    (36, "google"): "7a22c9cc2fa82b675193226d376016119d4cb93ddac70496a270c1cb707ec7ed",
    (37, "standard"): "90d2eaee62b5d16bfa2c718f9be7925098ce629c8b743e6ef0668ab7f16e5052",
    (37, "google"): "4467c4bfaa496bfadb0a7807e5fc04bc0751131f573bafc4a9f983c06e51475d",
    (38, "standard"): "7a59266df7b382fcc8ab3f2aaa212283d19287d41134e0ea68e1e4f7061f2980",
    (38, "google"): "738e9b4c1be1a10bdfa66395988d34dc5278823c114b8bd96dd87b9e7bc2ea36",
}
SCRIPT = "f32340a91ae893123a170fea5a5fa972163185d3324098aed27da0c0b3b2ed14"
PUBLICATION_SCRIPT = "97d46a5aa8c1b1be243acfddfdc03d67e97f793a2584491ff3eb9a54a95ba931"
PERFORMANCE_SCRIPT = "dc7a75e0a685b451571993e1b4960fadc63d704adec11b9d71fea702336a9d93"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _web_only(content, upstream):
    # A misplaced API or Next.js route must not pass by reaching the same
    # synthetic instructor server. Disable those backends in this fixture.
    content, count = re.subn(r"proxy_pass http://127\.0\.0\.1:1808[02];", "return 502;", content)
    assert count and "127.0.0.1:18080" not in content and "127.0.0.1:18082" not in content
    return content.replace("127.0.0.1:18081", f"{LOOPBACK}:{upstream}")


@contextmanager
def listener(root, content, port, upstream, tls):
    content, users = re.subn(r"^user [^\n]+;\n", "", content, flags=re.M)
    content, count = re.subn(r"listen (\d+) ssl;", r"listen 127.0.0.1:\1 ssl;", content)
    assert users == 1 and count == 2
    assert all(x.startswith("127.0.0.1:") for x in re.findall(r"^\s*listen\s+([^;]+);", content, re.M))
    # A marker in the disposable long-timeout location distinguishes .36's
    # successful but short-timeout fallback from the intended .37 download.
    content, matched = re.subn(r"(?m)^(    location ~ .+semester-results/.+\{)$",
                               r"\1\n        add_header X-Test-Route semester always;", content)
    assert matched == 1
    path = root / "test.conf"
    path.write_text(_web_only(content, upstream))
    command = ["nginx", "-e", "stderr", "-p", str(root) + "/", "-c", path, "-g", "daemon off;"]
    subprocess.run(command + ["-t"], capture_output=True, check=True, timeout=10)
    proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            assert proc.poll() is None
            with closing(HTTPSConnection(LOOPBACK, port, context=tls, timeout=5)) as probe:
                try:
                    probe.connect()
                    break
                except ConnectionRefusedError:
                    sleep(.05)
        else:
            raise RuntimeError("Disposable Nginx failed to start")

        def get(url, auth=AUTH, *, form=None, session=None, origin=None):
            headers = {"Authorization": auth} if auth else {}
            if session:
                headers["Cookie"] = session
            if form is not None:
                headers.update({"Origin": origin, "Content-Type": "application/x-www-form-urlencoded"})
            with closing(HTTPSConnection(LOOPBACK, port, context=tls, timeout=10)) as conn:
                if form is not None:
                    conn.request("POST", url, headers=headers, body=urlencode(form))
                else:
                    conn.request("GET", url, headers=headers)
                res = conn.getresponse()
                return res.status, res.headers, res.read()
        yield get
    finally:
        _stop(proc)


def _workbook(get, expected, dedicated):
    status, headers, page = get(RESULTS + "?policy=best")
    assert status == 200 and "X-Test-Route" not in headers
    link = _find(page, RESULTS + "/gradebook.xlsx", scope="all", policy="best")
    status, headers, body = get(link)
    assert status == 200 and (headers.get("X-Test-Route") == "semester") is dedicated
    assert headers["Cache-Control"] == "no-store" and headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Content-Type"] == MIME and headers["Content-Disposition"].startswith("attachment;")
    rows = parse_workbook(body, "semester.xlsx")["rows"]
    assert [(r["student_key"], r["values"]["column_3"]) for r in rows] == [("0007", None), ("20260001", expected)]
    status, headers, _ = get(_find(page, RESULTS + "/grades.csv", scope="all"))
    assert status == 200 and headers["X-Test-Route"] == "semester"
    return link


def _publication(get, ui, token):
    def fields(page, action):
        form, = [form for form in Forms(page.decode()).forms if form["action"] == action]
        return form["fields"]

    def required(url, status_code, **params):
        status, headers, data = get(url, **params)
        assert status == status_code, (status, status_code)
        assert "X-Test-Route" not in headers and "Content-Disposition" not in headers
        assert headers["Referrer-Policy"] == "same-origin"
        return headers, data

    headers, page = required(RESULTS + "?policy=best", 200)
    create = RESULTS + "/gradebook"
    form = dict(fields(page, create), mode="total")
    session = cookie(headers)
    for auth in (None, "Bearer " + token):
        required(create, 401, auth=auth, session=session, form=form, origin=ui.web_url)
    required(create, 403, session=session, form=form, origin="https://other.invalid")
    required(create, 403, session=session, form=dict(form, csrf="bad"), origin=ui.web_url)
    assert ui.gradebook.list_for_instructor("come3105") == []
    headers, _ = required(create, 303, session=session, form=form, origin=ui.web_url)
    draft_path = headers["Location"]
    assert draft_path.startswith(RESULTS.rsplit("/", 1)[0] + "/gradebook/gbook_")
    draft = ui.gradebook.review("come3105", draft_path.rsplit("/", 1)[1])
    assert draft["status"] == "draft" and ui.gradebook.current_for_instructor("come3105") is None
    column, = draft["columns"]
    assert column["label"] == "실습 합계"
    key = column["key"]
    assert {row["student_key"]: row["values"][key] for row in draft["rows"]} == {"0007": None, "20260001": 9}
    _, page = required(draft_path, 200, session=session)
    preview = draft_path + "/preview"
    data = fields(page, preview) | {"column_" + key: "yes"}
    headers, _ = required(preview, 303, session=session, form=data, origin=ui.web_url)
    _, page = required(headers["Location"], 200, session=session)
    publish = draft_path + "/publish"
    data = dict(fields(page, publish), confirm="yes")
    required(publish, 303, session=session, form=data, origin=ui.web_url)
    assert ui.gradebook.current_for_instructor("come3105")["draft_id"] == draft["draft_id"]
    return dict(private_draft=303, preview=303, published=303, student=401,
                unauthenticated=401, wrong_origin=403, invalid_csrf=403)


def check(kit, previous=36, edition="standard"):
    script = sha256((kit / "proxy-review.py").read_bytes()).hexdigest()
    supported = {SCRIPT: {(36, "standard")}, PUBLICATION_SCRIPT: {(v, ed) for v, ed in PRIOR if v <= 37},
                 PERFORMANCE_SCRIPT: {(38, "standard"), (38, "google")}}
    assert (previous, edition) in supported[script]
    source = ROOT.parent / f"output/Autograde-Python-Institution-R10.49.{previous}/server"
    archive = (source / f"{edition}.tar.gz").read_bytes()
    assert sha256(archive).hexdigest() == PRIOR[previous, edition]
    with ExitStack() as stack:
        temp = Path(stack.enter_context(TemporaryDirectory(prefix="gradebook-proxy-"))).resolve()
        root = temp / "institution"
        for directory in (*RUNTIME_DIRECTORIES, "config"):
            (root / directory).mkdir(mode=0o700, parents=True, exist_ok=True)
        with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as tar:
            prefix = "Autograde-Institution-Python/source/"
            profile = json.load(tar.extractfile(prefix + "config/deployment/institution-macos.example.json"))
            for name in (TEMPLATE, INCLUDE):
                dest = temp / "prior" / name
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(tar.extractfile(prefix + name).read())
        tls = _certificate(temp)
        web, api = _ports(2)
        profile.update(install_dir=str(root), web_url=f"https://127.0.0.1:{web}",
                       google_client_enabled=edition == "google",
                       api_url=f"https://127.0.0.1:{api}", allowed_cidrs=["127.0.0.1/32"],
                       tls_certificate=str(temp / "leaf.pem"), tls_key=str(temp / "leaf.key"), runner_image=IMAGE)
        (root / "deployment.json").write_text(json.dumps(profile))
        installed = render_installation(profile, temp / "prior", root)
        for name in ("config/nginx.conf", "config/nginx-next.locations.conf"):
            (root / name).write_text(installed[name])
        candidate = temp / "candidate.conf"
        before = installed["config/nginx.conf"]
        command = [sys.executable, "-ISB", kit / "proxy-review.py", "--root", root]
        if previous == 36:
            command.extend(["--candidate", candidate])
        reply = json.loads(subprocess.check_output(command, timeout=10))
        assert reply["ok"]
        result = reply["result"]
        if previous == 36:
            assert result["status"] == "review-needed" and result["changes"] == ["gradebook-xlsx"]
            after = candidate.read_text()
            assert after.replace(r"|gradebook\.xlsx", "") == before
        else:
            assert result["status"] == "separate-ready" and not result["changes"]
            assert not result["candidate_written"] and not candidate.exists()
            after = before
        assert after == render_installation(profile, kit / "proxy", root)["config/nginx.conf"]
        room = next(stack.enter_context(closing(portal.__wrapped__(temp, None))))
        ui, admin = attach_admin(room, temp)
        ui.students.add_student("come3105", student_key="0007", password="123456")
        older, token, _ = submit(room, temp, {"main.py": b"print(9)"})
        _grade(admin.state, older, 9, publish=False)
        _grade(admin.state, _resubmit(room, temp, token, 2), 6)
        ui.web_url = room[3].web_url = room[0].public_base_url = profile["web_url"]
        upstream = room[0].server_address[1]
        include = root / "config/nginx-next.locations.conf"
        include.write_text(_web_only(include.read_text(), upstream))
        if previous == 36:
            with listener(root, before, web, upstream, tls) as get:
                _workbook(get, 6, dedicated=False)
        with listener(root, after, web, upstream, tls) as get:
            link = _workbook(get, 6, dedicated=True)
            for auth in (None, f"Bearer {token}"):
                status, headers, body = get(link, auth)
                assert status == 401 and "Content-Disposition" not in headers and not body.startswith(b"PK")
            admin.state.publish_bundle_result(older)
            status, headers, body = get(link)
            assert status == 409 and "Content-Disposition" not in headers and not body.startswith(b"PK")
            _workbook(get, 9, dedicated=True)
            extra = {}
            if script in (PUBLICATION_SCRIPT, PERFORMANCE_SCRIPT):
                assert result["semester_post_route"] == "web-default" and result["profile_edition"] == edition
                status, _, unavailable = get("/app", auth=None)
                assert status == 503 and "새 화면에 연결할 수 없습니다".encode() in unavailable
                extra = dict(publication=_publication(get, ui, token), previous=previous, edition=edition,
                             only_web_upstream=True,
                             config_change=result["changes"], route=result["semester_post_route"])
        assert (root / "config/nginx.conf").read_text() == before
        return dict(synthetic=True, initial_route="fallback" if previous == 36 else "semester",
                    candidate_route="semester", **extra,
                    previous_best=6, settled_best=9, stale=409, unauthenticated=401, student=401,
                    csv_route_preserved=True, tls_verified=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--previous", choices=(36, 37, 38), type=int, default=36)
    parser.add_argument("--edition", choices=("standard", "google"), default="standard")
    if not __debug__ or os.geteuid() == 0:
        parser.error("Run as an unprivileged user with assertions enabled")
    args = parser.parse_args()
    print(json.dumps(check(args.kit.resolve(strict=True), args.previous, args.edition)))
