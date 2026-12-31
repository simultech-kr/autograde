"""Use the actual inspector and portal checks on synthetic replies; no services or sockets."""
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Installation commands require POSIX", allow_module_level=True)

from scripts.classroom_accept import server
from scripts.inspection import routes
from scripts import inspection

ROOT = Path(__file__).resolve().parents[2]
TARGET = "ubuntu-amd64"
TICKET = "ab" * 16
TOOL = "Lab.pyz"
WEB = "https://class.invalid:20010"
API = "https://api.invalid:20000"
CLI = "scripts/inspection/cli.py"
ENGINE = "scripts/portal_health/engine.py"
JS = "/app/_next/static/chunks/lesson.js"
CSS = "/app/_next/static/css/common.css"


def module(name):
    mod = ModuleType("lab_" + Path(name).stem)
    exec(server.adapt(name, (ROOT / name).read_bytes()), vars(mod))
    return mod


@pytest.mark.parametrize("name", [CLI, ENGINE, "scripts/other.py"])
def test_adapter_requires_fixed_inspector(name):
    with pytest.raises(ValueError):
        server.adapt(name, (ROOT / ENGINE).read_bytes() + b"\n")


@pytest.fixture
def lab(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "server"
    root.mkdir(mode=0o700)
    tool = root.parent / "tools" / TOOL
    tool.parent.mkdir()
    tool.touch()
    profile = dict(schema="autograde.deployment.v1", deployment="institution", installation_id="private",
                   install_dir=str(root), platform="ubuntu", http_server="uvicorn-asgi",
                   instructor_assignment_languages="python", api_url=API, web_url=WEB,
                   tls_certificate="/etc/secret.crt", tls_key="/etc/secret.key",
                   allowed_cidrs=["192.0.2.0/24"], runner_image="example/grader@sha256:" + "a" * 64)
    cli = module(CLI)
    cli.engine = engine = module(ENGINE)
    monkeypatch.setattr(inspection, "cli", cli, raising=False)
    state = SimpleNamespace(root=root, tool=tool, output=root.parent / "결과", cli=cli,
                            edition="standard", requests=[], inventory=0, data=b"original",
                            outcome="ok", target=TARGET, issue=None, profile=profile, files={
                                JS: b"export default 2;", CSS: b"body{}"})
    site = SimpleNamespace(RELEASE=server.RELEASE, _metadata=lambda fd: (state.data, cli.encode(profile)),
                           _object=json.loads, _inspect=lambda path, edition: "verified",
                           ROUTES=tuple(routes.PATHS) + tuple(cli.PORTALS))
    state.site = site

    def read(fd, name, limit):
        assert os.path.samestat(os.fstat(fd), root.lstat())
        assert name.startswith("source/web/.next/static/") and limit == 2 << 20
        key = "/app/_next/static/" + name.removeprefix("source/web/.next/static/")
        return b"other bytes" if state.issue == "installed" else state.files[key]

    site._read = read

    def inspect(path, current, profiles):
        state.inventory += 1
        if state.issue == "changed" and state.inventory == 2:
            state.data = b"new"
        return [], dict(target=state.target, edition=state.edition)

    monkeypatch.setattr(cli.packages, "target", lambda system: TARGET)
    monkeypatch.setattr(cli.packages, "inspect", inspect)
    monkeypatch.setattr(cli.packages, "summary", lambda *args: dict(code=state.outcome, components=[]))
    monkeypatch.setattr(cli.packages, "inventory", lambda *args: {})
    cli.probe = lambda p: {side: {name: not (state.issue == "api" and side == "https" and name == "api")
                                  for name in routes.PATHS} for side in ("https", "internal")}

    def get(origin, path, limit, context):
        state.requests.append((origin.scheme, path))
        if origin.scheme == "https":
            assert context.check_hostname and origin.hostname == "class.invalid"
        if path == "/app/healthz":
            return "ok", "application/json", cli.encode(
                dict(ok=True, service="autograde-instructor-web", contract_version="1"))
        if path in ("/app", "/app/student"):
            if path == "/app/student" and state.issue == "redirect" and context is not None:
                return "http_302", None, None
            title = "교수자 포털" if path == "/app" else "학생 포털"
            body = (f'<title>{title} | Autograde</title><script src="{JS}"></script>'
                    f'<link rel="stylesheet" href="{CSS}">')
            return "ok", "text/html", body.encode()
        return "ok", "text/css" if path == CSS else "application/javascript", state.files[path]

    engine._get = get
    state.publish = lambda: server.publish(site, {}, root, state.output, state.tool, state.edition, TARGET, TICKET)
    return state


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_live_request_is_bound_to_the_same_three_rounds_without_more_network(lab, edition):
    lab.edition = edition
    passed, raw = lab.publish()
    assert passed and raw == (lab.output / "report.json").read_bytes()
    assert len(lab.requests) == 3 * 5 and lab.inventory == 2
    assert {p.name for p in lab.output.iterdir()} == {
        "report.json", "review.json", "installed.cdx.json", "room.json"}
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in lab.output.iterdir())
    row = json.loads(raw)
    assert row["ticket"] == TICKET and row["ok"] and not row["production_approved"]
    assert WEB.encode() not in raw and API.encode() not in raw
    request = (lab.output / "room.json").read_bytes()
    assert row["room"] == sha256(request).hexdigest()
    paths = {k: sha256(v).hexdigest() for k, v in lab.files.items()}
    pin = sha256((json.dumps(paths, separators=(",", ":"), sort_keys=True) + "\n").encode()).hexdigest()
    assert request == lab.cli.encode(dict(schema="autograde.seat-request.v1", release="3405e7cc80d5",
        target=TARGET, edition=edition, web_url=WEB, api_url=API, checked_at=row["checked_at"],
        ticket=TICKET, assets={"instructor": pin, "student": pin}))
    assert not any(p.name.startswith(".inspection-") for p in lab.output.parent.iterdir())


