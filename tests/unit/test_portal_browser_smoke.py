"""Isolated orchestration checks. No sockets, Chrome, Node or subprocesses."""

import hashlib
import json
import signal
import subprocess
from email.message import Message
from io import BytesIO
from pathlib import Path

import pytest

from scripts import portal_browser_smoke as smoke


def fake_shots():
    return {f"{topic}-{width}.png": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            + width.to_bytes(4, "big") + (920).to_bytes(4, "big") + topic.encode()
            for topic in ("assignments", "history", "source") for width in (1366, 375)}


def assignment_shots():
    return {f"{role}-{width}.png": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            + width.to_bytes(4, "big") + (960).to_bytes(4, "big") + role.encode()
            for role, width in (("student", 390), ("instructor", 1440))}


def evidence(name):
    """Minimal reports from the synthetic checks, independent of installed media."""
    widths = sorted(smoke.WIDTHS)

    def views(**row):
        return {str(w): dict(row) for w in widths}

    box = [0, 5, 340, 44]
    if name == "portal_navigation":
        screens = "home chooser assignments results classroom course student-practice student-materials student-scores"
        return {
            page: views(
                overflow=0,
                bad=[],
                header=box,
                back=box,
                switch=box,
                utility=box,
                tasks=["home", "classroom", "results", "assignments"],
                student=box,
                tabs=box,
            )
            for page in screens.split()
        }
    if name == "portal_navigation_archived":
        return {
            page: {
                str(w): [
                    [task, 0, i * 44, 120, 44, 0, 0, 0]
                    for i, task in enumerate(
                        ("home", "results", "semester-results", "settings")
                    )
                ]
                for w in widths
            }
            for page in (
                "course-active",
                "course-archived",
                "next-active",
                "next-archived",
            )
        }
    if name == "portal_menu_loading":
        frame = {
            "overflow": 0,
            "header": box,
            "main": box[:3],
            "heading": box[:2],
            "picker": box,
            "utility": box,
        }
        return [
            {
                "screen": page,
                "width": w,
                "allowed": access,
                "before": frame,
                "after": dict(frame),
            }
            for page in ("results", "classroom")
            for w in widths
            for access in (True, False)
        ]
    if name == "portal_menu_fit":
        return {
            "synthetic": True,
            "baseline": False,
            "shiftedStudentLayouts": 0,
            "clippedFacultySelections": 0,
            "tabOrder": ["실습 과제", "학습 자료", "내 점수"],
            "courseLabels": ["짧은 이름", "긴 수업 이름"],
            "widths": widths,
            "student": [{str(w): [y] * 3 for w in widths} for y in (27.5, 48)],
            "faculty": [
                {"screen": screen, "visible": True, "overflow": 0}
                for screen in ("settings", "resize", "results", "results-resize")
            ],
        }
    if name == "catalog_controls":
        steps = "search, select, preview, cancel, detail, return"
        return {
            "interactive": steps,
            "script_disabled": steps,
            "widths": views(
                rows=2,
                bad=[],
                overflow=0,
                alignments=["48,4,0,0,44,44"],
                selectAllShift=0.5,
            ),
        }
    if name == "portal_admin_navigation":
        pages = ["/instructor", "/instructor/admin", "/instructor/operations"]
        controls = {
            key: {"x": 0, "y": 0, "w": 80, "h": 44}
            for key in ("reset", "field", "search", "apply", "download")
        }
        return {
            "synthetic": True,
            "paging": [{"width": w, "other_kept_page": True, "selected_required_refresh": True}
                       for w in (1366, 375)],
            "checks": [
                {"ok": True, "width": w, "opened": pages, "controls": controls}
                for w in widths
            ],
        }
    if name == "student_navigation_return":
        return {
            "ok": True,
            "synthetic": True,
            "checks": ["target", "assignment", "home", "materials"],
            "widths": [1280, 375],
        }
    if name == "assignment_navigation":
        return dict(
            synthetic=True, passed=True, production_approved=False, chrome="150.0.1.2",
            checks={width: {
                "instructor": ["room", "legacy", "room", "results", "room", "other-section-cleared"],
                "student": ["login-scoped", "latest-35-best-95", "back", "tabs", "all", "missing", "duplicate"],
            } for width in ("390", "1440")},
            screenshots={file: hashlib.sha256(raw).hexdigest() for file, raw in assignment_shots().items()},
        )
    if name == "student_records":
        return dict(
            synthetic=True, passed=True, production_approved=False, chrome="150.0.1.2",
            scratch_removed=True, temporary_file_bytes=128,
            screenshots={name: hashlib.sha256(raw).hexdigest() for name, raw in fake_shots().items()},
            views=[dict(width=w, scheme=scheme, assignments=102, versions=101, latest=60,
                        previous_best=100, earliest_version=1, logout_verified=True, record_writes=0,
                        pages_per_list=6, no_horizontal_overflow=True, first_feedback=True,
                        restored_page=6, direct_page=True, overview_hidden=True,
                        source_cancelled=True, source_downloads=1, source_version=1, source_verified=True,
                        html_source_verified=True)
                   for w, scheme in ((1366, "light"), (375, "dark"))],
        )
    if name == "student_handoff":
        return {
            "chrome": "150.0.1.2",
            "synthetic": True,
            "baseline": False,
            "review": {
                "warning": True,
                "logoutRequests": 1,
                "savedAndReopened": True,
                "checkedWidths": [1366, 375],
            },
            "changed": {
                "openedNextAccount": False,
                "retryChecks": 2,
                "previousTabCourseRequests": 0,
            },
            "restricted": {"reviewBeforeLogout": True, "logoutRequests": 1},
        }
    assert name == "student_attempts_next"
    return {
        "ok": True,
        "scores": [6, 10, 6],
        "previous_best": 10,
        "reopened_poll_seconds": 1,
        "feedback_order": [3, 2, 1],
        "score_only": True,
        "widths": [1280, 375],
        "extra": "PRIVATE_RESULT",
    }


