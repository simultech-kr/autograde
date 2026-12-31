"""Synthetic classroom ZIPs and stand-ins only. Never invoke Docker, Chrome, a kit or a server."""

import json
import os
import subprocess
import sys
import warnings
from contextlib import contextmanager
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip(
        "The isolated install runner requires POSIX paths", allow_module_level=True
    )

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location(
    "classroom_install55", ROOT / "tests/isolated/check_classroom55_install.py"
)
room = module_from_spec(SPEC)
SPEC.loader.exec_module(room)


def digest(data):
    return sha256(data).hexdigest()


def checksums(items, prefix=""):
    rows = [
        f"{digest(body)}  {name[len(prefix) :]}\n"
        for name, body in sorted(items.items())
        if name.startswith(prefix) and name != prefix + "SHA256SUMS"
    ]
    return "".join(rows).encode()


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("number", [58, 59])
def test_board_installer_must_pair_with_new_mac_server_and_matching_seat_tool(edition, number):
    from scripts.portal_update import board_release, refresh_release

    release = {58: board_release, 59: refresh_release}[number]
    current = room._approved(edition, number)
    previous = room._approved(edition, number - 1)
    compact = "server/" + room._compact(edition)
    assert current[compact] == room.base._compact(release)[room._compact(edition)]
    for file in ("START.html", "seats/START.html", "server/START.html", compact, "classroom/START.html"):
        assert current[file] != previous[file]
    assert f"seats/Autograde-Seats-R10.49.{number - 1}.pyz" not in current
    assert current[f"seats/Autograde-Seats-R10.49.{number}.pyz"] == room._release(number).pin
    assert current["server/Autograde-Setup.pyz"] == release.SETUP_PIN
    assert current["server/Autograde-Operate.pyz"] == release.OPERATIONS_PIN


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_reviewed_inventory_links_the_actual_mac_qa_and_kit(edition):
    pins = room._approved(edition)
    assert len(pins) == 14
    assert (
        pins[room.GRADER]
        == "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c"
    )
    assert (
        pins[room.SEAT]
        == "2bf7d3c89de9a17206fe8bf5b6f9975193eef7f11f08c4bd6092d1ecf8b344f7"
    )
    assert pins["server/Autograde-Setup.pyz"] == room.app.current.SETUP_PIN
    assert pins["server/Autograde-Operate.pyz"] == room.app.current.OPERATIONS_PIN
    assert (
        pins["server/" + room._compact(edition)]
        == room.base._compact(room.app.current)[room._compact(edition)]
    )
    assert room.RUNNER == room.app.install.grader_for("macos-arm64")


def synthetic(folder, monkeypatch, edition="standard", fault=None):
    approved = room._approved(edition)
    payload = {name: name.encode() for name in approved}
    pins = {name: digest(payload[name]) for name in approved}
    monkeypatch.setattr(
        room, "_approved", lambda selected: pins if selected == edition else {}
    )
    monkeypatch.setattr(room, "SEAT_PIN", pins[room.SEAT])
    if fault == "extra":
        payload["extra"] = b"extra"
    if fault == "escape":
        payload["../escape"] = payload.pop("START.html")
    if fault == "case":
        payload["CLASSROOM/START.html"] = payload.pop("classroom/START.html")
    if fault == "empty":
        payload["START.html"] = b""
    if fault in approved:
        payload[fault] = b"tampered even though the lists match"
    payload["server/SHA256SUMS"] = checksums(payload, "server/")
    payload["seats/SHA256SUMS"] = checksums(payload, "seats/")
    if fault == "server":
        payload["server/SHA256SUMS"] += b"\n"
    if fault == "seats":
        payload["seats/SHA256SUMS"] = payload["seats/SHA256SUMS"].replace(b"  ", b" ")
    template = (ROOT / "scripts/classroom55/check.py").read_text()
    spec = {
        "target": "macos-arm64",
        "edition": edition,
        "release": "R10.49.55",
        "grader": room.GRADER,
        "runner_image": room.RUNNER,
        "files": {k: [len(v), digest(v)] for k, v in sorted(payload.items())},
    }
    if fault == "spec":
        spec["runner_image"] = "different"
    payload["check.py"] = template.replace(
        "SPEC = None", "SPEC = " + repr(spec)
    ).encode()
    if fault == "script":
        payload["check.py"] += b"# changed code\n"
    payload["SHA256SUMS"] = checksums(payload)
    if fault == "order":
        payload["SHA256SUMS"] = b"".join(
            reversed(payload["SHA256SUMS"].splitlines(True))
        )
    if fault == "root":
        payload["SHA256SUMS"] = payload["SHA256SUMS"].replace(b"\n", b"\r\n")
    kit = folder / f"Autograde-Classroom-R10.49.55-{edition}-macos-arm64.zip"
    with ZipFile(kit, "x") as archive:
        for name, data in sorted(payload.items()):
            member = ZipInfo(name)
            member.external_attr = (
                0o120777 if fault == "link" and name == "check.py" else 0o100600
            ) << 16
            archive.writestr(member, data)
        if fault == "duplicate":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                archive.writestr("check.py", b"duplicate")
    pin = digest(kit.read_bytes())
    if fault == "sha256":
        pin = digest(b"other")
    if fault == "name":
        kit = kit.rename(folder / kit.name.replace(".55", ".54"))
    if fault == "symlink":
        kit.symlink_to(kit.rename(folder / "alias"))
    if fault == "hardlink":
        os.link(kit, folder / "alias")
    return SimpleNamespace(
        kit=kit, sha256=pin, edition=edition, output=folder / "report"
    )


