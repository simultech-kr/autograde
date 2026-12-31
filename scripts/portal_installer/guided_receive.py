"""Independent recipient. Never import or launch a file in the handoff."""
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import stat
import sys
from zipfile import BadZipFile, ZipFile

if __package__:
    from scripts.delivery_signature import verify as verifier
    from scripts.institution_receiving import receive as io
else:  # Embedded alongside the catalog in the independently obtained verifier.
    import verifier
    import receipt_io as io

RELEASE = "ac34029ae9c2"
TOOLS = f"Autograde-Tools-{RELEASE}.zip"
ADDONS = ("Autograde-Install-Assist.pyz", "ubuntu_course_preflight.py", "Autograde-Installation-Info.py")
PROFILES = {f"{ed}-{cpu}": (ed, cpu) for ed in ("standard", "google") for cpu in ("arm64", "amd64")}
HEADER = {"delivery.json.sig", "publisher.pub"}
INVALID = "같은 판의 독립 수령 도구와 전달 자료를 확인하세요."
CONTENTS = "구성 파일이 누락되었거나 원본과 다릅니다. 압축을 직접 풀지 말고 원본을 다시 받으세요."
require = verifier._require


def archive_name(choice):
    require(choice in PROFILES, INVALID)
    return f"Autograde-Classroom-{RELEASE}-{choice}.zip"


def parts(choice):
    ed, arch = PROFILES[choice]
    return (f"Autograde-Portal-{ed}.zip", f"Autograde-Runtime-{arch}.zip",
            "Autograde-Install.pyz", f"Autograde-Ubuntu-Operations-{RELEASE}.zip")


def _copy(stream, names, selected, pins, stage):
    # Only reached after authenticating the manifest and checking both whole
    # archives. ZIP names do not become paths. All destination names are fixed.
    with ZipFile(stream) as archive:
        items = archive.infolist()
        require(len(items) == len(names) and {i.filename for i in items} == names, CONTENTS)
        for member, filename in selected.items():
            info = archive.getinfo(member)
            require(info.orig_filename == member and info.compress_type == 0 and
                    info.compress_size == info.file_size and 0 < info.file_size <= 192 << 20
                    and stat.S_ISREG(info.external_attr >> 16), CONTENTS)
            digest = sha256()
            with io._file(stage / filename) as out, archive.open(info) as data:
                while chunk := data.read(1 << 20):
                    digest.update(chunk)
                    require(out.write(chunk) == len(chunk), CONTENTS)
                out.flush()
                os.fsync(out.fileno())
            require(digest.hexdigest() == pins[filename], CONTENTS)


def _prepare(stage, streams, choice, pins):
    files = parts(choice)
    require(set(pins) == {*files, *ADDONS, "START.html"}, INVALID)
    _copy(streams[archive_name(choice)], {*files, "START.html", "SHA256SUMS"},
          {key: key for key in files}, pins, stage)
    # The old primary guide is not copied. It would bypass the recovery path.
    names = {*ADDONS, *(f"START-{key}.html" for key in PROFILES)}
    _copy(streams[TOOLS], names, {**{key: key for key in ADDONS}, f"START-{choice}.html": "START.html"},
          pins, stage)
    sums = "".join(f"{pins[k]}  {k}\n" for k in sorted(pins)).encode()
    io._write(stage / "SHA256SUMS", sums)
    expected = {**pins, "SHA256SUMS": sha256(sums).hexdigest()}
    before = io._directory(stage, set(expected))
    for key, digest in expected.items():
        with verifier._regular(stage / key) as (source, size):
            require(0 < size <= 192 << 20 and file_digest(source, "sha256").hexdigest() == digest, CONTENTS)
    require(before == io._directory(stage, set(expected)), CONTENTS)


