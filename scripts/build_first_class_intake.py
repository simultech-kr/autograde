"""Prepare the first-class IT desk from approved verifier and recovery media. Never issue a ZIP."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_first_class_recovery as recovery, build_guided_delivery as guided
from scripts import build_publication_handoff as classroom
from scripts import first_class_receiving as receiving
from scripts.institution_receiving.receive import _directory, _write, destination
from scripts.portal_installer import first_class_intake as guide
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import COURSE, FIRST_CLASS, resolve

PROFILE = resolve(FIRST_CLASS)
FOLDER = f"Autograde-Ubuntu-Intake-{FIRST_CLASS}"
RECOVERY = f"Autograde-Ubuntu-Recovery-{FIRST_CLASS}"
RECOVERY_PIN = "dc8cbf1dcc474554034a5193960ded9ed4d828de7377edce55ca5c3f542dd05d"
PROBE = "ubuntu_course_preflight.py"
IDENTITY = "Autograde-Installation-Info.py"
ERROR = "같은 판의 검증 도구와 복구 기록, 파일 목록과 경로를 확인하세요."

# Mirror the recovery check's unprivileged systemctl query without contacting
# a deployed unit. A running PID 1 alone does not establish that D-Bus works.
_SYSTEM_BUS = '''def _system_bus():
    if os.getuid() != os.geteuid() or os.geteuid() == 0:
        return "sudo 없이 설치 전용 일반 계정으로 점검하세요."
    missing = "시스템 D-Bus 소켓이 없습니다. 전산 담당자에게 systemd와 시스템 D-Bus 상태 확인을 요청하세요."
    denied = "설치 계정의 시스템 D-Bus 및 systemctl 조회 권한을 전산 담당자와 확인하세요."
    try:
        if not stat.S_ISSOCK(os.lstat("/run/dbus/system_bus_socket").st_mode):
            return missing
    except PermissionError:
        return denied
    except OSError:
        return missing
    try:
        result = subprocess.run(["/usr/bin/systemctl", "show", "autograde-intake-probe.service",
                                 "--property=LoadState,ActiveState,MainPID,UnitFileState"],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
                                env={"PATH": "/usr/bin:/bin", "LANG": "C"}, cwd="/")
    except subprocess.TimeoutExpired:
        return "systemctl 조회가 20초 안에 끝나지 않았습니다. 시스템 D-Bus 응답 상태를 확인하세요."
    except PermissionError:
        return denied
    except (OSError, ValueError, subprocess.SubprocessError):
        return "전산 담당자와 /usr/bin/systemctl 설치 및 시스템 D-Bus 연결 상태를 확인하세요."
    if result.returncode != 0 or result.stderr:
        return denied
    # systemctl can omit an empty property. Reject duplicated, unexpected or
    # incomplete fields and any existing unit bearing the probe name.
    expected = ["ActiveState=inactive", "LoadState=not-found", "MainPID=0"]
    if sorted(result.stdout.splitlines()) not in (expected, expected + ["UnitFileState="]):
        return "systemctl 응답을 확인할 수 없습니다. 전산 담당자에게 모의 서비스 이름과 시스템 D-Bus 점검을 요청하세요."
    return ""


'''


# Recovery compares the original and replacement hosts. Only report whether
# this account can safely read a complete ID, never the value or its digest.
_MACHINE_ID = r'''MACHINE_ID = Path("/etc/machine-id")


def _machine_id():
    if os.getuid() != os.geteuid() or os.geteuid() == 0:
        return "sudo 없이 설치 전용 일반 계정으로 점검하세요."
    issue = "전산 담당자에게 /etc/machine-id의 형식과 설치 계정의 읽기 권한을 확인해 달라고 요청하세요."
    try:
        before = MACHINE_ID.lstat()
        if (not stat.S_ISREG(before.st_mode) or before.st_size not in (32, 33)
                or MACHINE_ID.resolve(strict=True) != MACHINE_ID):
            return issue
        fd = os.open(MACHINE_ID, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            if _stamp(before) != _stamp(os.fstat(fd)):
                return issue
            body = os.read(fd, 34)
            if (len(body) != before.st_size or not re.fullmatch(rb"[0-9a-f]{32}\n?", body)
                    or body[:32] == b"0" * 32 or _stamp(before) != _stamp(os.fstat(fd))
                    or _stamp(before) != _stamp(MACHINE_ID.lstat())):
                return issue
        finally:
            os.close(fd)
    except (OSError, RuntimeError, ValueError):
        return issue
    return ""


'''


def _orders(raw):
    """All four combinations must come from the independent, reviewed ZIP catalog."""
    rows = {}
    data = json.loads(raw)
    for edition in classroom.EDITIONS:
        for arch in classroom.ARCHES:
            name = classroom.filename(edition, arch, release=FIRST_CLASS)
            row = classroom.trust._select(raw, name, "institution")
            _require(row["release"] == FIRST_CLASS and "chunks" in row, ERROR)
            rows[edition, arch] = row
    _require(data["production_approved"] is False and len(rows) == len(data["artifacts"]) == 4, ERROR)
    return rows


def _probe(rows):
    # Preserve the earlier probe and its checks. Add the recovery requirement
    # only to the first-class copy after confirming its template fingerprint.
    original = _read(ROOT / "scripts" / PROBE, 32768)
    _require(sha256(original).hexdigest() == guided.PINS[PROBE], ERROR)
    lines = [f'    ("{ed}", "{cpu}"): ({row["size"]}, "{row["sha256"]}"),\n'
             for (ed, cpu), row in rows.items()]
    text = guided._specialize(original.decode(), "KITS = {\n", lines)
    _require(text.count(COURSE) == 2, ERROR)
    text = text.replace(COURSE, FIRST_CLASS)
    helper = "def check(archive=None, disk_dir=Path(\".\")):"
    marker = "        tools = _tools(archive)"
    _require(text.count(helper) == text.count(marker) == 1, ERROR)
    text = text.replace(helper, _SYSTEM_BUS + _MACHINE_ID + helper).replace(
        marker, '        add("system_bus", "복구 준비 · systemd와 시스템 D-Bus", _system_bus())\n'
                '        add("machine_id", "복구 준비 · 서버 식별 정보", _machine_id())\n' + marker)
    compile(text, PROBE, "exec", dont_inherit=True)
    return text.encode()


def _recovery(folder):
    files = {name: _read(folder / name, 1 << 20)
             for name in (recovery.SETUP, recovery.NAME, "README.md", "SHA256SUMS")}
    sums = classroom.shared._sums({k: sha256(v).hexdigest() for k, v in files.items() if k != "SHA256SUMS"})
    _require(sums == files["SHA256SUMS"] and sha256(sums).hexdigest() == RECOVERY_PIN, ERROR)
    recovery._compare(folder, files)
    return files


def contents(media):
    """Only the two small approved folders are needed. No grading data, credentials or server ZIP."""
    classroom.shared._folder(media)
    catalog = media / PROFILE.catalog
    raw = _read(catalog / "delivery.json", 65536)
    verified = classroom._approved_files(raw, PROFILE)
    classroom.shared._verify_catalog(catalog, verified)
    rows = _orders(raw)
    safety = _recovery(media / RECOVERY)
    files = {key: verified[key] for key in ("VERIFY.html", "Verify.pyz", "delivery.json")}
    files[PROBE] = _probe(rows)
    files[IDENTITY] = guided.identity(release=FIRST_CLASS)
    files["START.html"] = guide.render(rows, PROFILE, RECOVERY_PIN)
    signed = receiving.companion(raw, rows)
    _require(set(signed) == {"Classroom.pyz", "handover.html"}, ERROR)
    files.update(signed)
    files.update({"recovery/" + name: body for name, body in safety.items()})
    files["SHA256SUMS"] = classroom.shared._sums({k: sha256(v).hexdigest() for k, v in files.items()})
    return files


def _compare(target, files):
    names = {name for name in files if "/" not in name} | {"recovery"}
    before = _directory(target, names, "recovery")
    _require({p.name for p in target.iterdir()} == names, ERROR)
    for key in names - {"recovery"}:
        _require(_read(target / key, len(files[key])) == files[key], ERROR)
    recovery._compare(target / "recovery", {name.split("/")[1]: body for name, body in files.items() if "/" in name})
    _require(_directory(target, names, "recovery") == before, ERROR)


def publish(media, target, *, verify=False):
    files = contents(media)
    if not verify:
        classroom._new(media, target, media / RECOVERY)
        with destination(target, media / PROFILE.catalog) as stage:
            (stage / "recovery").mkdir(mode=0o700)
            for name, body in files.items():
                _write(stage / name, body)
            _compare(stage, files)
    _compare(target, files)
    return {"release": FIRST_CLASS, "production_approved": False, "orders_created": 0,
            "sha256sums": sha256(files["SHA256SUMS"]).hexdigest(), "recovery_sha256sums": RECOVERY_PIN,
            "bytes": sum(map(len, files.values()))}


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True, action="append")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path, action="append")
    mode.add_argument("--verify", type=_cli_path, action="append")
    options = parser.parse_args()
    paths = options.output or options.verify
    if len(paths) != 1 or len(options.media) != 1:
        parser.error("각 경로는 한 번씩만 지정하세요.")
    os.umask(0o077)
    try:
        report = publish(options.media[0], paths[0], verify=bool(options.verify))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{ERROR} ({type(exc).__name__})\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
