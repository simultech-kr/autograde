"""Read-only inspection with a disposable installation marker, no listeners or orders."""
from copy import deepcopy
from hashlib import sha256
from http.client import HTTPMessage
from io import BytesIO
import json
import os
from pathlib import Path
import signal
import sys
from types import SimpleNamespace

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("POSIX institution checks only", allow_module_level=True)

from scripts.inspection import cli, routes

EDITION = "standard"
TICKET = "ab" * 16
FILES = {"report.json", "review.json", "installed.cdx.json"}
PUBLIC = "https://school.invalid"
API = "https://ide.invalid:20000"
SENSITIVE = "private-marker"


def package(name, status="present"):
    return dict(name=name, version="1", status=status, path="node_modules/" + name, license="MIT",
                ecosystem="npm", dev=False, optional=status == "optional_absent",
                first_party=False, manifest_sha256="3" * 64)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "institution"
    root.mkdir(mode=0o700)
    original = root.stat()
    profile = dict(schema="autograde.deployment.v1", deployment="institution", installation_id=SENSITIVE,
                   install_dir=str(root), platform="ubuntu", http_server="uvicorn-asgi",
                   instructor_assignment_languages="python", api_url=API, web_url=PUBLIC,
                   tls_certificate="/etc/example.crt", tls_key="/etc/example.key",
                   allowed_cidrs=["192.0.2.0/24"], runner_image="example/grader@sha256:" + "a" * 64)
    spec = dict(edition=EDITION, target="ubuntu-arm64", installer="1" * 64, reference="2" * 64,
                python={}, npm={"node_modules/client-only": ["unused", False]})
    records = [dict(package("school-autograde"), ecosystem="python", first_party=True),
               dict(package("pip", "tool"), ecosystem="python"), package("client-only"),
               package("other-machine", "optional_absent")]
    flags = {side: {name: True for name in routes.PATHS} for side in ("internal", "https")}
    rounds = {phase: dict(health="ok", student="ok", instructor="ok") for phase in ("before", "https", "after")}
    state = SimpleNamespace(root=root, profile=profile, records=records, spec=spec, flags=flags,
                            live=dict(rounds=rounds, ok=True, code="ok"), calls=[], timers=[], stage="verified",
                            hook=lambda action: None, marker=b"installation")

    def event(name):
        state.calls.append(name)
        state.hook(name)

    def metadata(fd):
        assert os.fstat(fd).st_uid == os.getuid()
        return state.marker, cli.encode(profile)

    def installed(path, edition):
        assert path == root and edition == EDITION
        event("installation")
        return state.stage

    def read(fd, path, limit):
        assert os.path.samestat(os.fstat(fd), original) and limit == 2 << 20
        if path.endswith("missing.css"):
            raise FileNotFoundError
        assert path == "source/web/.next/static/site.js"
        return b"static content"

    site = state.site = SimpleNamespace(RELEASE="3405e7cc80d5", _metadata=metadata, _object=json.loads, _inspect=installed,
                                       _read=read, MANIFESTS={"standard": "", "google": ""},
                                       ROUTES=("api", "api_route", "web", "student_bootstrap", "instructor_login",
                                               "next", "instructor_portal", "student_portal"))

    def inspect(path, current, profiles):
        assert path == root and current is site and profiles == {"standard-ubuntu-arm64": spec}
        event("packages")
        return deepcopy(state.records), deepcopy(state.spec)

    def probe(validated):
        assert validated["api_url"] == API and validated["web_url"] == PUBLIC
        event("probe")
        return state.flags

    def portal(local, public, *, installed_digest):
        assert local == "http://127.0.0.1:18082" and public == PUBLIC
        assert installed_digest("/app/_next/static/site.js") == sha256(b"static content").hexdigest()
        assert installed_digest("/app/_next/static/missing.css") is None
        with pytest.raises(ValueError):
            installed_digest("/student")
        event("portal")
        return state.live

    def check(online=True):
        previous = signal.getsignal(signal.SIGALRM)
        result, files = cli.check(root, site, {"standard-ubuntu-arm64": spec}, EDITION, online, TICKET)
        assert signal.getsignal(signal.SIGALRM) == previous and state.timers[-1] == 0
        assert result["ticket"] == TICKET and result["production_approved"] is False
        assert files["report.json"] == cli.encode(result) and result["schema"] == "autograde.inspection.v1"
        for secret in (str(root), SENSITIVE, PUBLIC, API, "192.0.2.0", "/etc/example", "autograde_instructor_entry"):
            assert secret.encode() not in b"".join(files.values())
        return result, files

    state.check = check
    monkeypatch.setattr(cli.signal, "alarm", state.timers.append)
    monkeypatch.setattr(cli.packages, "inspect", inspect)
    monkeypatch.setattr(cli.engine, "inspect_portal", portal)
    monkeypatch.setattr(cli, "probe", probe)
    return state