@pytest.mark.parametrize(
    "problem",
    [
        "extra",
        "escape",
        "case",
        "empty",
        "link",
        "duplicate",
        "server",
        "seats",
        "script",
        "spec",
        "server/START.html",
        "classroom/START.html",
        "seats/START.html",
        "root",
        "order",
        "sha256",
        "name",
        "symlink",
        "hardlink",
        room.GRADER,
        room.SEAT,
        "server/Autograde-Setup.pyz",
        "server/Autograde-Operate.pyz",
        "server/Autograde-Compact-standard-macos-arm64.zip",
    ],
)
def test_untrusted_kits_are_stopped_before_any_execution(
    tmp_path, monkeypatch, problem
):
    folder = tmp_path.resolve()
    args = synthetic(folder, monkeypatch, fault=problem)
    with pytest.raises(ValueError):
        room._unpack(args, folder / "kit")
    assert not (folder / "escape").exists()


@pytest.fixture
def fake(monkeypatch, tmp_path):
    case = SimpleNamespace(events=[], fault=None, base=tmp_path.resolve())

    def docker():
        case.events.append("local")
        return "unix:///synthetic.sock"

    def inspect(target, env, cwd):
        assert target == room.TARGET and env["DOCKER_HOST"] == "unix:///synthetic.sock"
        case.events.append("inspect")
        if case.fault == "inspect":
            raise ValueError("no image available")

    def command(cmd, *, cwd, env, timeout, stdin, stdout, stderr, check):
        assert check is False
        assert cmd[:3] == [sys.executable, "-ISB", cwd / "check.py"] and cmd[4:] == [
            "--json"
        ]
        assert (
            stdin == stderr == subprocess.DEVNULL
            and stdout == subprocess.PIPE
            and timeout > 0
        )
        assert (
            env["HOME"] == env["TMPDIR"]
            and "HTTPS_PROXY" not in env
            and "DOCKER_CONTEXT" not in env
        )
        flag = cmd[3]
        assert ("DOCKER_HOST" in env) is (flag != "--verify-only")
        case.events.append(flag)
        data = {
            "ok": True,
            "code": "verified" if flag == "--verify-only" else "ready",
            "edition": case.args.edition,
            "release": "R10.49.55",
            "runner_image": room.RUNNER,
            "target": "macos-arm64",
            "production_approved": False,
        }
        if flag == "--check":
            if isinstance(case.fault, dict):
                data.update(case.fault)
            if case.fault == "missing":
                return SimpleNamespace(
                    returncode=2,
                    stdout=b'{"ok":false,"code":"missing","message":"private"}',
                )
            if case.fault == "private":
                return SimpleNamespace(
                    returncode=1, stdout=b'{"ok":false,"code":"private credential"}'
                )
            if case.fault == "timeout":
                raise subprocess.TimeoutExpired(cmd, timeout)
            if case.fault == "duplicate":
                return SimpleNamespace(
                    returncode=0, stdout=b'{"ok":true,' + json.dumps(data).encode()[1:]
                )
            if case.fault == "changed":
                (cwd / "check.py").write_bytes(b"changed")
            if case.fault == "page":
                (cwd / "server/START.html").write_bytes(b"changed")
        if flag == "--install-grader" and case.fault == "installed":
            data.update(code="installed")
        return SimpleNamespace(returncode=0, stdout=json.dumps(data).encode())

    @contextmanager
    def exclusive():
        assert case.events[-1] == "--install-grader"
        case.events.append("acquired")
        try:
            yield
        finally:
            case.events.append("released")

    def installed(options, work):
        case.events.append("trial")
        assert (
            options.tool.read_bytes() == room.SEAT.encode()
            and options.sha256 == digest(room.SEAT.encode())
        )
        assert room.app.install.browser_profile is room._browser
        assert options.edition == case.args.edition
        staged = room.app.inputs(
            options.media, work, 55, options.edition, "macos-arm64"
        )
        assert staged.kits == options.media / "server"
        assert staged.page == staged.kits / "START.html"
        assert staged.tool == staged.kits / "Autograde-Setup.pyz"
        assert staged.operations == staged.kits / "Autograde-Operate.pyz"
        assert (staged.kits / room._compact(options.edition)).is_file()
        assert (
            work / "Autograde-Server-Operations-R10.49.55/START.html"
        ).read_bytes() == staged.page.read_bytes()
        if case.fault == "account":
            raise RuntimeError("private credential")
        report = json.loads(
            (
                ROOT
                / f"docs/testing/assets/portal55/mac-install/{options.edition}.json"
            ).read_bytes()
        )
        if case.fault != "receipt":
            report["page_sha256"] = digest(staged.page.read_bytes())
        files = {"trial.json": report}
        for seat in "AB":
            files[f"seat-{seat}.json"] = room.site.receipt.create(
                "a" * 32,
                seat,
                "https://127.0.0.1:45710",
                "https://127.0.0.1:45711",
                dict.fromkeys(room.site.LABELS, "ok"),
                1800000000,
            )
        return files

    monkeypatch.setenv("HTTPS_PROXY", "private credential")
    monkeypatch.setenv("DOCKER_CONTEXT", "remote")
    monkeypatch.setattr(room.app.install, "local_docker", docker)
    monkeypatch.setattr(room.app.install, "verify_grader", inspect)
    monkeypatch.setattr(room.app.upgrade, "host", lambda: room.TARGET)
    monkeypatch.setattr(room.app, "exclusive_rehearsal", exclusive)
    monkeypatch.setattr(room.site, "trial", installed)
    monkeypatch.setattr(
        room,
        "subprocess",
        SimpleNamespace(
            run=command,
            DEVNULL=subprocess.DEVNULL,
            PIPE=subprocess.PIPE,
            TimeoutExpired=subprocess.TimeoutExpired,
        ),
    )
    return case


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_paired_summary_uses_only_reviewed_fields_and_real_file_fingerprints(
    fake, monkeypatch, edition
):
    fake.args = synthetic(fake.base, monkeypatch, edition)
    hooks = room.app.inputs, room.app.install.browser_profile
    files = room.trial(fake.args, fake.base)
    assert hooks == (room.app.inputs, room.app.install.browser_profile)
    assert fake.events == [
        "--verify-only",
        "local",
        "--check",
        "inspect",
        "--install-grader",
        "acquired",
        "trial",
        "released",
    ]
    assert set(files) == {"trial.json", "seat-A.json", "seat-B.json", "summary.json"}
    summary = files["summary.json"]
    assert summary["trial_sha256"] == digest(room._encode(files["trial.json"]))
    assert summary["score_history"] == [60, 100, 60] and summary["previous_best"] == 100
    assert summary["commands"] == {
        "verify-only": "verified",
        "check": "ready",
        "install-grader": "ready",
    }
    assert summary["grader_reused"] is True and summary["grader_installed"] is False
    assert (
        summary["production_approved"]
        is summary["external_google_account_tested"]
        is False
    )
    assert summary["physical_seats"] is False and summary["edition"] == edition
    for entry, seat in zip(summary["seat_checks"], "AB", strict=True):
        assert entry["receipt_sha256"] == digest(
            room.site.receipt.encode(files[f"seat-{seat}.json"])
        )
    for secret in ("visit", "127.0.0.1", "https://", str(fake.base), "a" * 32):
        assert secret not in json.dumps(summary)


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "timeout",
        "private",
        "duplicate",
        "inspect",
        "changed",
        {"ok": 1},
        {"target": "ubuntu-arm64"},
        {"release": "R10.49.54"},
        {"production_approved": True},
        {"edition": "google"},
        {"extra": "private"},
        {"runner_image": "unreviewed"},
        {"code": "installed"},
    ],
)
def test_reuse_is_never_invoked_without_an_exact_ready_result(fake, monkeypatch, fault):
    fake.args = synthetic(fake.base, monkeypatch)
    fake.fault = fault
    with pytest.raises(ValueError):
        room.trial(fake.args, fake.base)
    assert "--install-grader" not in fake.events
    assert "trial" not in fake.events