class Child:
    def __init__(self, pid, payload=None, code=None):
        self.pid = pid
        self.stdout = BytesIO(payload) if payload is not None else None
        self.returncode = code
        self.stubborn = False

    def poll(self):
        return self.returncode

    def wait(self, timeout):
        if self.returncode is None:
            raise subprocess.TimeoutExpired("mock child", timeout)
        return self.returncode


class Lab:
    def __init__(self):
        self.commands, self.children, self.signals, self.requests = [], {}, [], []
        self.fixture_url = None
        self.health_error = None
        self.failure = None
        self.interrupt = None
        self.stubborn = None
        self.reports = {check.name: evidence(check.name) for check in smoke.CHECKS}

    def connection(self, host, port, *, timeout):
        assert host == "127.0.0.1" and timeout <= 1
        assert port in (22331, 22332, 22333, 22334)
        lab = self

        class Connection:
            def request(self, method, path):
                assert method == "GET" and path in ("/app/healthz", "/v1/healthz")
                self.path = path
                lab.requests.append((port, path))

            def getresponse(self):
                self.status = 200
                self.headers = Message()
                self.headers["Content-Type"] = "application/json"
                return self

            def read(self, size):
                data = (
                    smoke.NEXT_HEALTH
                    if self.path == "/app/healthz"
                    else smoke.API_HEALTH
                )
                if lab.health_error == (port, self.path):
                    data = {"service": "not our application"}
                return json.dumps(data).encode()[:size]

            def close(self):
                pass

        return Connection()

    def spawn(self, args, *, cwd, env, stdin, stdout, stderr, **options):
        assert not options.get("shell")
        assert stdin == stderr == subprocess.DEVNULL
        assert (
            not {
                "HTTP_PROXY",
                "HTTPS_PROXY",
                "PYTHONOPTIMIZE",
                "NODE_OPTIONS",
                "TEST_SECRET",
            }
            & env.keys()
        )
        assert env["NEXT_TELEMETRY_DISABLED"] == "1" and env["PYTHONPATH"] == str(
            smoke.ROOT / "src"
        )
        assert (
            options.get("start_new_session")
            if smoke.os.name == "posix"
            else options["creationflags"]
        )
        self.commands.append(args)
        payload, code = None, None
        if args[0] == "test-node":
            assert cwd == smoke.ROOT / "web"
            assert args[1:] == [
                "node_modules/next/dist/bin/next",
                "start",
                "--hostname",
                "127.0.0.1",
                "--port",
                "22331",
            ]
            name = "next"
        else:
            assert cwd == smoke.ROOT and args[:2] == [smoke.sys.executable, "-B"]
            name = Path(args[2]).stem.removeprefix("check_")
            if name == "student_portal_fixture":
                assert args[3] == "--scenario" and args[4] in ("roles", "handoff")
                port = "22333" if "--archived-peer" in args else "22332"
                metadata = {"assignments": {"feedback": "qa_feedback"}}
                if args[4] == "handoff":
                    assert "--archived-peer" not in args
                    port = "22334"
                    metadata = {"report": "pilot_come2201_01"}
                assert args[5:9] == ["--port", port, "--next-port", "22331"]
                payload = (
                    json.dumps(
                        {
                            "scenario": args[4],
                            "course_key": "come2201",
                            "url": self.fixture_url
                            or f"http://127.0.0.1:{port}/app/student",
                            "fixture": metadata,
                            "password": "PRIVATE_FIXTURE_PASSWORD",
                        }
                    ).encode()
                    + b"\n"
                )
            else:
                if "--archived-peer" in args:
                    name += "_archived"
                check = next(item for item in smoke.CHECKS if item.name == name)
                assert (
                    args[3:5]
                    == {
                        "roles": ["--port", "22332"],
                        "archived": ["--port", "22333"],
                        "handoff": ["--port", "22334"],
                        "next": ["--next-port", "22331"],
                    }[check.scope]
                )
                if self.failure == name:
                    code = 2
                elif self.interrupt != name:
                    code = 0
                    raw = json.dumps(self.reports[name]).encode()
                    if name == "student_attempts_next":
                        assert "--output" not in args
                        payload = raw
                    else:
                        assert args[-2] == "--output"
                        folder = Path(args[-1])
                        folder.mkdir()
                        (folder / check.report).write_bytes(raw)
                        if name == "assignment_navigation":
                            for image, contents in assignment_shots().items():
                                (folder / image).write_bytes(contents)
                        if name == "student_records":
                            verified = json.loads(raw)
                            verified.pop("scratch_removed", None)
                            (folder / "verified.json").write_text(json.dumps(verified))
                            for image, contents in fake_shots().items():
                                (folder / image).write_bytes(contents)
        pid = 451000 + len(self.commands)
        child = self.children[pid] = Child(pid, payload, code)
        child.stubborn = name == self.stubborn
        if self.interrupt == name:
            # Simulate arrival between the spawn and registration of cleanup.
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
        return child

    def kill(self, pid, sig):
        child = self.children[pid]
        assert child.poll() is None
        self.signals.append((pid, sig))
        if not child.stubborn or sig == signal.SIGKILL:
            child.returncode = -sig