@pytest.mark.parametrize("online", [True, False])
def test_local_success_does_not_claim_or_attempt_online_checks(lab, online):
    row, files = lab.check(online)
    assert row["ok"] and row["installation"] == row["packages"] == "verified"
    assert (row["present"], row["tools"], row["optional"], row["notices"]) == (2, 1, 1, 1)
    assert set(files) == FILES and json.loads(files["review.json"])["code"] == "ok"
    assert json.loads(files["installed.cdx.json"])["specVersion"] == "1.6"
    if online:
        assert lab.calls == ["installation", "packages", "probe", "portal", "packages"]
        assert lab.timers == [180, 90, 180, 0]
        assert row["scope"] == "live" and row["portal"] == "ok" and row["routes"] == "passed"
        assert row["internal"] == row["https"] == []
    else:
        assert lab.calls == ["installation", "packages"]
        assert row["scope"] == "local" and row["routes"] == row["portal"] == "not_checked"
        assert row["internal"] is row["https"] is None and row["rounds"] == {}


@pytest.mark.parametrize("phase", ["installation", "packages", "probe", "recheck"])
@pytest.mark.parametrize("what", ["metadata", "directory"])
def test_changed_installation_discards_earlier_package_files(lab, phase, what):
    def change(action):
        if phase != ("recheck" if action == "packages" and lab.calls.count(action) == 2 else action):
            return
        if what == "metadata":
            lab.marker = b"other metadata"
        else:
            lab.root.rename(lab.root.with_name("prior-installation"))
            lab.root.mkdir(mode=0o700)
    lab.hook = change
    row, files = lab.check()
    assert row["installation"] == "changed" and not row["ok"] and set(files) == {"report.json"}
    assert row["packages"] == row["routes"] == "not_checked"
    if phase in ("installation", "packages"):
        assert "probe" not in lab.calls


@pytest.mark.parametrize("change", ["records", "edition", "failure"])
def test_recheck_after_failed_live_response_must_match(lab, change):
    lab.flags["https"]["api"] = False

    def edit(action):
        if action == "portal":
            if change == "records":
                lab.records[2]["version"] = "other"
            elif change == "edition":
                lab.spec["edition"] = "google"
        if change == "failure" and lab.calls.count("packages") == 2:
            raise cli.packages.Stopped("web")
    lab.hook = edit
    row, files = lab.check()
    assert not row["ok"] and row["installation"] == "changed" and set(files) == {"report.json"}


@pytest.mark.parametrize("stage", ["path", "state", "release", "edition", "source", "python", "web"])
def test_unverified_installation_never_runs_packages_or_network(lab, stage):
    lab.stage = stage
    row, files = lab.check()
    assert not row["ok"] and row["installation"] == stage and row["routes"] == "not_checked"
    assert lab.calls == ["installation"] and set(files) == {"report.json"}


