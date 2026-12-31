"""Entry points in the independent supplier and precompiled Ubuntu review tools."""
from argparse import ArgumentParser, Namespace
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from scripts.delivery_signature.verify import _require
from scripts.institution_receiving.receive import _write
from scripts.portal_installer import first_class_doctor as doctor, offline_install as setup, prebuilt_files

ERRORS = {
    "input": "설치판과 준비 경로, 사용자 권한 및 파일 지문을 확인하세요.",
    "node": "Ubuntu 24.04 AMD64 일반 계정에서 Node.js 26.15.1과 npm 11.21.3을 확인하세요.",
    "compile": "공급자용 임시 빌드에 실패했습니다. 원본 점검 도구로 빌드 단계를 확인하세요.",
    "package": "웹 묶음의 판과 전체 지문을 확인하세요.",
    "target": "설치본과 같은 판의 런타임, 설치 설정 및 로컬 Docker의 채점 이미지를 확인하세요.",
    "restore": "원본 서버 보고서와 별도 지문, 교체 장비의 설정을 확인하세요.",
    "http": "임시 웹의 교수자·학생·교실 화면 또는 정적 파일 응답을 확인하세요.",
    "output": "기존 파일과 겹치지 않는 새 출력 경로를 사용하세요.",
}
PHASE = "input"
HTTP = {}
# A standalone target has one immutable payload and one installer invocation.
BUNDLE = None


def require(ok):
    _require(ok, ERRORS[PHASE])


@contextmanager
def silent():
    # The supplier and the operator only receive an allowlisted receipt.
    sys.stdout.flush()
    sys.stderr.flush()
    saved = [os.dup(i) for i in (1, 2)]
    try:
        with open(os.devnull, "wb") as null:
            for fd in (1, 2):
                os.dup2(null.fileno(), fd)
            yield
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        for fd, original in enumerate(saved, 1):
            os.dup2(original, fd)
            os.close(original)


def versions(meta, kit):
    # npm may create a compile cache even for --version. Isolate this probe
    # just like npm ci, without inheriting npmrc or the operator's cache.
    with TemporaryDirectory(prefix="ag-version-") as work:
        env = doctor._environment(kit, work)
        for name in ("node", "npm"):
            program = shutil.which(name, path=env["PATH"])
            require(program)
            output = subprocess.check_output([program, "--version"], stdin=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL, timeout=20, env=env, cwd=work)
            require(output.strip() == meta[name].encode("ascii"))
    require(not os.path.lexists(work))


def check_http(deploy, root):
    global PHASE
    from scripts.portal_installer.prebuilt_web_http import check
    previous, PHASE = PHASE, "http"
    digest = deploy.web_runtime_digest(root)
    result = check(root)
    require(result == dict(health=True, instructor=True, student=True, classroom=True, assets=True, headers=True))
    require(digest == deploy.web_runtime_digest(root))
    HTTP.update(result)
    PHASE = previous


def bind(deploy, inputs, src):
    """Use the pinned runtime function only inside this isolated installer process."""
    from scripts.portal_installer import web_install
    meta, payload = BUNDLE
    require(Path(deploy.__file__).resolve(strict=True) == src / "scripts/deploy/deploy.py")
    require(sha256(Path(deploy.__file__).read_bytes()).hexdigest() == meta["deploy"])
    require(inputs.archive_sha256 == meta["archive"] and inputs.runtime_sha256 == meta["runtime"])
    require(inputs.arch == meta["arch"] and inputs.edition == meta["edition"])
    # The original deploy module is imported from the checked, private extracted
    # source. Its stored files, source manifest and deployment identity stay intact.
    deploy.build_runtime = web_install.build_runtime


def place(web):
    global PHASE
    previous, PHASE = PHASE, "package"
    meta, payload = BUNDLE
    prebuilt_files.unpack(payload, meta, web)
    require(prebuilt_files.pack(web, meta) == payload)
    PHASE = previous


def installation_result(action, status, digest, checks):
    if action == "install" and status == "already-installed":
        # The existing runtime was not rewritten or probed by this tool.
        require(not checks)
        return dict(payload_applied=False, payload_sha256=None, http={})
    require(len(checks) == 6)
    if action == "restore-setup":
        require(status == "restore-pending")
        return dict(payload_applied=True, payload_sha256=digest, http=checks, restored=False)
    if action == "install":
        require(status == "installed")
        return dict(payload_applied=True, payload_sha256=digest, http=checks)
    require(action in ("check", "compile") and status == "built")
    return dict(payload_sha256=digest, http=checks)


