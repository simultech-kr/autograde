"""Prepare independent R10.49.24 or .25 evaluation verifiers, or stage one signed delivery.

The release operator uses an offline signing tool separately. The only executable code
here is obtained from the trusted checkout, never from the supplied classroom packages.
"""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys
from unicodedata import normalize

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_faculty_start as hub, build_python_acceptance as packages
from scripts import studio_receiving as studio
from scripts.delivery_signature import verify as verifier


RELEASE = "R10.49.24"
NAMESPACE = "autograde-evaluation-v1@simultech-kr"
SOURCE = Path(__file__).resolve().parent / "delivery_signature"
COHORT = "Autograde-Python-Cohort-R10.49.24.zip"
COMPARE = "Autograde-Compare-R10.49.24.zip"
TOOL = "Autograde-Verify-R10.49.24.zip"
RESTORE_SHA = "1db7bbd299035a9141a8612ed111d47aeb425a55d14c32a9d911108bb218a3ec"
PACKAGES = {
    hub.PORTABLE: ("instructor", "", 17533964, hub.PORTABLE_SHA),
    COHORT: ("institution", hub.COHORT, 19750581, hub.CURRENT[COHORT]),
    COMPARE: ("institution", hub.COHORT, 1530790, hub.CURRENT[COMPARE]),
    hub.TOOLKIT: ("institution", hub.READINESS, 487189, hub.TOOLS[hub.TOOLKIT]),
}


def manifest(*, bulk=False):
    return delivery_manifest(studio.RELEASE, studio.PACKAGES) if bulk else delivery_manifest(RELEASE, PACKAGES)


def delivery_manifest(release, catalog):
    """Allow a handoff to bind an unchanged installer alongside a newer instructor demo."""
    if not catalog:
        raise ValueError("확인할 배포 파일이 없습니다.")
    roles = {role for role, *_ in catalog.values()}
    versions = release if isinstance(release, dict) else dict.fromkeys(roles, release)
    if versions.keys() != roles:
        raise ValueError("각 수령 대상에 해당하는 배포 버전을 확인하세요.")
    rows = [dict(name=name, audience=role, release=versions[role], size=size, sha256=digest)
            for name, (role, _, size, digest) in catalog.items()]
    data = dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows)
    raw = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode("ascii")
    for item in rows:
        verifier._select(raw, item["name"], item["audience"])
    return raw


def _read(path, limit):
    with verifier._regular(path) as (source, size):
        if not 0 < size <= limit:
            raise ValueError("파일 크기를 확인하세요.")
        data = source.read(size + 1)
        if len(data) != size:
            raise ValueError("읽는 동안 파일이 변경됐습니다.")
    return data


def _snapshot(folder, role=None, *, bulk=False):
    return snapshot(folder, studio.PACKAGES if bulk else PACKAGES, role)


def snapshot(folder, catalog, role=None):
    """Verify the same bytes that will be copied. Never reopen an input for staging."""
    checked = {}
    for name, (audience, base, size, expected) in catalog.items():
        if role is not None and role != audience:
            continue
        try:
            data = _read(folder / base / name, size)
            if len(data) != size or sha256(data).hexdigest() != expected:
                raise ValueError
        except (OSError, ValueError):
            raise ValueError(f"검수한 원본의 위치와 내용을 확인하세요. {name}") from None
        checked[name] = data
    if not checked:
        raise ValueError("확인할 배포 파일이 없습니다.")
    return checked


def _b64(data):
    return b64encode(data).decode("ascii")


