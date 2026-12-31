"""Publish an independent update verifier or issue a single externally signed review order."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import pack_assisted_update as maintenance
from scripts.assisted_delivery import intake
from scripts.build_publication_install import _bundle
from scripts.build_ubuntu_handoff import Fingerprint
from scripts.delivery_signature import verify as trust
from scripts.institution_receiving import receive as io
from scripts.portal_update.connection_release import INSTALLERS
from scripts.qa_files import _cli_path, _read, _require

FOLDER = "Autograde-Portal-Intake-" + intake.RELEASE
TOOL = "Update-Intake.pyz"
ERROR = "같은 검토판의 두 설치 ZIP, 진단판과 수령 도구를 확인하세요."
LOCATION = "도구 또는 전달 자료를 저장할 경로를 확인하세요. 기존 폴더를 덮어쓰지 않습니다."


def digest(payload):
    return sha256(payload).hexdigest()


def artifact(media, name):
    return media / name if name == intake.ARCHIVE else media / intake.PORTAL / name


def catalog(media):
    """No staging and no re-compression. Only the three reviewed ZIPs are eligible."""
    _require(media.resolve(strict=True) == media, LOCATION)
    maintenance_digest, filename = maintenance.pack(media / intake.MAINTENANCE, check=True)
    _require(filename == intake.ARCHIVE, ERROR)
    pins = {intake.server(ed): INSTALLERS[ed, 2] for ed in intake.EDITIONS}
    pins[filename] = maintenance_digest
    items = []
    for name, expected in pins.items():
        sink = Fingerprint()
        with trust._regular(artifact(media, name)) as (source, size):
            _require(0 < size <= 16 << 20, ERROR)
            while part := source.read(1 << 20):
                sink.write(part)
        item = dict(sink.item(name), release=intake.RELEASE)
        _require(item["sha256"] == expected and item["size"] == size, ERROR)
        items.append(item)
    raw = (json.dumps(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=items),
                      sort_keys=True, indent=2) + "\n").encode()
    for edition in intake.EDITIONS:
        intake.rows(raw, edition)
    return raw


def handout(media):
    from scripts.assisted_delivery.guide import render
    raw = catalog(media)
    sources = {"guided_receive.py": "portal_installer/guided_receive.py",
               "verifier.py": "delivery_signature/verify.py", "receipt_io.py": "institution_receiving/receive.py",
               "installer_reader.py": "portal_installer/prepare.py", "intake.py": "assisted_delivery/intake.py"}
    modules = {key: _read(ROOT / "scripts" / path, 64 << 10) for key, path in sources.items()}
    modules["__main__.py"] = f"from intake import main\nraise SystemExit(main({raw!r}))\n".encode()
    for name, data in modules.items():
        compile(data, name, "exec", dont_inherit=True)
    tool = _bundle(modules)
    files = {TOOL: tool, "delivery.json": raw, "START.html": render(digest(tool), digest(raw)).encode()}
    files["SHA256SUMS"] = "".join(f"{digest(files[key])}  {key}\n" for key in sorted(files)).encode()
    return files


def compare(desk, files):
    before = io._directory(desk, files.keys())
    for name, payload in files.items():
        _require(_read(desk / name, len(payload)) == payload, ERROR)
    _require(before == io._directory(desk, files.keys()), ERROR)


def publish(media, desk, *, verify=False):
    _require(desk.resolve() == desk and not media.is_relative_to(desk)
             and (not desk.is_relative_to(media) or desk == media / FOLDER), LOCATION)
    files = handout(media)
    if not verify:
        with io.destination(desk, media / intake.REVIEW) as stage:
            for key, payload in files.items():
                io._write(stage / key, payload)
            compare(stage, files)
    compare(desk, files)
    return dict(ok=True, action="verify" if verify else "catalog", release=intake.RELEASE,
                manifest_sha256=digest(files["delivery.json"]), sha256sums=digest(files["SHA256SUMS"]),
                tool_sha256=digest(files[TOOL]), orders_created=0, production_approved=False)


def bundle(media, desk):
    """Prepare a reproducible out-of-band handout. Never include orders or private material."""
    _require(desk.name == FOLDER, LOCATION)
    result = publish(media, desk, verify=True)
    files = handout(media)
    compare(desk, files)
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, content in sorted(files.items()):
            entry = ZipInfo(FOLDER + "/" + name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, content)
    payload = data.getvalue()
    target = desk.with_suffix(".zip")
    exists = os.path.lexists(target)
    if not exists:
        io._write(target, payload)
    _require(_read(target, len(payload)) == payload, ERROR)
    return dict(result, action="bundle", reused=exists, archive=target.name, archive_sha256=digest(payload))


def issue(media, desk, *, expect, signature, public_key, fingerprint, output):
    _require(desk.resolve(strict=True) == desk and output.resolve() == output and not os.path.lexists(output)
             and not output.is_relative_to(media) and not output.is_relative_to(desk), LOCATION)
    files = handout(media)
    compare(desk, files)
    raw = files["delivery.json"]
    headers = io.authorize(raw, _read(signature, 4096), _read(public_key, 4096), fingerprint)
    items = intake.rows(raw, expect)
    with io.destination(output, media) as stage:
        for key in intake.shared.HEADER:
            io._write(stage / key, headers[key])
        for item in items:
            name = item["name"]
            with trust._regular(artifact(media, name)) as (source, size), io._file(stage / name) as target:
                _require(size == item["size"], ERROR)
                io._transfer(source, item, target)
        compare(desk, files)
        result = intake.receive(raw, delivery=stage, expect=expect, fingerprint=fingerprint)
    return dict(result, action="issue", orders_created=1)


def main(argv=None):
    os.umask(0o077)
    parser = trust._Parser(description="기관 검토용 수업 서버 매체와 수령 도구 준비", allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("catalog", "verify", "bundle", "issue"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        for key in ("media", "desk"):
            cmd.add_argument("--" + key, type=_cli_path, action="append", required=True)
        if name == "issue":
            for key in ("signature", "public-key", "output"):
                cmd.add_argument("--" + key, type=_cli_path, action="append", required=True)
            cmd.add_argument("--expect", choices=intake.EDITIONS, action="append", required=True)
            cmd.add_argument("--fingerprint", action="append", required=True)
    values = vars(parser.parse_args(argv))
    action = values.pop("action")
    if any(len(group) != 1 for group in values.values()):
        parser.error("repeated option")
    args = {key: group[0] for key, group in values.items()}
    try:
        intake.environment()
        if action == "issue":
            result = issue(**args)
        elif action == "bundle":
            result = bundle(**args)
        else:
            result = publish(**args, verify=action == "verify")
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        message = str(exc) if str(exc) in (LOCATION, *intake.ADVICE.values()) else ERROR
        if action == "issue" and message == ERROR:
            message += " 발행자 지문과 서명이 검증되지 않으면 발행할 수 없습니다."
        result = dict(ok=False, message=message, action=action, production_approved=False)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