@pytest.fixture
def lab(monkeypatch):
    lab = Lab()
    ports = iter((22331, 22332, 22333, 22334))
    monkeypatch.setattr(smoke, "prerequisites", lambda: "test-node")
    monkeypatch.setattr(smoke, "free_port", lambda: next(ports))
    monkeypatch.setattr(smoke.subprocess, "Popen", lab.spawn)
    monkeypatch.setattr(smoke.http.client, "HTTPConnection", lab.connection)
    for name in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "PYTHONOPTIMIZE",
        "NODE_OPTIONS",
        "TEST_SECRET",
    ):
        monkeypatch.setenv(name, "untrusted")
    if smoke.os.name == "posix":
        monkeypatch.setattr(smoke.os, "killpg", lab.kill)
    else:
        monkeypatch.setattr(
            Child,
            "send_signal",
            lambda c, _: lab.kill(c.pid, signal.SIGTERM),
            raising=False,
        )
    return lab


def summary(folder):
    return json.loads((folder / "summary.json").read_text(encoding="utf-8"))["checks"]


def test_full_run_uses_separate_fixtures_and_relative_results(lab, tmp_path, capsys):
    output = tmp_path / "new directory" / "포털"
    assert smoke.main(["--output", str(output)]) == 0
    assert len(lab.commands) == 15
    assert lab.requests == [
        (22331, "/app/healthz"),
        (22332, "/app/healthz"),
        (22332, "/v1/healthz"),
        (22333, "/app/healthz"),
        (22333, "/v1/healthz"),
        (22334, "/app/healthz"),
        (22334, "/v1/healthz"),
    ]
    rows = summary(output)
    assert [row["name"] for row in rows] == [
        "portal_navigation",
        "assignment_navigation",
        "portal_menu_fit",
        "portal_menu_loading",
        "catalog_controls",
        "portal_navigation_archived",
        "student_handoff",
        "portal_admin_navigation",
        "student_navigation_return",
        "student_attempts_next",
        "student_records",
    ]
    for row in rows:
        assert set(row) == {"name", "result", "status"} and row["status"] == "passed"
        assert Path(row["result"]).parent == Path(row["name"])
        assert (output / row["result"]).is_file()
    logs = capsys.readouterr()
    body = (
        logs.out
        + logs.err
        + "".join(p.read_text(encoding="utf-8") for p in output.rglob("*.json"))
    )
    assert (
        "PRIVATE_" not in body and str(tmp_path) not in body and "127.0.0.1" not in body
    )
    assert all(proc.poll() is not None for proc in lab.children.values())


