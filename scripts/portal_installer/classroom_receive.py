"""First classroom recipient. Authenticate before staging, then compare the installed package offline."""
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

if __package__:
    from scripts.portal_installer import guided_receive as shared, installed_check
else:
    import guided_receive as shared
    import installed_check

verify, io, require = shared.verifier, shared.io, shared.require
ERROR = "별도 경로로 받은 발행자 지문과 같은 판의 설치 ZIP 및 서명 파일을 확인하세요."


def stage_files(folder, stream, profiles, release, choice):
    edition, arch = shared.PROFILES[choice]
    names = {"START.html", "SHA256SUMS", "Autograde-Install.pyz",
             f"Autograde-Portal-{edition}.zip", f"Autograde-Runtime-{arch}.zip",
             f"Autograde-Ubuntu-Operations-{release}.zip"}
    pins = profiles[choice]["members"]
    require(pins.keys() == names, ERROR)
    shared._copy(stream, names, {n: n for n in sorted(names)}, pins, folder)
    snapshot = io._directory(folder, names)
    for name in names:
        with verify._regular(folder / name) as (staged, size):
            require(0 < size <= 192 << 20 and file_digest(staged, "sha256").hexdigest() == pins[name], ERROR)
    require(snapshot == io._directory(folder, names), ERROR)


def receive(raw, profiles, release, *, delivery, expect, fingerprint, output=None, directory=None):
    require(expect in shared.PROFILES and profiles.keys() == shared.PROFILES.keys(), ERROR)
    require(output is None or directory is None, ERROR)
    require(directory is None or directory.is_absolute(), "설치 폴더의 절대 경로를 사용하세요.")
    edition, arch = shared.PROFILES[expect]
    name = f"Autograde-Classroom-{release}-{expect}.zip"
    row = verify._select(raw, name, "institution")
    require(row["release"] == release and "chunks" in row, ERROR)
    root = delivery.absolute()
    names = {name, *shared.HEADER}
    before = io._directory(root, names)
    checked = None
    with ExitStack() as stack:
        headers = {}
        for key in shared.HEADER:
            stream, size = stack.enter_context(verify._regular(root / key))
            require(0 < size <= 4096, ERROR)
            headers[key] = stream.read(size + 1)
            require(len(headers[key]) == size, ERROR)
        io.authorize(raw, headers["delivery.json.sig"], headers["publisher.pub"], fingerprint)
        source, size = stack.enter_context(verify._regular(root / name))
        require(size == row["size"], ERROR)
        io._transfer(source, row, None)
        with io.destination(output, root) as stage:
            if stage is not None:
                stage_files(stage, source, profiles, release, expect)
            if directory is not None:
                expected = profiles[expect]["installed"]
                checked = installed_check.check(directory, arch=arch, manifest_digest=expected["manifest_sha256"])
                require(checked == expected, "설치 프로그램의 원본과 Python 패키지가 해당 배포판과 다릅니다.")
            stack.close()
            require(before == io._directory(root, names), "검사 중 전달 자료가 변경됐습니다.")
    action = "installed" if directory is not None else "prepare" if output is not None else "check"
    return dict(ok=True, schema="autograde.guided-receipt.v1", action=action, release=release,
                edition=edition, arch=arch, manifest_sha256=sha256(raw).hexdigest(),
                publisher_fingerprint=fingerprint, signature_verified=True, artifacts={name: row["sha256"]},
                verified_at_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), installed=checked,
                receipt_signed=False, production_approved=False)


def main(raw, profiles, release, argv=None):
    os.umask(0o077)
    parser = verify._Parser(allow_abbrev=False, description="Ubuntu 수업 서버 설치 파일과 설치 결과를 대조합니다.")
    actions = parser.add_subparsers(dest="mode", required=True)
    for mode, label in (("check", "서명과 ZIP 확인"), ("prepare", "검증 후 새 폴더에 준비"),
                        ("installed", "설치한 프로그램과 비교")):
        cmd = actions.add_parser(mode, allow_abbrev=False, help=label)
        cmd.add_argument("--delivery", required=True, action="append", type=Path, help="ZIP·서명·공개키가 있는 폴더")
        cmd.add_argument("--fingerprint", required=True, action="append", help="별도 확인한 발행자 공개키 지문")
        cmd.add_argument("--expect", required=True, action="append", choices=sorted(shared.PROFILES))
        cmd.add_argument("--json", action="store_true")
        if mode == "prepare":
            cmd.add_argument("--output", required=True, action="append", type=Path)
        if mode == "installed":
            cmd.add_argument("--directory", required=True, action="append", type=Path)
    opts = vars(parser.parse_args(argv))
    mode, as_json = opts.pop("mode"), opts.pop("json")
    if any(len(x) != 1 for x in opts.values()):
        parser.error("duplicate arguments")
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        return shared._failure("python3.12 -ISB Classroom.pyz 명령으로 실행하세요.", as_json)
    try:
        result = receive(raw, profiles, release, **{k: v[0] for k, v in opts.items()})
    except ValueError as exc:
        reason = str(exc)
        if type(exc) is not ValueError or reason.isascii() or not reason.isprintable() or "/" in reason or len(reason) > 240:
            reason = ERROR
        return shared._failure(reason, as_json)
    except (OSError, BadZipFile, RuntimeError, KeyError, OverflowError, TypeError):
        return shared._failure("전달 폴더, 권한과 실제 파일의 크기 및 원본을 확인하세요.", as_json)
    if as_json:
        print(json.dumps(result, sort_keys=True))
    else:
        print(release, result["edition"], result["arch"], "설치 ZIP과 서명 확인 완료")
        if mode == "prepare":
            print("새 폴더에서 START.html을 여세요.")
        if mode == "installed":
            print("설치 원본과 Python 패키지 일치 · 웹, 채점기, 실제 기동은 별도로 점검하세요.")
        print("기관 평가용이며 운영에는 별도 승인이 필요합니다.")
    return 0