def screen(raw, *, bulk=False, teaching=False, customize=None):
    template = _read(SOURCE / "cohort.html", 40 << 10).decode()
    template = template.replace("@@CSS@@", _read(SOURCE / "verify.css", 24 << 10).decode())
    template = template.replace("@@SSH@@", _read(SOURCE / "sshsig.js", 16 << 10).decode())
    if teaching and bulk:
        raise ValueError("수업 시연과 설치 자료는 다른 배포 목록을 사용합니다.")
    profile = "teaching" if teaching else "cohort"
    template = template.replace("@@LOGIC@@", _read(SOURCE / f"{profile}.js", 32 << 10).decode())
    template = template.replace("@@AUDIENCE@@", "학생" if teaching else "전산 담당자")
    template = template.replace("@@OTHER@@", "student" if teaching else "institution")
    template = template.replace("@@EDITION@@", f"통합 실습 · {studio.RELEASE}" if teaching else f"기관 평가판 · {RELEASE}")
    copy = '<button type="button" class="primary" id="copy" hidden>확인한 학생용 ZIP 저장</button>\n'
    template = template.replace("@@COPY@@", copy if teaching else "")
    instruction = ("원래 이름의 ZIP을 선택하세요. 서명 없는 내부 시연은 ‘파일 내용만 대조’를 선택하세요."
                   if teaching else "압축을 풀지 않은 파일을 선택하세요.")
    template = template.replace("@@SOURCE@@", instruction)
    if bulk:
        template = studio.screen(template)
    if customize:
        template = customize(template)
    template = template.replace("@@MANIFEST@@", _b64(raw)).replace("@@NAMESPACE@@", NAMESPACE)
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", template, re.S)
        template = template.replace(f"@@{tag.upper()}@@", _b64(sha256(block.encode()).digest()))
    if "@@" in template:
        raise ValueError("검증 화면의 연결을 확인하세요.")
    return template.encode()


def terminal(raw, *, bulk=False, profile=None):
    if bulk and profile:
        raise ValueError("수령 도구는 한 번에 한 종류만 지정하세요.")
    entry = "studio_receipt" if bulk or profile else "cohort_receipt"
    archive = {"__main__.py": (f"from base64 import b64decode\nfrom {entry} import main\n"
                               f"raise SystemExit(main(b64decode('{_b64(raw)}')))\n").encode(),
               "verifier.py": _read(SOURCE / "verify.py", 32 << 10),
               "cohort_receipt.py": _read(SOURCE / "cohort_receipt.py", 32 << 10)}
    if bulk or profile:
        archive["studio_receipt.py"] = _read(SOURCE / "studio_receipt.py", 16 << 10)
    if profile:
        profile(archive)
    elif bulk:
        archive["cohort_receipt.py"] = studio.cli(archive["cohort_receipt.py"])
    for name, code in archive.items():
        compile(code, name, "exec", dont_inherit=True)
    return packages._archive(archive)


def _check_names(entries, files):
    # Finder and sync clients may use decomposed Hangul. Keep the actual
    # directory entry for the guarded read and never collapse two aliases.
    by_name = {}
    error = "검증 도구 폴더의 파일 목록이 다릅니다."
    for path in entries:
        if path.name == ".DS_Store":
            continue
        name = normalize("NFC", path.name)
        if name in by_name:
            raise ValueError(error)
        by_name[name] = path
    if by_name.keys() != files.keys():
        raise ValueError(error)
    return by_name


def _write(target, files, *, check=False):
    target = target.absolute()
    if target.parent.resolve(strict=True) != target.parent:
        raise ValueError("링크를 제외한 실제 출력 경로를 지정하세요.")
    if check:
        if not target.is_dir() or target.resolve() != target:
            raise ValueError("검증 도구 폴더의 파일 목록이 다릅니다.")
        paths = _check_names(target.iterdir(), files)
        for name, data in files.items():
            if _read(paths[name], len(data)) != data:
                raise ValueError(f"현재 원본과 확인 도구가 다릅니다. {name}")
        return
    target.mkdir(mode=0o700)
    try:
        for name, data in files.items():
            dest = target / name
            if dest.parent != target:
                dest.parent.mkdir(mode=0o700, exist_ok=True)
            with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as out:
                out.write(data)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


