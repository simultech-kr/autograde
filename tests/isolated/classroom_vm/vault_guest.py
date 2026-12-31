"""Extend the disposable emergency transfer trial with a live systemd backup.

Only A sees the backup service. B receives the same four private files and
test login as in the emergency trial. The two separately mounted tmpfs volumes
model independent storage, not remote durability or a real school network.
"""
from hashlib import sha256


TOOL = "Autograde-Vault-f199b2ad85c3.pyz"
EVENTS = [
    ["installing", "installed", "guarded", "first-ready", "graded-60", "stopped", "blocked-service",
     "blocked-archive", "vault-live", "blocked-storage", "timer-started", "portal-resumed",
     "vault-verified", "checked-source", "sealed"],
    ["pending", "blocked-reserve", "blocked-closure", "rehearsed", "blocked-review-missing",
     "blocked-review-mismatch", "restored", "verified", "ready", "graded-100", "stopped", "backed-up"],
]


_TOOLS = r'''
VAULT_TOOL = Path(SCRIPT).parent / "Autograde-Vault-f199b2ad85c3.pyz"
SETUP = HOME / ".autograde-vault"
STORE = Path("/mnt/school")
LEDGER = Path("/mnt/ledger")
DEVICE = Path("/mnt/backup-device")
JOB = "autograde-vault@ubuntu.service"
TIMER = "autograde-vault@ubuntu.timer"
SAFE_FAILURES = PUBLIC_ERRORS | frozenset(("storage copy capacity window unit health ledger configuration "
                                           "schedule stale work queued missing unavailable").split())


def failure(response):
    code = response.get("error") if type(response) is dict else None
    return code if type(code) is str and code in SAFE_FAILURES else "unexpected"


def vault_cli(*args, deny=False, unit=False):
    job = subprocess.run([*USER, PY, "-ISB", VAULT_TOOL, *args], cwd=HOME,
                         stdin=subprocess.DEVNULL, capture_output=True, timeout=200)
    if unit:
        if job.returncode or not (0 < len(job.stdout) <= 16384):
            raise ValueError("Unexpected unit generation result")
        return job.stdout
    try:
        reply = json.loads(job.stdout) if len(job.stdout) < 65536 else None
    except ValueError:
        reply = None
    if (type(reply) is not dict or bool(job.returncode) != deny or reply.get("ok") is not (not deny)):
        phase = args[0] if args[0] in ("configure", "verify", "status") else "unknown"
        print("Vault trial", phase, failure(reply), flush=True)
        raise ValueError("Unexpected vault result")
    return reply


def fail_service(phase):
    try:
        reason = failure(json.loads(private_bytes(SETUP / "attempt.json")))
    except (OSError, ValueError, AssertionError):
        reason = "missing"
    state = system("show", JOB, "-p", "ActiveState,Result,ExecMainStatus")
    print("Scheduled vault", phase, reason, state, flush=True)
    raise ValueError("The timer did not complete a backup")


def enrollments():
    # Read the actual course under the installation owner. No identifiers
    # leave the read-only query, even on an unsuccessful test.
    inspect = """from pathlib import Path
import json, sqlite3, hashlib, sys
course = json.loads(Path('.boot-lesson.json').read_bytes())['course']
with sqlite3.connect(Path(sys.argv[1]).as_uri()+'?mode=ro', uri=True) as db:
    rows = db.execute('SELECT student_id FROM platform_enrollments WHERE course_key=? AND active=1 '
                      'ORDER BY student_id', (course,)).fetchall()
    assert len(rows) == 2 and len(set(rows)) == 2
    print(hashlib.sha256(repr(rows).encode()).hexdigest())
"""
    result = run(*USER, PY, "-ISB", "-c", inspect, DATA / "state.sqlite3")
    assert len(result) == 64
    return result


def mount_storage():
    # Unmounting STORE exposes an empty private folder on the local device,
    # with the correct owner and permissions but no external mount identity.
    for root in (DEVICE, LEDGER, STORE):
        root.mkdir(mode=0o700)
        os.chown(root, 1000, 1000)
        if root != STORE:
            run("mount", "-t", "tmpfs", "-o", "mode=0700,uid=1000,gid=1000,nodev,nosuid,noexec,size=2G",
                "tmpfs", root)
    run("mount", "--bind", DEVICE, STORE)
    assert len({p.stat().st_dev for p in (ROOT, STORE, LEDGER)}) == 3


def install_schedule(at):
    vault_cli("configure", "--storage", STORE, "--ledger", LEDGER, "--at", at, "--confirm-interruption")
    units = Path("/etc/systemd/system")
    for kind, options in (("service", ()), ("timer", ("--at", at))):
        name = "autograde-vault@." + kind
        body = vault_cli("unit", "--kind", kind, *options, unit=True)
        # Never install an editable, user-supplied service file as root.
        assert body == private_bytes(SETUP / name)
        with (units / name).open("xb") as out:
            out.write(body)
            os.fchmod(out.fileno(), 0o644)
    system("daemon-reload")
    run("systemd-analyze", "verify", JOB, TIMER)
    assert at in system("show", TIMER, "-p", "TimersCalendar", "--value")


def vault_job():
    system("enable", "--now", UNIT)
    health("dedicated")
    previous, roster = show("MainPID"), enrollments()
    assert int(previous) > 1
    mount_storage()
    # Allow 25–85 s for the deliberate preflight refusal and reattachment.
    # Exercise the actual daily UTC calendar without a timer override.
    install_schedule(time.strftime("%H:%M", time.gmtime(time.time() + 85)))
    mark("vault-live")
    run("umount", STORE)
    assert STORE.stat().st_dev == ROOT.stat().st_dev and not list(STORE.iterdir())
    run("systemctl", "start", JOB, deny=True)
    health("dedicated")
    try:
        assert failure(json.loads(private_bytes(SETUP / "attempt.json"))) == "storage"
    except (OSError, ValueError, AssertionError):
        fail_service("disconnected")
    assert show("MainPID") == previous and not list(STORE.iterdir())
    assert not list(LEDGER.glob("*.json")) and not os.path.lexists(SETUP / "pending")
    assert not os.path.lexists("/run/autograde-vault-ubuntu.resume")
    mark("blocked-storage")
    run("mount", "--bind", DEVICE, STORE)
    system("reset-failed", JOB)
    system("enable", "--now", TIMER)
    mark("timer-started")
    deadline = time.monotonic() + 750
    while time.monotonic() < deadline:
        state = system("show", JOB, "-p", "ActiveState", "--value")
        if state == "failed":
            fail_service("timer")
        if state == "inactive" and show("MainPID") not in ("0", previous) and show("ActiveState") == "active":
            break
        time.sleep(.4)
    else:
        fail_service("timeout")
    assert system("show", TIMER, "-p", "LastTriggerUSecMonotonic", "--value") not in ("", "0", "n/a")
    assert system("show", JOB, "-p", "Result", "--value") == "success"
    health("dedicated")
    assert enrollments() == roster
    assert not os.path.lexists("/run/autograde-vault-ubuntu.resume") and not os.path.lexists(SETUP / "pending")
    mark("portal-resumed")
    receipt = vault_cli("status")
    snapshot = receipt["snapshot_id"]
    from re import fullmatch
    assert fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}", snapshot)
    assert fullmatch(r"[0-9a-f]{32}", receipt["store_id"])
    ledger = json.loads(private_bytes(LEDGER / (snapshot + ".json")))
    assert ledger["snapshot_id"] == snapshot
    generation = STORE / snapshot
    assert generation.stat().st_dev == STORE.stat().st_dev and generation.resolve(strict=True) == generation
    files = {"archive.tar.gz": "archive_sha256", "source.json": "source_sha256",
             "closure.json": "closure_sha256", "reserve.json": "report_sha256"}
    assert {p.name for p in generation.iterdir()} == set(files)
    for filename, key in files.items():
        assert sha256(private_bytes(generation / filename)).hexdigest() == ledger[key] == receipt[key]
    options = ("verify", "--storage", STORE, "--store-id", receipt["store_id"], "--root", ROOT,
               "--snapshot-id", snapshot, "--reserve-sha256")
    vault_cli(*options, "0"*64, deny=True)
    verified = vault_cli(*options, ledger["report_sha256"])
    assert verified["report_sha256"] == ledger["report_sha256"]
    mark("vault-verified")
    system("disable", "--now", TIMER)
    system("disable", "--now", UNIT)
    assert show("ActiveState") == "inactive" and not control("status")["running"]
    return generation, ledger


'''