def run(args, meta, pins, digest, manifests):
    global PHASE, BUNDLE
    PHASE = "input"
    HTTP.clear()
    BUNDLE = None
    kit = args.kit
    edition = meta["edition"]
    require(meta["release"] == setup.media.RELEASE and meta["arch"] == "amd64")
    supplier = args.action == "compile"
    require(supplier == (digest is None))
    if supplier:
        require(args.output.parent.resolve(strict=True) == args.output.parent
                and not args.output.is_relative_to(kit) and not os.path.lexists(args.output))
    else:
        PHASE = "package"
        with ZipFile(sys.argv[0]) as app:
            require(app.namelist().count("portal.bin") == 1 and app.getinfo("portal.bin").file_size <= 64 << 20)
            payload = app.read("portal.bin")
        require(sha256(payload).hexdigest() == digest)
        prebuilt_files.inspect(payload, meta)
        BUNDLE = meta, payload
    PHASE = "input"
    archive = kit / f"Autograde-Portal-{edition}.zip"
    runtime = kit / "Autograde-Runtime-amd64.zip"
    folder = kit / "classroom-setup"
    with doctor._verified(kit, doctor.members(edition, "amd64"), pins):
        PHASE = "node"
        setup._host("amd64", "build-check")
        versions(meta, kit)
        PHASE = "target"
        if args.action == "restore-setup":
            from scripts.portal_installer import restore_setup
            PHASE = "restore"
            restore = Namespace(action="install", archive=archive, runtime=runtime, directory=folder,
                                source_report=args.source_report, source_sha256=args.source_sha256)
            result = restore_setup.run(restore, manifests, ["runtime"])
            require(result["ok"] is True and result["service_started"] is False and result["restored"] is False)
            status = result["status"]
        else:
            action = "install" if args.action == "install" else "build-check"
            setup._host("amd64", action)
            inputs = setup.media.load(archive, runtime)
            with TemporaryDirectory(prefix="ag-prebuilt-") as tmp:
                temp = Path(tmp).resolve(strict=True)
                require(not temp.is_relative_to(kit))
                if action == "install":
                    raw = setup._read_setup(folder, inputs, setup._files(inputs))
                    target = setup._check_config(raw, inputs, folder)
                    require(not target.is_relative_to(kit) and not kit.is_relative_to(target)
                            and not temp.is_relative_to(target) and not target.is_relative_to(temp)
                            and not Path(sys.argv[0]).resolve().is_relative_to(target))
                with setup._isolated_process(temp):
                    if supplier:
                        PHASE = "compile"
                    status = setup._operate(action, inputs, temp, folder)
                    if supplier:
                        import deploy
                        check_http(deploy, temp / "build")
                        PHASE = "package"
                        payload = prebuilt_files.pack(temp / "build/source/web", meta)
                        prebuilt_files.inspect(payload, meta)
                        digest = sha256(payload).hexdigest()
                require(status in (("installed", "already-installed") if action == "install" else ("built",)))
            require(not os.path.lexists(temp))
        details = installation_result(args.action, status, digest, HTTP.copy())
    if supplier:
        PHASE = "output"
        _write(args.output, payload)
        require(setup._read(args.output, 64 << 20) == payload)
    return dict(ok=True, release=meta["release"], edition=edition, arch=meta["arch"], node=meta["node"],
                npm=meta["npm"], action=args.action, status=status if args.action not in ("compile", "check")
                else ("compiled" if supplier else "verified"), **details,
                temporary_removed=True, compiled_here=supplier, production_approved=False,
                service_started=False, grading_verified=False)


def main(meta, pins, digest, manifests):
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("action", choices=("compile",) if digest is None else ("check", "install", "restore-setup"))
    parser.add_argument("--kit", required=True, type=lambda v: Path(v).absolute())
    if digest is None:
        parser.add_argument("--output", required=True, type=lambda v: Path(v).absolute())
    elif sys.argv[1:2] == ["restore-setup"]:
        parser.add_argument("--source-report", type=lambda v: Path(v).absolute(), required=True)
        parser.add_argument("--source-sha256", required=True)
    args = parser.parse_args()
    options = [v.partition("=")[0] for v in sys.argv[1:] if v.startswith("--")]
    if len(options) != len(set(options)) or not (__debug__ and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        parser.error("각 옵션은 한 번만 지정하고 python3.12 -ISB 로 실행하세요.")
    os.umask(0o077)
    try:
        with silent():
            receipt = run(args, meta, pins, digest, manifests)
    except Exception:
        receipt = dict(ok=False, stage=PHASE, message=ERRORS[PHASE], production_approved=False)
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return int(not receipt["ok"])