@pytest.mark.parametrize("fault", ["installed", "page", "account", "receipt"])
def test_changes_after_verification_cannot_issue_summary_even_if_status_is_ok(
    fake, monkeypatch, fault
):
    fake.args = synthetic(fake.base, monkeypatch)
    fake.fault = fault
    hooks = room.app.inputs, room.app.install.browser_profile
    with pytest.raises(RuntimeError if fault == "account" else ValueError):
        room.trial(fake.args, fake.base)
    assert hooks == (room.app.inputs, room.app.install.browser_profile)
    assert not fake.args.output.exists()


@pytest.mark.parametrize(
    "fault", [None, "unlocked", "editable", "image", "profile", "target", "edition"]
)
def test_browser_must_observe_fixed_inputs_and_never_type_the_grader(fault):
    filled = {}
    settings = {
        "install_dir": "install",
        "installation_id": "q",
        "web_url": "web",
        "api_url": "api",
        "tls_certificate": "tls",
        "tls_key": "key",
        "worker_count": 4,
        "allowed_cidrs": ["127.0.0.1/32"],
        "runner_image": room.RUNNER,
    }
    if fault == "profile":
        settings["runner_image"] = "wrong"

    def locator(name):
        field = name[1:]
        value = {
            "target": room.TARGET,
            "edition": "standard",
            "runner_image": room.RUNNER,
        }.get(field)
        if field == "runner_image" and fault == "image":
            value = "other"
        return SimpleNamespace(
            input_value=lambda: value,
            is_disabled=lambda: fault != field,
            is_editable=lambda: fault == "editable",
            get_attribute=lambda key: None if fault == "unlocked" else "",
            fill=lambda text: filled.update({field: text}),
        )

    page = SimpleNamespace(locator=locator)
    if fault:
        with pytest.raises(ValueError):
            room._fill(page, settings, "standard")
    else:
        room._fill(page, settings, "standard")
        assert set(filled) == settings.keys() - {"runner_image"}
        assert (
            filled["worker_count"] == "4" and filled["allowed_cidrs"] == "127.0.0.1/32"
        )


