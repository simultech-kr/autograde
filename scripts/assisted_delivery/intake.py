"""Receive one signed review update without loading anything from the delivery."""
from contextlib import ExitStack
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import stat
import sys
from tarfile import TarError
from zipfile import BadZipFile

if __package__:
    from scripts.portal_installer import guided_receive as shared, prepare as installer_reader
else:  # Independent receiver zipapp
    import guided_receive as shared
    import installer_reader

trust, io, need = shared.verifier, shared.io, shared.require
RELEASE = "6927bcf50145"
REVIEW = "Autograde-Portal-Review-" + RELEASE
PORTAL = Path(REVIEW, "candidate", "portal")
MAINTENANCE = "Autograde-Portal-Maintenance-" + RELEASE
ARCHIVE = MAINTENANCE + ".zip"
EDITIONS = ("standard", "google")
SERVER_PINS = {
    "standard": "7eba16f2b671cf33135b273283e6538901f6d5fa6a14fb50a58774858e6e2575",
    "google": "c42a812c4f9746bfcc94cd8d5ffc7dff9951821f378e89dda0e09975ddce9bf5",
}
COUNTS = {"standard": 499, "google": 500}
# Bind the exact release catalog, independently of who signs it.
CATALOG = "85e8ed9de08a0f83d680cb1de0355cf13b25a42ab0d055e931248666a3f8c780"
FILES = {
    "Autograde-Update-" + RELEASE + ".pyz": "b8c7c8bd83d185aafa778936f33f05877a4ebc94eb19d4ed370c84b26f455638",
    "START.html": "652d7a67a2fe2b0d88fe2f8a520f4f4007623e2e70674e9ca2d8d408494be023",
    "Mac.html": "5b7e47c46ceb5954a08287730dbbead104aee4bd78ca6670f5ac1670d04a0c50",
    "SHA256SUMS": "eb8030a030c86a8c6764f7610f80faa97280d4bf8ab53cc50ff2009e608c4054",
}
ADVICE = {
    "host": "설치 소유자 계정에서 Python 3.12 -ISB와 OpenSSH 도구를 확인하세요.",
    "location": "도구와 전달 폴더 밖의 새 절대 경로를 지정하세요. 링크와 기존 경로는 사용할 수 없습니다.",
    "catalog": "인수 도구와 같은 판의 배포 목록을 별도 경로로 확인하세요.",
    "delivery": "신청한 설치판의 ZIP, 진단판 ZIP, 서명, 공개키 네 파일의 이름과 경로를 확인하세요.",
    "publisher": "별도 경로로 확인한 발행자 지문과 이 목록의 서명, 공개키를 확인하세요.",
    "server": "서버 ZIP이 전달 목록과 다릅니다. 같은 판의 원본을 다시 받으세요.",
    "maintenance": "진단판 ZIP이 전달 목록과 다릅니다. 같은 판의 원본을 다시 받으세요.",
    "prepare": "준비 폴더의 권한과 공간, 전달 원본을 확인하세요. 이전 준비본은 그대로 두세요.",
    "changed": "검사 중 파일이 바뀌었습니다. 복사가 끝난 뒤 원본부터 다시 확인하세요.",
}


def server(edition):
    need(edition in EDITIONS, ADVICE["delivery"])
    return f"Autograde-Portal-{edition}.zip"


def rows(raw, edition):
    need(sha256(raw).hexdigest() == CATALOG, ADVICE["catalog"])
    return [trust._select(raw, name, "institution") for name in (server(edition), ARCHIVE)]


