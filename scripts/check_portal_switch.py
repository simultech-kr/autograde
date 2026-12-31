"""Offline metadata and source inspection for the institution .62 ↔ .63 switch.

Run this standalone file with python3.12 -ISB. Never import the installation,
open the data store, create a lock, repair the journal or start a service.
"""
import argparse
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys


# The release_id uses json.dumps(sort_keys=True), including its normal spaces.
# These are the complete source manifest fingerprints, not the tarball digests.
MANIFESTS = {
    ("standard", 62): "70a5d80a1dfbfc56c262e28f11c03c960e51822aa3add29a016dfb59007183fa",
    ("google", 62): "057eaf00ae1037544dd4c0ec0b58ee570d8386fe95c92f1852c5698854f81dd2",
    ("standard", 63): "da850dfcf51f0afd34dd5314b3aa463dd239fb98086c4bda278d432a35fcf759",
    ("google", 63): "3812b5e87ba75e53d943611739998086e042d806ed9e9e3d62ba8a89f3af0afa",
}
TRANSITION = {62: "portal-r10.49.63-r10.49.62", 63: "portal-r10.49.62-r10.49.63"}
SUPPORT = {
    "path": "설치 소유자로 실행하고 설치 폴더의 실제 절대 경로와 접근 권한을 확인하세요.",
    "profile": "기관 설치의 deployment.json과 설치 위치, 계정 방식을 확인하세요.",
    "record": "설치 기록 또는 버전이 일치하지 않습니다. 원본과 백업을 그대로 보존하세요.",
    "journal": "전환 기록과 프로그램 위치가 일치하지 않습니다. 복구를 실행하지 말고 지원 담당자에게 문의하세요.",
    "source": "설치 원본의 누락이나 변경이 감지됐습니다. 프로그램을 실행하지 말고 원본을 확인하세요.",
    "changed": "검사 중 설치 내용이 바뀌었습니다. 진행 중인 작업이 끝난 뒤 다시 확인하세요.",
    "control": "잠금은 비어 있지만 제어 경로가 남았습니다. 실행 여부를 확인하고 직접 삭제하지 마세요.",
    "busy": "서비스 또는 설치 작업이 사용 중입니다. 작업을 강제 종료하지 말고 종료 상태를 확인한 뒤 다시 검사하세요.",
    "runtime": "설치 소유자의 일반 계정에서 Python 3.12와 -ISB 옵션을 사용하세요.",
}


class Review(ValueError):
    pass


def require(value, reason):
    if not value:
        raise Review(reason)


def version(number):
    return f"R10.49.{number}" if number else None


def result(status, message, *, reason=None, edition=None, installed=None, before=None, after=None):
    return dict(status=status, reason=reason, message=message, edition=edition,
                recorded_version=version(installed), source_version=version(before),
                target_version=version(after), may_start=False, data_verified=False)


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_uid, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def unique(items):
    data = dict(items)
    if len(data) != len(items):
        raise ValueError
    return data


def bad_constant(_):
    raise ValueError


class Snapshot:
    """Track even absent transaction entries. Avoid following a path on a second read."""

    def __init__(self, root):
        self.root = root
        self.seen = {}
        require(root.is_absolute() and root != Path("/") and root.resolve(strict=True) == root, "path")
        self.folder(root)
        self.folder(root / "run")

    def info(self, path):
        try:
            info = path.lstat()
        except FileNotFoundError:
            info = None
        value = stamp(info) if info else None
        require(self.seen.setdefault(path, value) == value, "changed")
        return info

    def folder(self, path):
        info = self.info(path)
        require(info and stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()
                and not info.st_mode & 0o077 and path.resolve(strict=True) == path, "path")
        return [info.st_dev, info.st_ino]

    @contextmanager
    def opened(self, path, limit, reason):
        info = self.info(path)
        require(info and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and info.st_uid == os.geteuid() and not info.st_mode & 0o077
                and info.st_size <= limit and path.resolve(strict=True) == path, reason)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
            require(stamp(info) == stamp(os.fstat(stream.fileno())), "changed")
            yield stream
            require(stamp(info) == stamp(os.fstat(stream.fileno())), "changed")

    def read(self, path, reason, pin=None):
        with self.opened(path, 1 << 20, reason) as stream:
            raw = stream.read((1 << 20) + 1)
            require(len(raw) == self.seen[path][5], "changed")
        if pin is not None:
            require(sha256(raw).hexdigest() == pin, reason)
        try:
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=bad_constant)
        except (ValueError, RecursionError):
            raise Review(reason) from None
        require(type(data) is dict, reason)
        return data

    def source(self, folder, expected):
        self.folder(folder)
        manifest = self.read(folder / ".autograde-source-manifest.json", "source")
        require(manifest == expected, "source")
        # Only the exact reviewed list supplies paths. No enumeration of user files.
        for name, pin in expected.items():
            path = folder / name
            require(path.is_relative_to(folder) and ".." not in path.parts, "source")
            with self.opened(path, 16 << 20, "source") as stream:
                digest = sha256()
                left = self.seen[path][5]
                while left:
                    chunk = stream.read(min(left, 256 << 10))
                    require(chunk, "changed")
                    digest.update(chunk)
                    left -= len(chunk)
                require(digest.hexdigest() == pin, "source")

    def finish(self):
        for path in self.seen:
            self.info(path)