@pytest.mark.parametrize("name", [check.name for check in smoke.CHECKS])
def test_successful_exit_with_placeholder_evidence_still_fails(lab, tmp_path, name):
    lab.reports[name] = {"checked": True}
    output = tmp_path / "empty-proof"
    assert smoke.main(["--output", str(output)]) == 1
    rows = summary(output)
    assert [r["name"] for r in rows if r["status"] == "failed"] == [name]
    assert all(proc.poll() is not None for proc in lab.children.values())


@pytest.mark.parametrize(
    "name,damage",
    [
        ("portal_navigation", lambda r: r.pop("student-scores")),
        ("portal_navigation", lambda r: r["results"].pop("1101")),
        (
            "portal_navigation",
            lambda r: r["student-practice"]["320"].update(overflow=12),
        ),
        (
            "portal_navigation",
            lambda r: r["classroom"]["640"].update(bad=["small control"]),
        ),
        ("portal_navigation_archived", lambda r: r.pop("next-archived")),
        ("portal_navigation_archived", lambda r: r["course-archived"]["375"].reverse()),
        ("portal_menu_fit", lambda r: r.update(shiftedStudentLayouts=1)),
        ("portal_menu_fit", lambda r: r.update(clippedFacultySelections=False)),
        ("portal_menu_fit", lambda r: r["faculty"][0].update(visible=False)),
        ("portal_menu_fit", lambda r: r["student"][0].update({"320": [30, 32, 30]})),
        ("portal_menu_loading", lambda r: r.pop()),
        ("portal_menu_loading", lambda r: r[0].update(allowed=False)),
        ("portal_menu_loading", lambda r: r[0]["after"].update(heading=[0, 25])),
        ("catalog_controls", lambda r: r.pop("script_disabled")),
        ("catalog_controls", lambda r: r["widths"]["375"].update(selectAllShift=2)),
        ("portal_admin_navigation", lambda r: r["checks"][0].update(ok=False)),
        ("portal_admin_navigation", lambda r: r.pop("paging")),
        ("portal_admin_navigation", lambda r: r["paging"][1].update(other_kept_page=False)),
        ("portal_admin_navigation", lambda r: r["paging"][0].update(selected_required_refresh=1)),
        (
            "portal_admin_navigation",
            lambda r: r["checks"][0].update(opened=["/instructor"]),
        ),
        ("student_navigation_return", lambda r: r["checks"].remove("materials")),
        ("student_navigation_return", lambda r: r.update(synthetic=False)),
        ("student_attempts_next", lambda r: r.update(previous_best=6)),
        ("student_attempts_next", lambda r: r.update(ok=1)),
        ("student_attempts_next", lambda r: r.update(score_only=False)),
        ("assignment_navigation", lambda r: r.update(passed=1)),
        ("assignment_navigation", lambda r: r.update(synthetic=False)),
        ("assignment_navigation", lambda r: r.update(production_approved=True)),
        ("assignment_navigation", lambda r: r.update(chrome="unknown")),
        ("assignment_navigation", lambda r: r["checks"].pop("390")),
        ("assignment_navigation", lambda r: r["checks"]["1440"]["instructor"].remove("legacy")),
        ("assignment_navigation", lambda r: r["checks"]["390"]["instructor"].pop()),
        ("assignment_navigation", lambda r: r["checks"]["1440"]["student"].remove("latest-35-best-95")),
        ("assignment_navigation", lambda r: r["checks"]["390"]["student"].remove("missing")),
        ("assignment_navigation", lambda r: r["checks"]["1440"]["student"].remove("duplicate")),
        ("assignment_navigation", lambda r: r["screenshots"].pop("student-390.png")),
        ("assignment_navigation", lambda r: r["screenshots"].update({"student-390.png": "X" * 64})),
        ("assignment_navigation", lambda r: r.update(debug="private")),
        ("student_records", lambda r: r.update(scratch_removed=False)),
        ("student_records", lambda r: r.update(production_approved=True)),
        ("student_records", lambda r: r.update(temporary_file_bytes=True)),
        ("student_records", lambda r: r["views"].pop()),
        ("student_records", lambda r: r["views"][0].update(record_writes=False)),
        ("student_records", lambda r: r["views"][0].update(latest=100)),
        ("student_records", lambda r: r["views"][1].update(previous_best=60)),
        ("student_records", lambda r: r["views"][1].update(assignments=100)),
        ("student_records", lambda r: r["views"][1].update(versions=100)),
        ("student_records", lambda r: r["views"][1].update(first_feedback=False)),
        ("student_records", lambda r: r["views"][0].update(source_version=101)),
        ("student_records", lambda r: r["views"][0].update(source_verified=False)),
        ("student_records", lambda r: r["views"][0].update(html_source_verified=False)),
        ("student_records", lambda r: r["views"][1].update(source_downloads=2)),
        ("student_records", lambda r: r["views"][1].update(source_cancelled=False)),
        ("student_records", lambda r: r["views"][1].update(restored_page=1)),
        ("student_records", lambda r: r["views"][1].update(direct_page=1)),
        ("student_records", lambda r: r["views"][1].update(overview_hidden=False)),
        ("student_records", lambda r: r["views"][0].update(logout_verified=False)),
        ("student_records", lambda r: r["views"][0].update(no_horizontal_overflow=False)),
        ("student_records", lambda r: r["screenshots"].pop("history-375.png")),
        ("student_records", lambda r: r["screenshots"].update({"history-375.png": "G" * 64})),
        ("student_handoff", lambda r: r.update(baseline=True)),
        ("student_handoff", lambda r: r.update(synthetic=1)),
        ("student_handoff", lambda r: r["review"].update(savedAndReopened=False)),
        ("student_handoff", lambda r: r["review"].update(checkedWidths=[1366])),
        ("student_handoff", lambda r: r["review"].update(logoutRequests=True)),
        ("student_handoff", lambda r: r["changed"].update(openedNextAccount=True)),
        ("student_handoff", lambda r: r["changed"].update(previousTabCourseRequests=1)),
        ("student_handoff", lambda r: r["restricted"].update(reviewBeforeLogout=False)),
    ],
)
def test_partial_or_contradictory_reports_are_rejected(name, damage):
    report = evidence(name)
    damage(report)
    with pytest.raises(smoke.Failure):
        smoke.validate_result(name, report)