@pytest.mark.parametrize("fault", [None, "missing", "private", "account"])
def test_cli_has_no_overwrite_or_untrusted_failure_details(
    fake, monkeypatch, capfd, fault
):
    fake.args = synthetic(fake.base, monkeypatch)
    fake.fault = fault
    monkeypatch.setattr(
        room, "TemporaryDirectory", lambda **kw: TemporaryDirectory(dir=fake.base)
    )
    monkeypatch.setattr(
        room,
        "sys",
        SimpleNamespace(
            executable=sys.executable,
            stderr=sys.stderr,
            version_info=(3, 12),
            flags=SimpleNamespace(isolated=True, dont_write_bytecode=True),
        ),
    )
    monkeypatch.setattr(
        room,
        "os",
        SimpleNamespace(
            **{**vars(os), "getuid": lambda: 1000, "geteuid": lambda: 1000}
        ),
    )
    cmd = [
        "--kit",
        str(fake.args.kit),
        "--sha256",
        fake.args.sha256,
        "--edition",
        "standard",
        "--output",
        str(fake.args.output),
    ]
    assert room.main(cmd) == int(fault is not None)
    out, err = capfd.readouterr()
    assert "private" not in out + err and str(fake.base) not in out + err
    if fault:
        assert not fake.args.output.exists()
        if fault == "missing":
            assert json.loads(err)["code"] == "missing"
        return
    assert json.loads(out)["physical_seats"] is False
    assert fake.args.output.stat().st_mode & 0o077 == 0
    report = fake.args.output
    stored = {p.name: p.read_bytes() for p in report.iterdir()}
    assert (
        digest(stored["trial.json"])
        == json.loads(stored["summary.json"])["trial_sha256"]
    )
    assert room.main(cmd) == 1
    assert {p.name: p.read_bytes() for p in report.iterdir()} == stored


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_nonseekable_delivery_writer_with_synthetic_components(
    tmp_path, monkeypatch, edition
):
    """Check integration with the actual serializer's headers and embedded check.py specification."""
    from scripts import build_classroom55 as builder

    folder = tmp_path.resolve()
    args = synthetic(folder, monkeypatch, edition)
    with ZipFile(args.kit) as kit:
        data = {key: kit.read(key) for key in kit.namelist()}

    def entries(prefix):
        return {
            k.removeprefix(prefix): value
            for k, value in data.items()
            if k.startswith(prefix)
        }

    monkeypatch.setattr(builder, "server", lambda *args: entries("server/"))
    monkeypatch.setattr(builder, "members", lambda *args: entries("seats/"))
    monkeypatch.setattr(builder, "checked", lambda *args: b"handout")
    def start_page(*args, number):
        assert number == 55
        return data["START.html"]

    def handout(*args, number):
        assert number == 55
        return data["classroom/START.html"]

    monkeypatch.setattr(builder.guide, "render", start_page)
    monkeypatch.setattr(builder.pages, "first_class", handout)
    monkeypatch.setattr(builder, "grader", lambda *args: data[room.GRADER])
    payload = builder.assemble(folder, room.TARGET, edition)
    with args.kit.open("wb") as out:
        args.sha256, size = builder.serialize(payload, out)
    assert size == args.kit.stat().st_size
    pins = room._unpack(args, folder / "unpacked")
    assert pins == {key: digest(value) for key, value in payload.items()}