def test_not_private_directory_and_locked_installation_skip_reads(lab):
    import fcntl

    lab.root.chmod(0o755)
    assert lab.check()[0]["installation"] == "path"
    lab.root.chmod(0o700)
    fd = os.open(lab.root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert lab.check()[0]["installation"] == "state"
    finally:
        os.close(fd)
    assert not lab.calls


def test_difference_only_releases_review_and_skips_network(lab):
    lab.records[2]["status"] = "mismatch"
    row, files = lab.check()
    assert not row["ok"] and row["packages"] == "difference" and row["routes"] == "not_checked"
    assert set(files) == {"review.json", "report.json"} and json.loads(files["review.json"])["code"] == "difference"
    assert lab.calls == ["installation", "packages"]


@pytest.mark.parametrize("phase,exc,field,expected", [
    ("installation", cli.Deadline(), "installation", "timeout"),
    ("installation", OSError(SENSITIVE), "installation", "state"),
    ("packages", cli.Deadline(), "installation", "timeout"),
    ("packages", cli.packages.Stopped("target"), "packages", "target"),
    ("packages", cli.packages.Stopped("python"), "packages", "python"),
    ("packages", cli.packages.Stopped("size"), "packages", "size"),
    ("probe", cli.Deadline(), "portal", "timeout"),
    ("portal", OSError(SENSITIVE), "portal", "error"),
])
def test_errors_do_not_publish_exception_or_incomplete_inventory(lab, phase, exc, field, expected):
    def interrupt(action):
        if action == phase:
            raise exc
    lab.hook = interrupt
    row, files = lab.check()
    assert not row["ok"] and row[field] == expected and row["routes"] == "not_checked"
    if field == "portal":
        assert set(files) == FILES and lab.calls.count("packages") == 2
    else:
        assert set(files) == {"report.json"} and "probe" not in lab.calls


@pytest.mark.parametrize("changes", [{"install_dir": "/elsewhere"}, {"api_url": PUBLIC}, {"web_url": "http://school.invalid"}])
def test_address_rejected_before_requests(lab, changes):
    lab.profile.update(changes)
    row, files = lab.check()
    assert not row["ok"] and row["portal"] == "address" and row["routes"] == "not_checked"
    assert "probe" not in lab.calls and set(files) == FILES


@pytest.mark.parametrize("scope", ["internal", "https"])
@pytest.mark.parametrize("name", routes.PATHS)
def test_working_portal_does_not_mask_api_or_login_failure(lab, scope, name):
    lab.flags[scope][name] = False
    row, _ = lab.check()
    assert not row["ok"] and row["routes"] == "failed" and row["portal"] == "ok" and row[scope] == [name]


@pytest.mark.parametrize("phase,name,reason,code,scope,failed", [
    ("https", "student", "js_http_404", "https", "https", "student_portal"),
    ("after", "instructor", "css_mismatch", "unstable", "internal", "instructor_portal"),
    ("before", "health", "health_response", "unstable", "internal", "next"),
    ("both", "health", "connection", "internal", "internal", "next"),
])
def test_failed_portal_round_prevents_pass_even_if_api_is_ready(lab, phase, name, reason, code, scope, failed):
    lab.live.update(ok=False, code=code)
    for when in (("before", "after") if phase == "both" else (phase,)):
        lab.live["rounds"][when][name] = reason
    row, _ = lab.check()
    assert row["portal"] == code and not row["ok"] and row["routes"] == "failed" and row[scope] == [failed]


@pytest.mark.parametrize("change", [
    lambda f, r: f.update(proxy={}),
    lambda f, r: f["https"].update(next=True),
    lambda f, r: f["internal"].update(web=1),
    lambda f, r: f["https"].pop("api_route"),
    lambda f, r: r.update(url=PUBLIC),
    lambda f, r: r.update(ok=False),
    lambda f, r: r.update(ok=1),
    lambda f, r: r.update(code="https", ok=False),
    lambda f, r: r["rounds"].update(debug={"address": API}),
    lambda f, r: r["rounds"].pop("after"),
    lambda f, r: r["rounds"]["before"].update(instructor=PUBLIC),
    lambda f, r: r["rounds"]["https"].update(message=SENSITIVE),
    lambda f, r: r["rounds"]["https"].update(health="http_503"),
    lambda f, r: r["rounds"]["after"].update(student="http_999"),
])
def test_invalid_contract_never_leaks_data_or_claims_success(lab, change):
    change(lab.flags, lab.live)
    row, _ = lab.check()
    assert not row["ok"] and row["portal"] == "error" and not row["rounds"] and row["routes"] == "not_checked"


def test_live_anonymous_contract_matches_server_rendering(lab, monkeypatch):
    from autograde.instructor_account_web import login_page
    from autograde.platform_state import PlatformAccessDenied
    from autograde.student_membership_api import bootstrap
    from autograde.student_registration_web import StudentMembership

    portal = SimpleNamespace(web_url=PUBLIC, api_url=API, secret=b"test" * 8)

    class Anonymous(StudentMembership):
        def __init__(self):
            self.portal = portal

        def session(self, cookies):
            assert cookies == {}
            raise PlatformAccessDenied()

    login = login_page(portal)
    entry = bootstrap(Anonymous(), {})
    assert login.status == entry.status == 200 and 8192 < len(login.body.encode()) <= routes.LIMIT
    replies = {"/instructor/login": (login.body.encode(), login.headers["Set-Cookie"], login.headers["Content-Type"]),
               "/student/api/bootstrap": (cli.encode(entry.body), entry.headers["Set-Cookie"][0], entry.headers["Content-Type"]),
               "/readyz": (b'{"status":"ready"}', None, "application/json"),
               "/v1/healthz": (b'{"status":"ok","service":"autograde-ide-api","contract_version":"1"}', None, "application/json")}

    class Connection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, method, path, *, headers):
            assert method == "GET" and not {"Cookie", "Authorization"}.intersection(headers)
            self.path = path

        def getresponse(self):
            raw, cookie, mime = replies[self.path]
            headers = HTTPMessage()
            headers["Content-Type"] = mime
            headers["Cache-Control"] = "no-store"
            if cookie:
                headers["Set-Cookie"] = cookie
            return SimpleNamespace(status=200, headers=headers, read=BytesIO(raw).read)

        def close(self):
            pass

    monkeypatch.setattr(routes.http.client, "HTTPConnection", Connection)
    monkeypatch.setattr(routes.http.client, "HTTPSConnection", Connection)
    monkeypatch.setattr(cli, "probe", routes.probe)
    row, files = lab.check()
    assert row["ok"] and row["routes"] == "passed"
    assert entry.body["result"]["csrf"].encode() not in files["report.json"]
    assert login.headers["Set-Cookie"].encode() not in files["report.json"]