@pytest.mark.parametrize("bad", ["relative", "existing", "parent", "file", "link"])
def test_protect_output_and_never_start_when_path_is_invalid(lab, tmp_path, bad):
    saved = tmp_path / "summary.json"
    saved.write_text("keep", encoding="utf-8")
    if bad == "link":
        (tmp_path / "link").symlink_to(tmp_path, target_is_directory=True)
    path = {
        "relative": "output",
        "existing": tmp_path,
        "parent": tmp_path / ".." / "new",
        "file": saved,
        "link": tmp_path / "link",
    }[bad]
    with pytest.raises(SystemExit) as exc:
        smoke.main(["--output", str(path)])
    assert exc.value.code == 2 and not lab.commands
    assert saved.read_text(encoding="utf-8") == "keep"


@pytest.mark.parametrize(
    "bad", ["next", "roles", "api", "archive", "browser", "attempts"]
)
def test_stop_immediately_on_unexpected_endpoint_or_failed_check(
    lab, tmp_path, capsys, bad
):
    where = {
        "next": (22331, "/app/healthz"),
        "api": (22332, "/v1/healthz"),
        "archive": (22333, "/app/healthz"),
    }
    lab.health_error = where.get(bad)
    if bad == "roles":
        lab.fixture_url = "https://unexpected.invalid/app/student"
    if bad == "browser":
        lab.failure = "portal_menu_fit"
    if bad == "attempts":
        lab.reports["student_attempts_next"]["scores"] = [10, 10, 10]
    output = tmp_path / "result"
    assert smoke.main(["--output", str(output)]) == 1
    log = capsys.readouterr().err
    stage = {
        "next": "next",
        "api": "fixture_roles",
        "archive": "fixture_archived",
        "roles": "fixture_roles",
        "browser": "portal_menu_fit",
        "attempts": "student_attempts_next",
    }[bad]
    assert stage in log and "PRIVATE_" not in log and "unexpected.invalid" not in log
    rows = summary(output)
    failed = [row for row in rows if row["status"] == "failed"]
    assert failed == (
        [{"name": stage, "result": None, "status": "failed"}]
        if bad in ("browser", "attempts")
        else []
    )
    assert sum(r["status"] == "passed" for r in rows) == {
        "archive": 5,
        "browser": 2,
        "attempts": 9,
    }.get(bad, 0)
    assert all(proc.poll() is not None for proc in lab.children.values())


@pytest.mark.skipif(smoke.os.name != "posix", reason="POSIX process groups")
def test_signal_during_child_launch_drains_only_owned_children_and_restores_handlers(
    lab, tmp_path
):
    before = signal.getsignal(signal.SIGTERM)
    lab.interrupt = lab.stubborn = "portal_navigation"
    output = tmp_path / "cancelled"
    assert smoke.main(["--output", str(output)]) == 128 + signal.SIGTERM
    assert lab.signals == [
        (451003, signal.SIGTERM),
        (451003, signal.SIGKILL),
        (451002, signal.SIGTERM),
        (451001, signal.SIGTERM),
    ]
    assert summary(output)[0]["status"] == "failed"
    assert signal.getsignal(signal.SIGTERM) == before