_SOURCE = r'''    generation, ledger = vault_job()
    pin, proof = ledger["archive_sha256"], ledger["source_sha256"]
    for label, name, expected in (("[report] source", "source.json", proof),
                                  ("[recovery] reserve", "reserve.json", ledger["report_sha256"])):
        raw = private_bytes(generation / name)
        assert len(raw) < 3800 and raw.endswith(b"\n") and raw.count(b"\n") == 1
        assert sha256(raw).hexdigest() == expected
        print(label, expected, raw[:-1].decode("ascii"), flush=True)
        if name == "source.json":
            mark("checked-source")
    data = BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as t:
        for name in ("archive.tar.gz", "source.json", "closure.json", "reserve.json", "lesson.json"):
            obj = HANDOVER if name == "lesson.json" else generation / name
            assert obj.is_file() and not obj.is_symlink()
            t.add(obj, arcname=name, recursive=False)
'''


def adapt(controller_bytes: bytes, edition: str) -> bytes:
    """Bind the additional tool and replace only the reviewed manual source capture."""
    text = controller_bytes.decode()
    start = text.index('    _, proof = check("source", archive, pin)')
    end = text.index('    payload = data.getvalue()', start)
    if (sha256(text[start:end].encode()).hexdigest() != "7ec129ee4decd69f8d3ec0a0092c6035dcb524b05d415aa7ad4332851977c178"
            or edition not in ("standard", "google") or f'ROOT = HOME / "server-{edition}"' not in text
            or f"'{TOOL}': " not in text or text.count('def first():') != 1
            or text.count('    Path(SCRIPT).parent.mkdir(mode=0o755)') != 1):
        raise ValueError("일정 시험용 가상 서버 입력과 기존 비상 복구 절차를 확인하세요.")
    text = (text[:start] + _SOURCE + text[end:]).replace("def first():", _TOOLS + "def first():")
    text = text.replace("    Path(SCRIPT).parent.mkdir(mode=0o755)", '''    if not PRIOR:
        targets[VAULT_TOOL.name] = VAULT_TOOL
    Path(SCRIPT).parent.mkdir(mode=0o755)''')
    raw = text.encode()
    if len(raw) > 65536:
        raise ValueError("가상 서버 시험 코드가 입력 한도를 초과했습니다.")
    compile(raw, "controller.py", "exec", dont_inherit=True)
    return raw