def test_save_publishes_private_roundtrip_and_never_replaces_a_folder(lab):
    base = lab.root.parent
    tool = base / "tools" / "Inspect.pyz"
    tool.parent.mkdir()
    output = base / "점검 결과"
    _, files = lab.check(online=False)
    cli.save(output, lab.root, tool, files)
    assert output.stat().st_mode & 0o777 == 0o700
    assert {p.name: p.read_bytes() for p in output.iterdir()} == files
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in output.iterdir())
    empty = base / "empty"
    empty.mkdir()
    for invalid in (output, empty, tool.parent / "another", lab.root / "export"):
        with pytest.raises(ValueError):
            cli.save(invalid, lab.root, tool, {"report.json": b"different"})
    assert not list(empty.iterdir()) and {p.name: p.read_bytes() for p in output.iterdir()} == files
    assert not list(base.glob(".inspection-*"))


def test_save_fails_closed_if_empty_target_appears_at_publication(lab, monkeypatch):
    destination = lab.root.parent / "report"
    old = cli.validate_destination
    attempts = []

    def reserve(path, root, tool):
        old(path, root, tool)
        attempts.append(path)
        if len(attempts) == 2:
            path.mkdir()
    monkeypatch.setattr(cli, "validate_destination", reserve)
    with pytest.raises(OSError):
        cli.save(destination, lab.root, Path(__file__), {"report.json": b"new"})
    assert destination.is_dir() and not list(destination.iterdir())
    assert not list(destination.parent.glob(".inspection-*"))


def test_unrecognized_output_name_never_leaves_partial_results(lab):
    target = lab.root.parent / "report"
    with pytest.raises(ValueError):
        cli.save(target, lab.root, Path(__file__), {"report.json": b"new", "other.txt": b"discard"})
    assert not target.exists() and not list(target.parent.glob(".inspection-*"))