def prepare(folder, output, *, check=False, bulk=False):
    from scripts.cohort_notice_index import index_bytes

    payloads = _snapshot(folder, bulk=bulk)
    raw = manifest(bulk=bulk)
    guide = _read(SOURCE / "cohort.md", 24 << 10)
    files = {"VERIFY.html": screen(raw, bulk=bulk), "Autograde-Verify.pyz": terminal(raw, bulk=bulk),
             "delivery.json": raw}
    if bulk:
        files.update(studio.extras(guide, payloads[studio.EDITOR]))
    else:
        restore = _read(SOURCE.parent / "check_cohort_restore.py", 32 << 10)
        if sha256(restore).hexdigest() != RESTORE_SHA:
            raise ValueError("시험을 마친 백업 점검 도구를 확인하세요.")
        files.update({"check_cohort_restore.py": restore,
                      "portable-notices.json": index_bytes(payloads[hub.PORTABLE]), "README.md": guide})
    return write_bundle(output, files, studio.TOOL if bulk else TOOL, check=check)


def write_bundle(output, files, tool, *, check=False):
    files = dict(files)
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                    for name, data in sorted(files.items())).encode()
    files[tool] = packages._archive(files)
    _write(output, files, check=check)
    return {name: sha256(data).hexdigest() for name, data in files.items()}


def stage(folder, output, *, audience, signature, public_key, fingerprint, bulk=False):
    """Separate roles. Nothing in this directory is a trusted verification program."""
    return stage_delivery(folder, output, studio.RELEASE if bulk else RELEASE, studio.PACKAGES if bulk else PACKAGES,
                          audience=audience, signature=signature, public_key=public_key, fingerprint=fingerprint)


def stage_delivery(folder, output, release, catalog, *, audience, signature, public_key, fingerprint):
    if audience not in {role for role, *_ in catalog.values()}:
        raise ValueError("한 번에 하나의 수령 대상만 지정하세요.")
    raw = delivery_manifest(release, catalog)
    key = verifier._public_key(verifier._read(public_key), fingerprint)
    signed = verifier._read(signature)
    verifier._authenticate(raw, verifier._signature(signed, key, NAMESPACE), key, NAMESPACE)
    payloads = snapshot(folder, catalog, audience)
    files = {"delivery.json": raw, "delivery.json.sig": signed, "publisher.pub": b"ssh-ed25519 " + b64encode(key) + b"\n"}
    files.update({"artifacts/" + name: payload for name, payload in payloads.items()})
    _write(output, files)
    return {"release": release[audience] if isinstance(release, dict) else release, "audience": audience,
            "files": list(payloads), "signature_verified": True,
            "production_approved": False}


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    for command in ("prepare", "stage"):
        part = commands.add_parser(command, allow_abbrev=False)
        part.add_argument("--bulk", action="store_true", help="R10.49.25 Python 편집기와 기관용 ZIP 세 개를 사용합니다.")
        part.add_argument("--folder", type=Path, required=True, help="Autograde-Python-First-Class directory")
        part.add_argument("--output", type=Path, required=True)
        if command == "prepare":
            part.add_argument("--check", action="store_true")
        else:
            part.add_argument("--audience", required=True, choices=("instructor", "institution"))
            part.add_argument("--signature", type=Path, required=True)
            part.add_argument("--public-key", type=Path, required=True)
            part.add_argument("--fingerprint", required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    try:
        if command == "prepare":
            result = dict(verifiers=prepare(**args), release=studio.RELEASE if args["bulk"] else RELEASE,
                          signed=False, production_approved=False)
        else:
            result = stage(**args)
    except FileExistsError:
        parser.exit(1, "기존 파일과 폴더는 유지됩니다. 새 출력 경로를 지정하세요.\n")
    except ValueError as exc:
        parser.exit(1, f"준비 중단 · {exc}\n")
    except (OSError, RuntimeError):
        parser.exit(1, "준비 중단 · 실제 파일 경로와 읽기·쓰기 권한을 확인하세요.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