def identify(state, edition, identifier):
    require(state.get("status") == "installed" and type(state.get("source_manifest")) is dict
            and re.fullmatch("[0-9a-f]{64}", state.get("web_runtime_sha256", "")), "record")
    digest = sha256(json.dumps(state["source_manifest"], sort_keys=True).encode()).hexdigest()
    for number in (62, 63):
        if digest == MANIFESTS[edition, number]:
            require(state.get("release_id") == identifier + "-" + digest[:16], "record")
            if state.get("reviewed_transition") in TRANSITION.values():
                require(state["reviewed_transition"] == TRANSITION[number], "record")
                proof = state.get("schema_verification")
                require(state.get("migration_required") is False and type(proof) is dict
                        and proof.get("verified") is True and proof.get("data_changed") is False
                        and all(type(proof.get(key)) is int and proof[key] == 28
                                for key in ("from_schema", "to_schema")), "record")
            return number
    raise Review("record")


def previous(state, number, slot, release):
    saved = state.get("previous")
    require(state.get("reviewed_transition") == TRANSITION[number]
            and state.get("rollback_supported") is (number == 63)
            and state.get("last_switch") == slot and type(saved) is dict
            and saved.get("slot") == slot and saved.get("release") == release
            and re.fullmatch("[a-f0-9]{64}", saved.get("sha256", "")), "journal")


def switching(scan, active, journal, edition, identifier):
    root = scan.root
    require(journal.get("schema") == "autograde.release-switch.v1"
            and journal.get("root") == str(root) and type(journal.get("original")) is dict, "journal")
    store = root / "releases"
    scan.folder(store)
    slots = []
    for key in ("outgoing", "incoming"):
        name = journal[key]
        require(re.fullmatch("[a-f0-9]{32}", name), "journal")
        scan.folder(store / name)
        slots.append(store / name)
    out, inc = slots
    require(out != inc and re.fullmatch("[a-f0-9]{64}", journal["record_sha256"]), "journal")
    prior = scan.read(out / "installation.json", "journal", journal["record_sha256"])
    before = identify(prior, edition, identifier)
    after = 63 if before == 62 else 62
    target = identifier + "-" + MANIFESTS[edition, after][:16]
    require(journal["current_release"] == prior["release_id"]
            and journal["target_release"] == target, "journal")
    if before == 63:
        previous(prior, before, inc.name, target)
        require(identify(scan.read(inc / "installation.json", "journal"), edition, identifier) == after,
                "journal")

    committed = active.get("status") == "installed" and active.get("last_switch") == out.name
    if committed:
        require(identify(active, edition, identifier) == after, "journal")
        previous(active, after, out.name, prior["release_id"])
    else:
        require(active == prior or active == {"status": "switching", "transaction": out.name}, "journal")

    original = {}
    for part in ("source", ".venv"):
        parked = scan.info(out / part) is not None
        original[part] = (out if parked else root) / part
        identity = journal["original"][part]
        require(type(identity) is list and all(type(i) is int for i in identity)
                and scan.folder(original[part]) == identity, "journal")
        if committed:
            require(parked, "journal")
            scan.folder(root / part)
        elif parked and scan.info(root / part) is not None:
            scan.folder(root / part)
            require(scan.info(inc / part) is None, "journal")
    scan.source(original["source"], prior["source_manifest"])
    if committed:
        scan.source(root / "source", active["source_manifest"])
    return result(
        "committed" if committed else "pending",
        ("새 설치 기록이 확정됐지만 전환 기록이 남았습니다." if committed else
         "전환 도중 멈췄습니다. 현재 사용할 프로그램은 확정할 수 없습니다.")
        + " 서버와 외부 쓰기, 자동 재시작, 빌드가 모두 멈췄는지 확인하세요. "
          "직전 백업과 대장을 확인한 뒤 .63 START.html의 recover-upgrade 절차를 따르세요. "
          "전환 기록을 직접 삭제하지 마세요.",
        edition=edition, installed=after if committed else None, before=before, after=after,
    )