def _inventory(stage, installer):
    folders = {
        stage: {REVIEW, MAINTENANCE},
        stage / REVIEW: {"candidate"},
        stage / REVIEW / "candidate": {"portal"},
        stage / PORTAL: {installer},
        stage / MAINTENANCE: set(FILES),
    }
    snapshot = {}
    for folder, expected in folders.items():
        info = folder.lstat()
        need(stat.S_ISDIR(info.st_mode) and set(os.listdir(folder)) == expected, ADVICE["changed"])
        snapshot[folder] = trust._stamp(info)
        if folder in (stage / PORTAL, stage / MAINTENANCE):
            snapshot.update({folder / key: trust._stamp((folder / key).lstat()) for key in expected})
    return snapshot


def _prepare(stage, installer, streams):
    # Keep the installer ZIP intact. Only the four fixed names in the maintenance
    # archive can be extracted, and none of its member names determine a path.
    for sub in (REVIEW, Path(REVIEW, "candidate"), PORTAL, MAINTENANCE):
        (stage / sub).mkdir(mode=0o700)
    path = stage / PORTAL / installer["name"]
    with io._file(path) as target:
        streams[0].seek(0)
        io._transfer(streams[0], installer, target)
    mapping = {MAINTENANCE + "/" + name: name for name in FILES}
    shared._copy(streams[1], set(mapping), mapping, FILES, stage / MAINTENANCE)
    before = _inventory(stage, installer["name"])
    expected = {stage / MAINTENANCE / name: digest for name, digest in FILES.items()}
    expected[path] = installer["sha256"]
    for target, digest in expected.items():
        with trust._regular(target) as (source, size):
            size_ok = size == installer["size"] if target == path else 0 < size <= 1 << 20
            need(size_ok and file_digest(source, "sha256").hexdigest() == digest, ADVICE["changed"])
    need(_inventory(stage, installer["name"]) == before, ADVICE["changed"])


def _prepare_new(stage, edition, stream):
    """Use the receiver's reader, never execute a delivered ZIP. Publish the complete tree once."""
    stream.seek(0)
    files = installer_reader.verified_server(stream, edition, SERVER_PINS[edition])
    need(len(files) == COUNTS[edition], ADVICE["server"])
    root = stage / installer_reader.ROOT
    root.mkdir(mode=0o700)
    expected = {root: stat.S_IFDIR | 0o700}
    for name, content in files.items():
        path = root / name
        for parent in reversed(path.relative_to(root).parents):
            directory = root / parent
            if directory not in expected:
                directory.mkdir(mode=0o700)
                expected[directory] = stat.S_IFDIR | 0o700
        io._write(path, content)
        if name.endswith(".sh"):
            path.chmod(0o700)
        expected[path] = stat.S_IFREG | (0o700 if name.endswith(".sh") else 0o600)

    def inventory():
        snapshot = {}
        for path in stage.rglob("*"):
            info = path.lstat()
            need(info.st_mode == expected.get(path) and info.st_uid == os.getuid(), ADVICE["changed"])
            snapshot[path] = trust._stamp(info)
        need(snapshot.keys() == expected.keys(), ADVICE["changed"])
        return snapshot

    before = inventory()
    for name, content in files.items():
        with trust._regular(root / name) as (source, size):
            need(size == len(content) and source.read(size + 1) == content, ADVICE["changed"])
    need(before == inventory(), ADVICE["changed"])


