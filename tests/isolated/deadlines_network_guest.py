"""Guest extension loaded only by check_deadlines_network in an offline Ubuntu trial.

The host supplies the reviewed service startup, process and Seat.pyz runners.
Lab.pyz performs every network diagnosis, including failure and recovery.
"""
from contextlib import closing
import sqlite3


def _schema(root):
    with closing(sqlite3.connect((root / "data/state.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        assert [v for v, in db.execute("SELECT version FROM platform_schema_migrations ORDER BY version")] == list(range(1, 30))
        assert db.execute("SELECT COUNT(*) FROM bundle_student_deadline_changes").fetchone() == (0,)
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def _diagnose(lab, root, profile, edition, target, folder, phase, routes):
    succeeded = phase in ("initial", "recovered")
    ca = None if phase == "untrusted" else profile["tls_certificate"]
    ticket = secrets.token_hex(16)
    output = folder / phase
    proc = _run(lab.parent, lab.name, "--expect", edition, "--target", target, "--ticket", ticket,
                "--root", root, "--save", output, ca=ca)
    row = _row(proc, int(not succeeded), phase)
    assert row["ticket"] == ticket and row["target"] == target and row["edition"] == edition
    assert row["release"] == RELEASE and row["scope"] == "live" and row["ok"] is succeeded
    assert row["installation"] == row["packages"] == "verified", (row["installation"], row["packages"])
    assert row["routes"] == ("passed" if succeeded else "failed")
    files = {"report.json", "review.json", "installed.cdx.json"}
    if succeeded:
        files.add("room.json")
    assert set(os.listdir(output)) == files and (output / "report.json").read_bytes() == proc.stdout
    assert all(not p.is_symlink() and p.is_file() and p.stat().st_mode & 0o077 == 0 for p in output.iterdir())
    assert all(profile[k] not in proc.stdout.decode() for k in ("web_url", "api_url"))
    inventory = (output / "installed.cdx.json").read_bytes()
    props = {r["name"]: r["value"] for r in json.loads(inventory)["metadata"]["properties"]}
    assert props["autograde:release"] == RELEASE and props["autograde:edition"] == edition
    assert props["autograde:target"] == target
    expected = dict.fromkeys(("health", "instructor", "student"), "ok")
    rounds = row["rounds"]
    if succeeded:
        assert row["internal"] == row["https"] == [] and row["portal"] == "ok"
        assert rounds == dict.fromkeys(("before", "https", "after"), expected)
        request = (output / "room.json").read_bytes()
        assert sha256(request).hexdigest() == row["room"]
        room = json.loads(request)
        assert set(room) == {"schema", "web_url", "api_url", "release", "edition", "ticket",
                             "target", "checked_at", "assets"}
        assert all(room[k] == row[k] for k in ("release", "edition", "ticket", "target", "checked_at"))
        assert all(profile[k] == room[k] for k in ("web_url", "api_url"))
    else:
        request = None
        assert row["room"] is None
        if phase == "untrusted":
            assert row["portal"] == "https" and row["internal"] == [] and row["https"] == sorted(routes)
            assert rounds == dict(before=expected, https=dict.fromkeys(expected, "tls"), after=expected)
        else:
            unavailable = dict.fromkeys(expected, "connection")
            assert phase == "stopped" and row["portal"] == "internal"
            assert row["internal"] == row["https"] == ["instructor_portal", "next", "student_portal"]
            assert rounds == dict(before=unavailable, https=dict.fromkeys(expected, "http_503"), after=unavailable)
    return rounds, request, sha256(inventory).hexdigest()


def _seats(base, request, ca, checks, seen):
    results = {key: _station(base / key, request, key, seen, ca=ca, expected=checks) for key in ("A", "B")}
    _station(base / "untrusted-seat", request, "B", seen, ca=None, expected=dict.fromkeys(checks, "tls"))
    room = json.loads(request)
    assert "0" * 64 not in room["assets"].values()
    room["assets"]["student"] = "0" * 64
    other = _encoded(room)
    _station(base / "different-request", other, "A", seen, ca=ca,
             expected=None, override=sha256(request).hexdigest())
    _station(base / "different-assets", other, "A", seen, ca=ca, expected=dict(checks, student_portal="assets"))
    assert len(seen) == 4
    return dict(installation="verified", packages="verified", routes="passed", room_matches_report=True,
                seats=results, distinct_results=len(seen), untrusted_tls_rejected=True,
                wrong_request_rejected=True, student_assets_mismatch_detected=True, temporary_removed=True)


def observe(root, lab, edition, target):
    assert target == "ubuntu-amd64" and os.getuid() == os.geteuid() == 1000
    assert not os.path.lexists("/var/run/docker.sock") and len(Path("/proc/net/route").read_text().splitlines()) == 1
    assert root.parent.parent == Path("/tmp") and root.name == "trial" and root.parent.name.startswith("ag-package-")
    deploy = sys.modules["deploy"]
    assert Path(deploy.__file__).resolve() == root.parent / "source/scripts/deploy/deploy.py"
    os.environ.update(NEXT_TELEMETRY_DISABLED="1", NODE_ENV="production")
    profile = configure(root, deploy, edition)
    python = root / ".venv/bin/python"
    denied = check_startup(root, python)
    _schema(root)
    ca = profile["tls_certificate"]
    seen = set()
    with TemporaryDirectory(prefix="ag-seats-") as tmp, ExitStack() as stack:
        base = Path(tmp).resolve(strict=True)
        service = stack.enter_context(child([python, "-IB", "-c", COMPONENTS], root))
        command = ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "18082"]
        proxy = stack.enter_context(child(["/usr/sbin/nginx", "-e", "stderr", "-p", str(root) + "/",
                                           "-c", root / "config/nginx.conf", "-g", "daemon off; master_process off;"], root))
        tls = ssl.create_default_context(cafile=ca)
        with child(command, root / "source/web") as web:
            http = readiness(deploy, profile, (service, web, proxy))
            https = readiness(deploy, profile, (service, web, proxy), tls)
            good = dict.fromkeys(http, "ok")
            assert len(good) == 8
            args = lab, root, profile, edition, target, base
            _, _, pin = _diagnose(*args, "untrusted", http)
            rounds, request, initial = _diagnose(*args, "initial", http)
            assert initial == pin
            result = _seats(base, request, ca, good, seen)
        stopped, _, failed = _diagnose(*args, "stopped", http)
        degraded = deploy.readiness(profile, external=True, tls_context=tls)
        assert degraded == dict(https, next=False, instructor_portal=False, student_portal=False), degraded
        down = dict(good, next="response", instructor_portal="response", student_portal="response")
        _station(base / "interrupted", request, "A", seen, ca=ca, expected=down)
        with child(command, root / "source/web") as restarted:
            assert readiness(deploy, profile, (service, restarted, proxy), tls) == https
            healthy, fresh, repaired = _diagnose(*args, "recovered", http)
            assert healthy == rounds and fresh != request and failed == repaired == pin
            for key in ("A", "B"):
                _station(base / ("repaired-" + key), fresh, key, seen, ca=ca, expected=good)
    assert len(seen) == 7 and not base.exists()
    _schema(root)
    return dict(edition=edition, http=http, https=https, lab=result, portal_check=rounds, untrusted_tls_rejected=True,
                stopped=stopped, degraded=degraded, recovered=True, requested_web_exits=[web.returncode, restarted.returncode],
                startup_denied=denied, synthetic_google_config=edition == "google", servers_stopped=True,
                deadlines=dict(schema=29, room_blocked=["untrusted", "stopped"], seat_during_outage=down,
                               recovered_seats=["A", "B"], distinct_results=len(seen), fresh_request=True,
                               stable_installed_inventory=True))