def examine(scan):
    root = scan.root
    if scan.info(root / "run/control.sock") is not None:
        raise Review("control")
    scan.folder(root / "data")
    profile = scan.read(root / "deployment.json", "profile")
    identifier = profile["installation_id"]
    require(profile.get("schema") == "autograde.deployment.v1"
            and profile.get("deployment") == "institution" and profile.get("platform") in ("ubuntu", "macos")
            and profile.get("http_server") == "uvicorn-asgi"
            and profile.get("instructor_assignment_languages") == "python"
            and profile.get("install_dir") == str(root)
            and re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?", identifier)
            and type(profile.get("google_client_enabled", False)) is bool, "profile")
    edition = "google" if profile.get("google_client_enabled") else "standard"
    active = scan.read(root / "installation.json", "record")
    pending = root / "run/upgrade.json"
    if scan.info(pending) is not None:
        return switching(scan, active, scan.read(pending, "journal"), edition, identifier)
    number = identify(active, edition, identifier)
    scan.folder(root / ".venv")
    scan.source(root / "source", active["source_manifest"])
    backup = ("classroom.py prepare 후 prepared에서 멈추세요." if number == 62 else
              "classroom.py backup 후 backed-up을 확인하세요.")
    return result(
        "installed",
        "설치 기록과 배포 원본 파일이 일치하며 전환 기록이 없습니다. apply를 반복하지 마세요. "
        ".63 maintain.py의 upgrade-plan으로 확인하고 전환 직전 백업과 수업 이력을 대조하세요. "
        "대조가 끝나면 새 보호 폴더에서 " + backup,
        edition=edition, installed=number,
    )


def inspect_installation(root):
    try:
        scan = Snapshot(root)
        # The supervisor and the switcher both hold this lock exclusively.
        with scan.opened(root / "run/supervisor.lock", 4096, "path") as lock:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Review("busy") from None
            outcome = examine(scan)
            scan.finish()
        return outcome
    except Review as exc:
        reason = exc.args[0]
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, OverflowError):
        reason = "path"
    return result("busy" if reason == "busy" else "review", SUPPORT[reason], reason=reason)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "사용법  python3.12 -ISB check_portal_switch.py --root 설치폴더절대경로 [--json]\n")


def main():
    cli = Parser(allow_abbrev=False, description="중단된 기관 서버 갱신·복귀의 설치 기록을 읽기 전용으로 확인합니다.")
    cli.add_argument("--root", type=Path, required=True, help="기관 설치 폴더의 실제 절대 경로")
    cli.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    args = cli.parse_args()
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or os.getuid() != os.geteuid() or os.geteuid() == 0):
        report = result("review", SUPPORT["runtime"], reason="runtime")
    else:
        report = inspect_installation(args.root)
    if args.json:
        print(json.dumps(report, sort_keys=True, ensure_ascii=False))
    else:
        print("Autograde  ·  기관 서버 갱신 점검  · ", report["reason"] or report["status"])
        if report["edition"]:
            print("표준판" if report["edition"] == "standard" else "Google 연동판")
        if report["source_version"]:
            print("진행하던 전환 ", report["source_version"], "→", report["target_version"])
        print("기록된 설치 버전 ", report["recorded_version"] or "확인 보류")
        print(report["message"])
        print("학생 데이터와 실행 환경은 별도 확인이 필요합니다. 이 결과만으로 접수를 열지 마세요.")
    return 0 if report["status"] == "installed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