def receive(raw, *, delivery, fingerprint, expect, output=None, new=False):
    need(type(new) is bool and (not new or output is not None), ADVICE["location"])
    need(delivery.is_absolute() and delivery.resolve(strict=True) == delivery, ADVICE["location"])
    if output is not None:
        need(output.is_absolute() and output.resolve() == output and not os.path.lexists(output)
             and not output.is_relative_to(delivery) and not delivery.is_relative_to(output), ADVICE["location"])
    items = rows(raw, expect)
    expected = shared.HEADER | {item["name"] for item in items}
    need(set(os.listdir(delivery)) == expected, ADVICE["delivery"])
    before = io._directory(delivery, expected)
    try:
        io.authorize(raw, trust._read(delivery / "delivery.json.sig"), trust._read(delivery / "publisher.pub"),
                     fingerprint)
    except (ValueError, OSError):
        raise ValueError(ADVICE["publisher"]) from None
    with ExitStack() as opened:
        streams = []
        for item, label in zip(items, ("server", "maintenance"), strict=True):
            try:
                stream, size = opened.enter_context(trust._regular(delivery / item["name"]))
                need(size == item["size"], ADVICE[label])
                io._transfer(stream, item, None)
                streams.append(stream)
            except (ValueError, OSError):
                raise ValueError(ADVICE[label]) from None
        with io.destination(output, delivery) as stage:
            if stage is not None:
                if new:
                    _prepare_new(stage, expect, streams[0])
                else:
                    _prepare(stage, items[0], streams)
            # Require stable originals up to publication, even for files read first.
            opened.close()
            need(set(os.listdir(delivery)) == expected and io._directory(delivery, expected) == before, ADVICE["changed"])
    action = "prepare-new" if new else "prepare" if output else "check"
    return dict(ok=True, action=action, schema="autograde.update-intake.v1",
                edition=expect, release=RELEASE, signature_verified=True, publisher_fingerprint=fingerprint,
                manifest_sha256=CATALOG, artifacts={row["name"]: row["sha256"] for row in items},
                prepared_files=COUNTS[expect] if new else 5 if output else 0, installed=False, production_approved=False)


def environment():
    need(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
         and sys.version_info[:2] == (3, 12) and sys.platform in ("darwin", "linux")
         and os.geteuid() == os.getuid() != 0 and os.access("/usr/bin/ssh-keygen", os.X_OK), ADVICE["host"])


def main(raw, argv=None):
    os.umask(0o077)
    cli = trust._Parser(prog="Update-Intake.pyz", description="기관용 수업 서버 설치·갱신 매체 확인", allow_abbrev=False)
    commands = cli.add_subparsers(dest="action", required=True)
    for name in ("check", "prepare", "prepare-new"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("--delivery", action="append", type=Path, required=True)
        cmd.add_argument("--expect", action="append", choices=EDITIONS, required=True)
        cmd.add_argument("--fingerprint", action="append", required=True)
        if name != "check":
            cmd.add_argument("--output", action="append", type=Path, required=True)
        cmd.add_argument("--json", action="store_true")
    values = vars(cli.parse_args(argv))
    action, machine = values.pop("action"), values.pop("json")
    if any(len(group) != 1 for group in values.values()):
        cli.error("repeated option")
    args = {name: group[0] for name, group in values.items()}
    try:
        environment()
        desk = Path(sys.argv[0]).resolve(strict=True).parent
        need(trust._read(desk / "delivery.json") == raw, ADVICE["catalog"])
        for key in ("delivery", "output"):
            if key in args:
                path = args[key].resolve()
                need(not path.is_relative_to(desk) and not desk.is_relative_to(path), ADVICE["location"])
        result = receive(raw, new=action == "prepare-new", **args)
        label = "표준판" if args["expect"] == "standard" else "Google 연동판"
        suffix = "파일 5개를 준비했습니다." if action == "prepare" else "아직 파일을 준비하지 않았습니다."
        if action == "prepare-new":
            suffix = (f"신규 설치 자료 {result['prepared_files']}개를 준비했습니다. "
                      "교직원 전용 폴더의 Autograde-Institution-Python/START-HERE.md를 확인하세요.")
        message = f"{label} · 발행자 서명과 두 ZIP 확인 완료. {suffix} 실제 설치와 운영 승인은 별도입니다."
    except (ValueError, OSError, BadZipFile, TarError, RuntimeError, EOFError) as exc:
        fallback = "delivery" if action == "check" else "prepare"
        stage = next((k for k, msg in ADVICE.items() if str(exc) == msg), fallback)
        message = ADVICE[stage]
        result = dict(ok=False, stage=stage, action=action, message=message, production_approved=False)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False) if machine else message)
    return int(not result["ok"])
