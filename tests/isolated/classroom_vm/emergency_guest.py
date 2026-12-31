"""Adapt the two disposable Ubuntu guests to loss of the original classroom disk.

The old source checks still run on A. B gets the approved backup, three private
records and the synthetic test login only. No source tree is made available for
the rehearsal, restoration or verification. The same guarded guest program runs
on either machine, with the base controller binding the whole input by hash.
"""
from hashlib import sha256


TOOL = "Autograde-Recovery-f199b2ad85c3.pyz"
EVENTS = [
    ["installing", "installed", "guarded", "first-ready", "graded-60", "stopped", "blocked-service",
     "blocked-archive", "checked-source", "sealed"],
    ["pending", "blocked-reserve", "blocked-closure", "rehearsed", "blocked-review-missing",
     "blocked-review-mismatch", "restored", "verified", "ready", "graded-100", "stopped", "backed-up"],
]

# This code is injected into the isolated guest only. Never execute a recovery
# command or read personal information in the host's evidence verifier.
_TOOLS = r'''
RECOVERY = HOME / "Autograde-Recovery-f199b2ad85c3.pyz"
REPORTS = {"reserve": "reserve.json", "rehearse": "rehearsal.json", "restore": "restored.json",
           "verify": "restored.json"}
PUBLIC_ERRORS = frozenset(("owner service stopped release settings engine machine report stage archive clock "
                           "access history backup changed copy layout edition grades materials exams results "
                           "content publication reserve closure source vault review rehearsal restore restored "
                           "verify timestamp destination busy arguments runtime pending configuration").split())


def private_bytes(path):
    meta = path.lstat()
    assert path.is_file() and not path.is_symlink() and meta.st_nlink == 1 and meta.st_uid == 1000
    assert meta.st_mode & 0o777 == 0o600
    return path.read_bytes()


def fingerprint(name):
    return sha256(private_bytes(VAULT / name)).hexdigest()


def recover(phase, archive, pin, source, *options, expect=None):
    report = VAULT / REPORTS[phase]
    assert fingerprint("source.json") == source
    if phase != "verify":
        assert not os.path.lexists(report)
    args = [*USER, PY, "-ISB", RECOVERY, phase, "--root", ROOT, "--archive", archive,
            "--sha256", pin, "--vault", VAULT, "--source-sha256", source, *options]
    # Keep all raw subprocess output private. Even negative probes must return
    # the exact structured refusal and leave the pending installation empty.
    proc = subprocess.run(args, stdin=subprocess.DEVNULL, cwd=HOME, capture_output=True, timeout=900)
    try:
        reply = json.loads(proc.stdout) if len(proc.stdout) <= 16384 else None
    except ValueError:
        reply = None
    code = reply.get("error") if type(reply) is dict else None
    if (type(reply) is not dict or bool(proc.returncode) != (expect is not None)
            or reply.get("ok") is not (expect is None) or code != expect):
        print("Recovery trial", code if type(code) is str and code in PUBLIC_ERRORS else "unexpected", flush=True)
        raise ValueError("Unexpected recovery result")
    if expect:
        assert reply["ok"] is False and reply["error"] == expect
        assert not os.path.lexists(report) and not any(DATA.iterdir()) and control("status")["restore_pending"]
        return
    assert reply["ok"] is True and reply["phase"] == phase and reply["production_approved"] is False
    assert reply["archive_sha256"] == pin and reply["source_sha256"] == source
    assert reply["closure_sha256"] == fingerprint("closure.json")
    body = private_bytes(report)
    assert len(body) < 3800 and body.endswith(b"\n") and body.count(b"\n") == 1
    assert sha256(body).hexdigest() == reply["report_sha256"]
    assert body == (json.dumps(json.loads(body), sort_keys=True, separators=(",", ":")) + "\n").encode()
    print("[recovery]", phase, reply["report_sha256"], body[:-1].decode("ascii"), flush=True)
    return reply


'''

_SOURCE = '''    record = recover("reserve", archive, pin, proof)
    assert record["snapshot_id"] == json.loads(private_bytes(VAULT / "reserve.json"))["snapshot_id"]
    # The synthetic credentials stay on the private input and output disks.
    data = BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as t:
        for obj, name in ((archive, "archive.tar.gz"), (VAULT / "source.json", "source.json"),
                          (VAULT / "closure.json", "closure.json"), (VAULT / "reserve.json", "reserve.json"),
                          (HANDOVER, "lesson.json")):
            assert obj.is_file() and not obj.is_symlink()
            t.add(obj, arcname=name, recursive=False)
'''

