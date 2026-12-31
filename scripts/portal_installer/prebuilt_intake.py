"""Receive an offline Ubuntu server and its prebuilt web tools under one signature.

The bootstrapped verifier contains the catalog and file fingerprints. Nothing in
the delivery or the prepared tree is imported, launched or used to form a path.
"""
from contextlib import ExitStack
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import stat
import sys
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import guided_receive as shared
else:
    import guided_receive as shared

trust, io, need = shared.verifier, shared.io, shared.require
RELEASE = "7b9bba1fb0d4"
CHOICES = ("standard-amd64", "google-amd64")
TOOLS = {
    "web": {"Autograde-Web.pyz", "START.html", "result.json", "SHA256SUMS"},
    "audit": {"Autograde-Check-Web.pyz", "START.html", "SHA256SUMS"},
}
ERROR = "신청한 판의 서버 ZIP과 웹 도구 ZIP, 공개키와 통합 목록 서명을 확인하세요."
CHANGED = "검사 중 파일이 변경됐습니다. 복사가 끝난 뒤 원본에서 다시 확인하세요."
PATH = "전달 폴더와 새 준비 폴더는 링크가 없는 서로 다른 절대 경로로 지정하세요."


HOST = "설치 전용 일반 계정에서 python3.12 -ISB로 실행하세요."
ADVICE = {
    "delivery": ERROR,
    "location": PATH,
    "host": HOST,
    "publisher": "별도로 받은 공개키 지문과 두 ZIP용 통합 목록의 서명을 확인하세요.",
    "openssh": "서버에 OpenSSH 클라이언트가 필요합니다. /usr/bin/ssh-keygen을 확인하세요.",
    "server": "서버 ZIP을 대조하지 못했습니다. 같은 판의 서버 ZIP을 다시 받으세요.",
    "web": "웹 도구 ZIP을 대조하지 못했습니다. 같은 판의 웹 도구 ZIP을 다시 받으세요.",
    "prepare": "새 경로의 쓰기 권한과 여유 공간, 전달 자료의 구성을 확인하세요. 원본을 유지하세요.",
    "changed": CHANGED,
}


class Issue(ValueError):
    def __init__(self, stage):
        self.stage = stage
        super().__init__(ADVICE[stage])


def names(choice):
    need(choice in CHOICES, ERROR)
    return tuple(f"Autograde-{kind}-{RELEASE}-{choice}.zip" for kind in ("Classroom", "Web-Tools"))


def rows(raw, choice):
    pair = names(choice)
    listing = {key: trust._select(raw, key, "institution") for mode in CHOICES for key in names(mode)}
    need(len(json.loads(raw)["artifacts"]) == len(listing)
         and all(row["release"] == RELEASE and "chunks" in row for row in listing.values()), ERROR)
    return [listing[key] for key in pair]


def _inspect(stage, folders):
    need(stage.resolve(strict=True) == stage and set(os.listdir(stage)) == folders.keys(), CHANGED)
    state = {".": trust._stamp(stage.lstat())}
    for name, files in folders.items():
        path = stage / name
        need(stat.S_ISDIR(path.lstat().st_mode) and set(os.listdir(path)) == files.keys(), CHANGED)
        state[name] = io._directory(path, files.keys())
    return state


def _prepare(stage, server, tools, choice, profile):
    edition = choice.split("-")[0]
    kit = {"Autograde-Portal-" + edition + ".zip", "Autograde-Runtime-amd64.zip",
           f"Autograde-Ubuntu-Operations-{RELEASE}.zip", "Autograde-Install.pyz", "START.html", "SHA256SUMS"}
    extra = {f"{group}/{key}" for group, files in TOOLS.items() for key in files}
    need(profile["members"].keys() == kit and profile["tools"].keys() == extra, ERROR)
    folders = {"kit": profile["members"]}
    for group, files in TOOLS.items():
        folders[group] = {key: profile["tools"][f"{group}/{key}"] for key in files}
    for name in folders:
        (stage / name).mkdir(mode=0o700)
    # Reuse the same bounded, exclusive writer as the original six-file kit.
    # Reject mode changes, encrypted files and non-regular members as well.
    for stream, allowed in ((server, kit), (tools, extra)):
        with ZipFile(stream) as archive:
            members = archive.infolist()
            need(len(members) == len(allowed) and {item.orig_filename for item in members} == allowed, ERROR)
            for member in members:
                need(member.filename == member.orig_filename and (member.external_attr >> 16) in
                     {stat.S_IFREG | 0o600, stat.S_IFREG | 0o644} and member.flag_bits & ~8 == 0, ERROR)
    shared._copy(server, kit, {key: key for key in kit}, folders["kit"], stage / "kit")
    shared._copy(tools, extra, {key: key for key in extra}, profile["tools"], stage)
    # The first files can change while the second archive is being copied.
    before = _inspect(stage, folders)
    for name, files in folders.items():
        for key, expected in files.items():
            with trust._regular(stage / name / key) as (stream, size):
                need(0 < size <= 192 << 20 and file_digest(stream, "sha256").hexdigest() == expected, CHANGED)
    need(before == _inspect(stage, folders), CHANGED)
    return folders, before


