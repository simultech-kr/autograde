"""Added only to the isolated Ubuntu observer. No server files or imports reach the seats."""
from hashlib import sha256
from tempfile import TemporaryDirectory


def _encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _run(folder, *cmd, ca=None):
    env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME=str(folder.parent))
    if ca:
        env["SSL_CERT_FILE"] = ca
    return subprocess.run(["/usr/bin/python3.12", "-ISB", *cmd], cwd=folder, env=env, capture_output=True,
                          stdin=subprocess.DEVNULL, timeout=280)


def _row(proc, expected, stage):
    # Never pass diagnostic text, addresses or directories through to the host.
    assert proc.returncode == expected, (stage, proc.returncode, len(proc.stdout), len(proc.stderr))
    assert len(proc.stdout) < 4096 and proc.stdout.count(b"\n") == 1
    row = json.loads(proc.stdout)
    assert _encoded(row) == proc.stdout and row["production_approved"] is False
    return row


def _station(folder, request, key, seen, *, ca, expected, override=None):
    folder.mkdir(mode=0o700)
    (folder / "Seat.pyz").write_bytes(b64decode(SEAT, validate=True))
    (folder / "room.json").write_bytes(request)
    assert set(os.listdir(folder)) == {"Seat.pyz", "room.json"}
    digest = sha256(request).hexdigest()
    if override:
        proc = _run(folder, "Seat.pyz", key, "--match", override, ca=ca)
        assert proc.returncode == 2 and not proc.stdout and set(os.listdir(folder)) == {"Seat.pyz", "room.json"}
        return
    passed = all(v == "ok" for v in expected.values())
    proc = _run(folder, "Seat.pyz", key, "--match", digest, ca=ca)
    row = _row(proc, int(not passed), "seat " + folder.name)
    assert row["checks"] == expected, folder.name
    assert set(row) == {"schema", "room", "seat", "os", "run", "checked_at", "checks", "ok", "production_approved"}
    assert row["schema"] == "autograde.seat-result.v1" and row["os"] == "linux"
    assert row["room"] == digest and row["ok"] is passed and row["seat"] == key
    assert re.fullmatch("[a-f0-9]{32}", row["run"]) and row["run"] not in seen
    seen.add(row["run"])
    name = "seat-" + key + "-" + row["run"] + ".json"
    assert set(os.listdir(folder)) == {"Seat.pyz", "room.json", name}
    assert (folder / name).read_bytes() == proc.stdout
    return row["checks"]


def lab_trial(root, profile, edition, target, http):
    ca = profile["tls_certificate"]
    good = dict.fromkeys(http, "ok")
    assert len(good) == 8
    ticket = secrets.token_hex(16)
    with TemporaryDirectory(prefix="ag-lab-") as tmp:
        base = Path(tmp).resolve(strict=True)
        tool = base / "lab"
        output = base / "reports"
        tool.mkdir(mode=0o700)
        (tool / "Lab.pyz").write_bytes(b64decode(LAB, validate=True))
        proc = _run(tool, "Lab.pyz", "--expect", edition, "--target", target, "--ticket", ticket,
                    "--root", root, "--save", output, ca=ca)
        row = _row(proc, 0, "lab")
        assert row["ticket"] == ticket and row["target"] == target and row["edition"] == edition
        assert row["release"] == "3405e7cc80d5" and row["scope"] == "live" and row["ok"] is True
        assert row["installation"] == row["packages"] == "verified"
        assert row["portal"] == "ok" and row["routes"] == "passed" and row["https"] == row["internal"] == []
        assert set(os.listdir(output)) == {"report.json", "room.json", "review.json", "installed.cdx.json"}
        assert (output / "report.json").read_bytes() == proc.stdout
        assert all(not p.is_symlink() and p.is_file() and p.stat().st_mode & 0o077 == 0 for p in output.iterdir())
        request = (output / "room.json").read_bytes()
        assert sha256(request).hexdigest() == row["room"]
        room = json.loads(request)
        assert set(room) == {"schema", "web_url", "api_url", "release", "edition", "ticket",
                             "target", "checked_at", "assets"}
        assert all(room[k] == row[k] for k in ("release", "edition", "ticket", "target", "checked_at"))
        assert all(profile[k] == room[k] and room[k] not in proc.stdout.decode() for k in ("web_url", "api_url"))
        seen = set()
        results = {key: _station(base / key, request, key, seen, ca=ca, expected=good) for key in ("A", "B")}
        _station(base / "untrusted", request, "B", seen, ca=None, expected=dict.fromkeys(good, "tls"))
        changed = room["assets"]["student"] = "0" * 64
        assert changed not in json.loads(request)["assets"].values()
        other = _encoded(room)
        _station(base / "different-request", other, "A", seen, ca=ca, expected=None, override=row["room"])
        _station(base / "different-assets", other, "A", seen, ca=ca,
                 expected=dict(good, student_portal="assets"))
        assert len(seen) == 4
    assert not base.exists()
    return dict(installation=row["installation"], packages=row["packages"], routes=row["routes"],
                room_matches_report=True, seats=results, distinct_results=len(seen), untrusted_tls_rejected=True,
                wrong_request_rejected=True, student_assets_mismatch_detected=True, temporary_removed=True)