_TARGET = '''    # Only these five regular files may cross the machine boundary. Never
    # load an archive member as a script or use a member name as a directory.
    script = """import os,tarfile
from pathlib import Path
os.umask(0o077)
with tarfile.open('transfer.tar.gz', 'r:gz') as t:
    files = t.getmembers()
    assert len(files) == 5 and sum(m.size for m in files) < (64 << 20)
    assert all(m.isreg() and m.size > 0 for m in files)
    assert {m.name for m in files} == {'archive.tar.gz','source.json','closure.json','reserve.json','lesson.json'}
    t.extractall('transfer', filter='data')
Path('transfer/lesson.json').rename('.boot-lesson.json')
"""
    run(*USER, PY, "-ISB", "-c", script, report=True)
    assert {p.name for p in VAULT.iterdir()} == {"archive.tar.gz", "source.json", "closure.json", "reserve.json"}
    archive = VAULT / "archive.tar.gz"
    pin, source = PRIOR["archive"], PRIOR["proof"]
    assert sha256(archive.read_bytes()).hexdigest() == pin
    # The synthetic transport is bound to the source VM by the input pin
    # verified in write_input(). Institutions keep these pins separately.
    reserve, closure = fingerprint("reserve.json"), fingerprint("closure.json")
    meta = json.loads(private_bytes(VAULT / "reserve.json"))
    from datetime import datetime
    created = datetime.fromisoformat(meta["created_at"])
    assert created.tzinfo is not None
    delay = created.timestamp() - time.time()
    assert delay < 120
    if delay > 0:
        print("Waiting for the offline clock", round(delay), flush=True)
        time.sleep(delay + 1)
    common = (archive, pin, source)
    def pins(reserve_pin, closure_pin):
        return (*common, "--reserve-sha256", reserve_pin, "--closure-sha256", closure_pin)
    recover("rehearse", *pins("0"*64, closure), expect="reserve")
    mark("blocked-reserve")
    recover("rehearse", *pins(reserve, "0"*64), expect="closure")
    mark("blocked-closure")
    inputs = pins(reserve, closure)
    trial = recover("rehearse", *inputs)
    assert trial["access_review_required"] is True and not any(DATA.iterdir()) and control("status")["restore_pending"]
    snapshot = trial["snapshot_id"]
    assert snapshot == meta["snapshot_id"]
    mark("rehearsed")
    approved = (*inputs, "--rehearsal-sha256", trial["report_sha256"])
    recover("restore", *approved, "--confirm-changes-reviewed", expect="review")
    mark("blocked-review-missing")
    wrong = snapshot[:-1] + ("0" if snapshot[-1] != "0" else "1")
    recover("restore", *approved, "--confirm-changes-reviewed", "--confirm-access-review", wrong, expect="review")
    mark("blocked-review-mismatch")
    restored = recover("restore", *approved, "--confirm-changes-reviewed", "--confirm-access-review", snapshot)
    assert restored["access_review_confirmed"] is True and restored["snapshot_id"] == snapshot
    status = control("status")
    assert not status.get("restore_pending") and not status["running"] and (DATA / "state.sqlite3").is_file()
    mark("restored")
    files = {p.name: p.stat() for p in VAULT.iterdir()}
    checked = recover("verify", *approved, "--restored-sha256", restored["report_sha256"])
    assert checked["report_sha256"] == restored["report_sha256"] and checked["snapshot_id"] == snapshot
    assert set(files) == {p.name for p in VAULT.iterdir()}
    for name, obj in files.items():
        current = (VAULT / name).stat()
        assert os.path.samestat(current, obj) and current.st_mtime_ns == obj.st_mtime_ns
    assert not control("status")["running"]
    mark("verified")
'''


def adapt(controller_bytes: bytes, edition: str) -> bytes:
    """Refuse drift in the old guest's removed transfer and reference-check blocks."""
    text = controller_bytes.decode("utf-8")

    def change(original, replacement):
        nonlocal text
        if text.count(original) != 1:
            raise ValueError("기존 가상 서버 시험 코드의 복원 절차를 확인하세요.")
        text = text.replace(original, replacement)

    def substitute(start, end, pin, replacement):
        first = text.index(start)
        block = text[first:text.index(end, first) + len(end)]
        if sha256(block.encode()).hexdigest() != pin:
            raise ValueError("기존 가상 서버 시험 코드의 전송 구간이 변경됐습니다.")
        change(block, replacement)

    if (edition not in ("standard", "google") or f'ROOT = HOME / "server-{edition}"' not in text
            or f"'{TOOL}': " not in text):
        raise ValueError("설치판과 복구 도구를 확인하세요.")
    change('REF = VAULT / "reference"\n', '')
    change('    if phase == "target":\n        args += ["--reference", REF]\n', '    assert phase == "source"\n')
    change('def first():\n', _TOOLS + 'def first():\n')
    substitute('    # The synthetic PIN does not appear', '            t.add(obj, arcname=name)\n',
               "6888eff2692da2f50c6ae74d955bd6c4a77e57887c087a132d881c7541acc3f4", _SOURCE)
    substitute('    # Extract as the unprivileged', '    check("restored", archive, pin, receipt)\n',
               "1674d7c930cdf1fd86229960a7ed9efead3a27d4edb523d8013c522abc97231c", _TARGET)
    if ("--reference" in text or "--compare-data-root" in text or "REF " in text
            or text.count('"configure-google"') != int(edition == "google")):
        raise ValueError("원본 사본 경로와 교체 서버 구성을 확인하세요.")
    raw = text.encode()
    if len(raw) > 65536:
        raise ValueError("가상 서버 시험 코드가 입력 한도를 초과했습니다.")
    compile(raw, "controller.py", "exec", dont_inherit=True)
    return raw