@pytest.mark.parametrize("issue", ["changed", "api", "redirect", "installed", "packages", "state"])
def test_no_room_on_partial_or_unstable_inspection(lab, issue):
    lab.issue = issue
    if issue == "packages":
        lab.outcome = "difference"
    if issue == "state":
        lab.site._inspect = lambda *args: "state"
    passed, raw = lab.publish()
    assert not passed and raw == (lab.output / "report.json").read_bytes()
    assert json.loads(raw)["room"] is None and not (lab.output / "room.json").exists()
    if issue == "changed":
        assert json.loads(raw)["installation"] == "changed"
    if issue in ("state", "packages"):
        assert not lab.requests


@pytest.mark.parametrize("kind", ["actual", "inventory", "unsupported"])
def test_precise_cpu_required_and_never_published_on_mismatch(lab, kind, monkeypatch):
    if kind == "actual":
        monkeypatch.setattr(lab.cli.packages, "target", lambda system: "ubuntu-arm64")
    elif kind == "unsupported":
        def unsupported(system):
            raise lab.cli.packages.Stopped("target")
        monkeypatch.setattr(lab.cli.packages, "target", unsupported)
    else:
        lab.target = "ubuntu-arm64"
    with pytest.raises(server._WrongTarget):
        lab.publish()
    assert not lab.output.exists()
    if kind != "inventory":
        assert not lab.requests


@pytest.mark.parametrize("case", ["existing", "parent-alias", "inside-install", "tool", "swapped"])
def test_do_not_replace_or_nest_output(lab, case):
    original = lab.output
    if case == "existing":
        original.mkdir()
    elif case == "parent-alias":
        alias = original.parent / "alias"
        alias.symlink_to(original.parent, target_is_directory=True)
        lab.output = alias / "result"
    elif case == "inside-install":
        lab.output = lab.root / "result"
    elif case == "tool":
        lab.output = lab.tool.parent / "result"
    elif case == "swapped":
        parent = original.parent / "results"
        parent.mkdir()
        lab.output = parent / "result"
        probe = lab.cli.probe

        def swap(profile):
            parent.rename(original.parent / "old")
            parent.mkdir()
            return probe(profile)
        lab.cli.probe = swap
    with pytest.raises(ValueError):
        lab.publish()
    if case == "existing":
        assert not list(original.iterdir())
    else:
        assert not lab.output.exists()


@pytest.mark.parametrize("folder", ["site", "lab"])
@pytest.mark.parametrize("destination", ["result", "sibling/result"])
def test_entire_checksummed_desk_is_protected(lab, folder, destination):
    desk = lab.tool.parent
    (desk / "SHA256SUMS").write_bytes(b"pinned manifest")
    (desk / folder).mkdir()
    (desk / "sibling").mkdir()
    lab.tool = lab.tool.rename(desk / folder / TOOL)
    lab.output = desk / destination
    with pytest.raises(ValueError):
        lab.publish()
    assert not lab.requests and not lab.output.exists()
    assert (desk / "SHA256SUMS").read_bytes() == b"pinned manifest"


@pytest.fixture
def command(lab, monkeypatch):
    monkeypatch.setitem(sys.modules, "current_site", lab.site)
    monkeypatch.setitem(sys.modules, "selections", SimpleNamespace(PROFILES={}))
    flags = SimpleNamespace(isolated=True, no_site=True)
    monkeypatch.setattr(server, "sys", SimpleNamespace(flags=flags, dont_write_bytecode=True,
                        version_info=(3, 12), platform="linux", stdout=SimpleNamespace(buffer=BytesIO()),
                        argv=[str(lab.tool)], stdin=StringIO(str(lab.root) + "\n" + str(lab.output) + "\n"),
                        stderr=StringIO()))
    monkeypatch.setattr(server, "os", SimpleNamespace(umask=lambda mask: None,
                        getuid=lambda: 1000, geteuid=lambda: 1000))
    # argparse uses the interpreter's argv, separately from the entry point paths.
    cmd = [str(lab.tool), "--expect", "standard", "--target", TARGET, "--ticket", TICKET, "--save"]
    monkeypatch.setattr(sys, "argv", cmd + [str(lab.output), "--root", str(lab.root)])
    return cmd


@pytest.mark.parametrize("outcome", ["pass", "fail", "prompt"])
def test_command_outputs_one_report_and_prompts_on_stderr(lab, command, outcome, monkeypatch):
    if outcome == "prompt":
        monkeypatch.setattr(sys, "argv", command)
    if outcome == "fail":
        lab.issue = "api"
    assert server.main() == int(outcome == "fail")
    raw = server.sys.stdout.buffer.getvalue()
    assert raw.count(b"\n") == 1 and raw == (lab.output / "report.json").read_bytes()
    if outcome == "prompt":
        assert "절대 경로" in server.sys.stderr.getvalue()


@pytest.mark.parametrize("extra", [
    ["--ticket", TICKET], ["--online"], ["--target", "ubuntu-arm64"], ["--expect", "google"],
    ["--root", "/bad"], ["--save"], ["--ex", "standard"],
])
def test_reject_ambiguous_flags_before_reading_installation(lab, command, extra, monkeypatch):
    monkeypatch.setattr(sys, "argv", sys.argv + extra)
    with pytest.raises(SystemExit) as exc:
        server.main()
    assert exc.value.code == 2 and not lab.requests and not lab.output.exists()