def receive(raw, profiles, *, delivery, expect, fingerprint, output=None):
    need(delivery.is_absolute() and delivery.resolve(strict=True) == delivery, PATH)
    if output is not None:
        need(output.is_absolute() and output.resolve() == output and not os.path.lexists(output)
             and not output.is_relative_to(delivery) and not delivery.is_relative_to(output), PATH)
    need(profiles.keys() == set(CHOICES), ERROR)
    items = rows(raw, expect)
    expected = {*names(expect), *shared.HEADER}
    need(set(os.listdir(delivery)) == expected, ERROR)
    initial = io._directory(delivery, expected)
    with ExitStack() as opened:
        headers = {}
        for key in shared.HEADER:
            stream, size = opened.enter_context(trust._regular(delivery / key))
            need(0 < size <= 4096, ERROR)
            headers[key] = stream.read(size + 1)
            need(len(headers[key]) == size, ERROR)
        if not os.access("/usr/bin/ssh-keygen", os.X_OK):
            raise Issue("openssh")
        try:
            io.authorize(raw, headers["delivery.json.sig"], headers["publisher.pub"], fingerprint)
        except (ValueError, OSError):
            raise Issue("publisher") from None
        streams = []
        for item, stage_name in zip(items, ("server", "web"), strict=True):
            try:
                stream, size = opened.enter_context(trust._regular(delivery / item["name"]))
                need(size == item["size"], ERROR)
                io._transfer(stream, item, None)
                streams.append(stream)
            except (OSError, ValueError):
                raise Issue(stage_name) from None
        with io.destination(output, delivery) as stage:
            if stage is not None:
                try:
                    folders, snapshot = _prepare(stage, *streams, expect, profiles[expect])
                except (BadZipFile, RuntimeError, NotImplementedError, EOFError):
                    raise ValueError(ERROR) from None
            opened.close()
            need(initial == io._directory(delivery, expected) and set(os.listdir(delivery)) == expected, CHANGED)
            if stage is not None:
                need(snapshot == _inspect(stage, folders), CHANGED)
    return dict(ok=True, schema="autograde.web-intake.v1", action="prepare" if output else "check",
                release=RELEASE, arch="amd64", edition=expect.split("-")[0], signature_verified=True,
                publisher_fingerprint=fingerprint, manifest_sha256=sha256(raw).hexdigest(),
                artifacts={item["name"]: item["sha256"] for item in items},
                prepared_files=13 if output else 0, installed=False, production_approved=False)


def main(raw, profiles, argv=None):
    os.umask(0o077)
    parser = trust._Parser(prog="Web-Intake.pyz", allow_abbrev=False,
                           description="서버와 웹 도구의 발행자·설치판을 대조합니다.")
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("check", "prepare"):
        cmd = actions.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--delivery", type=Path, action="append", required=True)
        cmd.add_argument("--fingerprint", action="append", required=True)
        cmd.add_argument("--expect", action="append", choices=CHOICES, required=True)
        if action == "prepare":
            cmd.add_argument("--output", type=Path, action="append", required=True)
        cmd.add_argument("--json", action="store_true")
    options = vars(parser.parse_args(argv))
    action, machine = options.pop("action"), options.pop("json")
    if any(len(group) != 1 for group in options.values()):
        parser.error("duplicate argument")
    fallback = "delivery"
    try:
        need(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and sys.version_info[:2] == (3, 12) and os.name == "posix" and os.geteuid() == os.getuid() != 0,
             HOST)
        args = {key: seq[0] for key, seq in options.items()}
        if not __package__:
            desk = Path(sys.argv[0]).resolve(strict=True).parent
            need(not any(p.resolve().is_relative_to(desk) or desk.is_relative_to(p.resolve())
                         for p in (args["delivery"], args.get("output", args["delivery"]))), PATH)
        if action == "prepare":
            fallback = "prepare"
        result = receive(raw, profiles, **args)
        label = "표준판" if result["edition"] == "standard" else "Google 연동판"
        message = f"{label} · 발행자와 두 ZIP을 확인했습니다. "
        message += ("새 폴더에 파일 13개를 준비했습니다. web/START.html에서 임시 점검을 진행하세요."
                    if action == "prepare" else "장비를 점검한 후 준비를 진행하세요.")
    except (ValueError, OSError, RuntimeError, KeyError, BadZipFile) as exc:
        stage = exc.stage if isinstance(exc, Issue) else next(
            (key for key, label in ADVICE.items() if str(exc) == label), fallback)
        message = ADVICE[stage]
        result = dict(ok=False, action=action, stage=stage, message=message, production_approved=False)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True) if machine else message)
    return int(not result["ok"])