@pytest.mark.parametrize("fault", [None, "image", "unknown", "duplicate", "filename"])
def test_downloaded_profile_is_compared_before_the_installer_can_start(
    tmp_path, monkeypatch, fault
):
    from contextlib import nullcontext

    base = tmp_path.resolve()
    setup = base / "START.html"
    setup.write_bytes(b"offline profile")
    profile = base / "classroom.json"
    settings = {"runner_image": room.RUNNER, "deployment": "institution"}
    events = []

    def save(path):
        data = dict(settings)
        if fault == "image":
            data.update(runner_image="other")
        if fault == "unknown":
            data.update(extra="private")
        raw = room._encode(data)
        if fault == "duplicate":
            raw = b'{"deployment":"institution",' + raw[1:]
        path.write_bytes(raw)

    download = SimpleNamespace(
        suggested_filename="file.json" if fault == "filename" else profile.name,
        save_as=save,
    )
    page = SimpleNamespace(
        goto=lambda url: events.append(url),
        expect_download=lambda timeout: nullcontext(SimpleNamespace(value=download)),
        locator=lambda name: SimpleNamespace(click=lambda: events.append(name)),
    )

    def new_context(**kwargs):
        assert kwargs["offline"] and kwargs["accept_downloads"]
        return nullcontext(SimpleNamespace(new_page=lambda: page))

    browser = SimpleNamespace(
        new_context=new_context, close=lambda: events.append("closed")
    )
    playwright = SimpleNamespace(
        chromium=SimpleNamespace(launch=lambda **kwargs: browser)
    )
    monkeypatch.setitem(
        sys.modules,
        "playwright.sync_api",
        SimpleNamespace(sync_playwright=lambda: nullcontext(playwright)),
    )
    monkeypatch.setattr(room, "_fill", lambda *args: events.append("filled"))
    args = setup, settings, room.TARGET, "standard", profile, room.VERSION
    if fault:
        with pytest.raises(ValueError):
            room._browser(*args)
    else:
        assert room._browser(*args) == digest(setup.read_bytes())
    assert events == [setup.as_uri(), "filled", "#save", "closed"]
