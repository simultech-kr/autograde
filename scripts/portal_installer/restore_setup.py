"""Provision only a fresh, stopped Ubuntu replacement. Never restore, start or create accounts."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory

from scripts.delivery_signature.verify import _regular, _unique
from scripts.portal_installer import offline_install as setup

HEX = re.compile(r"[0-9a-f]{64}")
GROUPS = {"grades", "materials", "exams", "results", "content"}
HELP = {
    "runtime": "Ubuntu 24.04에서 일반 계정으로 python3.12 -ISB와 기본 로컬 Docker를 사용하세요.",
    "media": "검증한 서버 ZIP과 같은 판의 CPU별 런타임, 준비 폴더와 설정을 확인하세요.",
    "source": "원본 서버의 source.json과 별도 전달받은 보고서 지문, 접근 권한을 확인하세요.",
    "configuration": "양쪽의 설치 경로, 설치 ID, CPU, 판, 채점 이미지와 루브릭 설정을 맞추세요.",
    "machine": "원본과 다른 장비의 고유한 시스템 ID가 필요합니다.",
    "busy": "같은 준비 폴더 또는 설치 경로가 사용 중입니다. 다른 작업이 끝난 후 다시 확인하세요.",
    "existing": "기존 경로를 보존했습니다. 새 설치를 반복하지 말고 설치 상태와 복원 절차를 확인하세요.",
    "preflight": "장비와 채점 이미지, TLS 설정, 내부 포트와 여유 공간을 확인하세요.",
    "changed": "점검 중 설정 또는 원본이 변경됐습니다. 서비스를 중지한 채 원본을 다시 대조하세요.",
    "install": "복원 준비를 완료하지 못했습니다. 작업 경로를 보존하고 설치 로그와 여유 공간을 확인하세요.",
}


class Stop(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Stop(reason)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


def is_pin(value):
    return type(value) is str and HEX.fullmatch(value) is not None


def source_report(path, pin):
    require(path.is_absolute() and is_pin(pin), "source")
    parent = path.parent.lstat()
    require(stat.S_ISDIR(parent.st_mode) and parent.st_uid == os.getuid()
            and stat.S_IMODE(parent.st_mode) == 0o700, "source")
    with _regular(path) as (fp, size):
        info = os.fstat(fp.fileno())
        require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600 and size <= 8192, "source")
        raw = fp.read(size + 1)
        require(len(raw) == size and sha256(raw).hexdigest() == pin, "source")
    obj = json.loads(raw, object_pairs_hook=_unique)
    require(type(obj) is dict and set(obj) == {"version", "publications", "transfer"}
            and type(obj["version"]) is int and obj["version"] == 2, "source")
    data, pubs = obj["transfer"], obj["publications"]
    require(type(pubs) is dict and set(pubs) == GROUPS and all(map(is_pin, pubs.values())), "source")
    require(type(data) is dict and set(data) == {"schema", "phase", "installation", "archive", "source_check",
            "content", "machine", "origin", "counts", "production_approved"}
            and type(data["schema"]) is int and data["schema"] == 1 and data["phase"] == "source"
            and data["production_approved"] is False and data["origin"] == data["machine"]
            and all(is_pin(data[k]) for k in ("origin", "archive", "source_check", "content")), "source")
    counts = data["counts"]
    require(type(counts) is dict and set(counts) == {"receipts", "results", "published"}
            and all(type(n) is int and n >= 0 for n in counts.values()), "source")
    return data


def match(source, inputs, profile, manifest, machine_id):
    require(re.fullmatch("[0-9a-f]{32}", machine_id) and int(machine_id, 16)
            and digest(["autograde-transfer-v1", source["archive"], machine_id]) != source["origin"], "machine")
    rubrics = profile.get("instructor_rubric_web_enabled", False)
    identity = profile["installation_id"] + "-" + manifest[:16]
    key = digest([profile["install_dir"], identity, manifest, inputs.image, rubrics])
    expected = dict(release=setup.media.RELEASE, edition=inputs.edition, cpu=inputs.arch,
                    rubrics=rubrics, configuration=key)
    require(type(rubrics) is bool and digest(expected) == digest(source["installation"]), "configuration")


@contextmanager
def lock(folder):
    import fcntl
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop("busy") from None
        require(folder.resolve(strict=True) == folder and os.path.samestat(os.fstat(fd), folder.lstat()), "changed")
        yield
    finally:
        os.close(fd)


def pending(root, deploy, profile, src):
    for path in (root, root / "data", root / "run"):
        require(path.resolve(strict=True) == path and path.is_dir() and path.stat().st_uid == os.getuid()
                and not path.stat().st_mode & 0o077, "existing")
    require(not any(os.path.lexists(root / "run" / name)
                    for name in ("control.sock", "supervisor.lock", "upgrade.json")), "existing")
    actual, state = deploy.installed(profile, allow_pending=True)
    require(actual == root and state.get("status") == "restore-pending" and state.get("for_restore") is True
            and (root / "data").resolve(strict=True) == root / "data" and not any((root / "data").iterdir())
            and state["source_manifest"] == deploy.source_files(src), "existing")
    deploy._check_installed_copy(root, profile, state, state["source_manifest"])
    return "restore-pending"


def run(args, manifests, phase):
    phase[0] = "source"
    source = source_report(args.source_report, args.source_sha256)
    phase[0] = "media"
    inputs = setup.media.load(args.archive, args.runtime)
    files = setup._files(inputs)
    folder = args.directory
    phase[0] = "runtime"
    setup._host(inputs.arch, "install")
    phase[0] = "media"
    with lock(folder):
        raw = setup._read_setup(folder, inputs, files)
        root = setup._check_config(raw, inputs, folder)
        require(args.archive.parent == args.runtime.parent and not root.is_relative_to(args.archive.parent),
                "configuration")
        for item in (args.archive, args.runtime, args.source_report, Path(sys.argv[0]).absolute()):
            require(not item.is_relative_to(root), "configuration")
        with TemporaryDirectory(prefix="ag-restore-") as scratch:
            temp = Path(scratch)
            require(not temp.is_relative_to(root) and not root.is_relative_to(temp), "configuration")
            with setup._isolated_process(temp):
                setup.portal.prepare(files, temp / "original")
                src = temp / "original" / setup.portal.ROOT / "source"
                sys.path.insert(0, str(src / "scripts/deploy"))
                import deploy
                require(Path(deploy.__file__).resolve(strict=True) == src / "scripts/deploy/deploy.py", "media")
                setup._write(temp / setup.PROFILE, setup._encode(raw))
                profile = deploy.load_profile(temp / setup.PROFILE)
                require(Path(profile["install_dir"]) == root, "configuration")
                phase[0] = "machine"
                match(source, inputs, profile, manifests[inputs.edition],
                      Path("/etc/machine-id").read_text("ascii").strip())
                phase[0] = "existing"
                if os.path.lexists(root):
                    require(args.action == "inspect", "existing")
                    status = pending(root, deploy, profile, src)
                else:
                    phase[0] = "preflight"
                    _, checks = deploy._probe_prerequisites(profile)
                    require(checks["digest_verified"] is True, "preflight")
                    status = "new"
                    if args.action == "install":
                        phase[0] = "install"
                        inputs.extract_cache(temp / "cache")
                        with lock(next(p for p in root.parents if p.exists())):
                            require(not os.path.lexists(root), "existing")
                            require(setup._encode(raw) == setup._encode(setup._read_setup(folder, inputs, files))
                                    and source_report(args.source_report, args.source_sha256) == source, "changed")
                            result = deploy.install(profile, src, for_restore=True)
                            require(result.get("restore_pending") is True and result.get("started") is False, "install")
                            status = pending(root, deploy, profile, src)
                phase[0] = "changed"
                require(source_report(args.source_report, args.source_sha256) == source
                        and setup._encode(raw) == setup._encode(setup._read_setup(folder, inputs, files)), "changed")
        require(not os.path.lexists(scratch), "install")
    return dict(ok=True, status=status, action=args.action, release=setup.media.RELEASE, edition=inputs.edition,
                arch=inputs.arch, source_sha256=args.source_sha256, offline=True, temporary_removed=True,
                restored=False, service_started=False, production_approved=False)


def main(release, manifests):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("inspect", "install"))
    for name in ("archive", "runtime", "directory", "source-report", "source-sha256"):
        parser.add_argument("--" + name, action="append", required=True)
    args = parser.parse_args()
    for name, value in vars(args).items():
        if name == "action":
            continue
        if len(value) != 1:
            parser.error("각 인자는 한 번만 사용하세요.")
        token, = value
        setattr(args, name, token if name == "source_sha256" else Path(token).absolute())
    phase = ["runtime"]
    os.umask(0o077)
    try:
        require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
                and sys.version_info[:2] == (3, 12) and release == setup.media.RELEASE, "runtime")
        reply = run(args, manifests, phase)
    except Exception as exc:
        code = str(exc) if isinstance(exc, Stop) and str(exc) in HELP else phase[0]
        reply = dict(ok=False, error=code, message=HELP[code], production_approved=False)
    print(json.dumps(reply, ensure_ascii=False, sort_keys=True))
    return 0 if reply["ok"] else 1