def receive(raw, profiles, delivery, fingerprint, *, expect=None, output=None, directory=None):
    require(output is None or directory is None, INVALID)
    if directory is not None:
        require(directory.is_absolute(), "설치 기록이 있는 폴더를 절대 경로로 지정하세요.")
    root = delivery.absolute()
    require(root.is_dir() and root.resolve(strict=True) == root, "수령 원본의 실제 폴더를 선택하세요.")
    entries = {p.name for p in root.iterdir()}
    choices = [key for key in PROFILES if archive_name(key) in entries]
    require(len(choices) == 1 and TOOLS in entries and HEADER <= entries,
            "설치 ZIP 한 개와 도구 ZIP, delivery.json.sig, publisher.pub를 같은 폴더에 두세요.")
    choice, = choices
    require(expect is None or expect == choice, "요청한 로그인 방식 또는 CPU와 받은 설치판이 다릅니다.")
    edition, arch = PROFILES[choice]
    names = {archive_name(choice), TOOLS}
    before = io._directory(root, names | HEADER)
    require(set(profiles) == set(PROFILES) and
            {row["name"] for row in json.loads(raw)["artifacts"]} == {TOOLS, *map(archive_name, PROFILES)}, INVALID)
    rows = [verifier._select(raw, key, "institution") for key in sorted(names)]
    require(all(row["release"] == RELEASE and "chunks" in row for row in rows), INVALID)
    with ExitStack() as opened:
        headers = {}
        for key in HEADER:
            file, size = opened.enter_context(verifier._regular(root / key))
            require(0 < size <= 4096, INVALID)
            headers[key] = file.read(size + 1)
            require(len(headers[key]) == size, INVALID)
        io.authorize(raw, headers["delivery.json.sig"], headers["publisher.pub"], fingerprint)
        streams = {}
        for row in rows:
            name = row["name"]
            source, size = opened.enter_context(verifier._regular(root / name))
            require(size == row["size"], f"{name} 크기가 다릅니다. 원본을 다시 받으세요.")
            io._transfer(source, row, None)
            streams[name] = source
        checked = None
        with io.destination(output, root) as stage:
            if stage is not None:
                _prepare(stage, streams, choice, profiles[choice]["members"])
            if directory is not None:
                if __package__:
                    from scripts.portal_installer import installed_check
                else:
                    import installed_check
                checked = installed_check.check(directory, arch=arch,
                                                manifest_digest=profiles[choice]["manifest_digest"])
            # Trigger end-of-read inode and timestamp checks before publication.
            opened.close()
            require(before == io._directory(root, names | HEADER), "검사 중 전달 자료가 변경됐습니다.")
    mode = "installed" if directory is not None else "prepare" if output is not None else "check"
    return dict(ok=True, schema="autograde.guided-receipt.v1", action=mode, release=RELEASE, edition=edition,
                arch=arch, manifest_sha256=sha256(raw).hexdigest(), publisher_fingerprint=fingerprint,
                signature_verified=True, artifacts={row["name"]: row["sha256"] for row in rows},
                verified_at_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), installed=checked,
                receipt_signed=False, production_approved=False)


def main(raw, profiles, argv=None):
    os.umask(0o077)
    parser = verifier._Parser(allow_abbrev=False, description="기관 설치판과 설치 지원 도구를 함께 확인합니다.")
    subs = parser.add_subparsers(dest="mode", required=True)
    for mode, label in (("check", "전달 자료만 확인"), ("prepare", "확인 후 새 폴더에 준비"),
                        ("installed", "설치한 프로그램과 원본 대조")):
        cmd = subs.add_parser(mode, help=label, allow_abbrev=False)
        cmd.add_argument("--delivery", type=Path, required=True, action="append", help="전달 파일 네 개가 있는 폴더")
        cmd.add_argument("--fingerprint", required=True, action="append", help="별도 경로에서 확인한 발행자 공개키 지문")
        cmd.add_argument("--expect", choices=sorted(PROFILES), action="append", help="요청한 판과 CPU")
        cmd.add_argument("--json", action="store_true", help="기관 내부용 결과 출력")
        if mode == "prepare":
            cmd.add_argument("--output", type=Path, required=True, action="append", help="새 준비 폴더")
        if mode == "installed":
            cmd.add_argument("--directory", type=Path, required=True, action="append", help="설치 서버의 실제 설치 폴더")
    opts = vars(parser.parse_args(argv))
    mode = opts.pop("mode")
    as_json = opts.pop("json")
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        return _failure("python3.12 -ISB Receive.pyz 명령으로 실행하세요.", as_json)
    if any(len(v) != 1 for v in opts.values() if v is not None):
        parser.error("duplicate arguments")
    try:
        result = receive(raw, profiles, **{k: v[0] for k, v in opts.items() if v is not None})
    except ValueError as exc:
        # All user-facing errors must be fixed text or known catalog filenames.
        reason = str(exc) if type(exc) is ValueError and not str(exc).isascii() else INVALID
        if "/" in reason or not reason.isprintable() or len(reason) > 240:
            reason = INVALID
        return _failure(reason, as_json)
    except (OSError, RuntimeError, BadZipFile, TypeError, KeyError, OverflowError, RecursionError):
        return _failure("실제 경로와 접근 권한, 디스크 여유 공간 및 원본 파일을 확인하세요.", as_json)
    if as_json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    else:
        edition = "표준판" if result["edition"] == "standard" else "Google 연동판"
        print(f'{RELEASE} · {edition} · {result["arch"]} · 설치 ZIP과 도구 ZIP의 서명·내용 확인 완료')
        if mode == "prepare":
            print("새 폴더의 START.html을 열어 장비 점검부터 진행하세요.")
        if mode == "installed":
            print("설치 기록과 원본 파일, 설치된 Autograde Python 패키지가 일치합니다.")
            print("웹 빌드·의존성·채점기와 실제 기동 상태는 별도 확인하세요.")
        print("기관 시험용입니다. 교내 접속, 실습 좌석과 백업 복원 확인 후 기관의 운영 승인이 필요합니다.")
    return 0


def _failure(reason, as_json):
    if as_json:
        print(json.dumps(dict(ok=False, message=reason, production_approved=False), ensure_ascii=False))
    else:
        print("확인 중단 · " + reason, file=sys.stderr)
    return 1
