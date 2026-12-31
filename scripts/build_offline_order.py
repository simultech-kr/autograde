"""Assemble a new-install evaluation order with two externally signed inventories."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_history_delivery as original, build_portal_offline
from scripts.assisted_delivery import offline
from scripts.build_publication_install import _bundle
from scripts.qa_files import _cli_path, _read, _require

intake, trust, io = offline.intake, offline.trust, offline.io
FOLDER = "Autograde-Offline-Intake-" + intake.RELEASE
TOOL = "Offline-Intake.pyz"
CATALOG = "749a84e1ed67dfd559e95cc4f7f3504063b880abb1760c32454aa1f8ab075dd2"
ERROR = "설치판, 오프라인 도구와 검증 기록을 확인하세요."
LOCATION = offline.ADVICE["location"]


def digest(data):
    return sha256(data).hexdigest()


def guide(edition, target):
    offline.names(edition, target)
    raw = _read(ROOT / "docs/guide/portal-offline.html", 128 << 10)
    _require(digest(raw) == "b3239bd84fb83a0d7e1c5b85ef0f94c9623ed3c42765f7c5ebe844932dbd9832", ERROR)
    page = raw.decode()
    for key, value, label in (("edition", edition, offline.LABELS[edition]), ("target", target, offline.TARGETS[target])):
        page, count = re.subn(f'<select id="{key}">.*?</select>',
                             f'<select id="{key}" disabled><option value="{value}" selected>{label}</option></select>', page)
        _require(count == 1, ERROR)
    return page.replace("서명 확인과 설치 자료 준비를 마친 뒤 사용하세요.",
                        "준비한 설치판과 장비가 맞는지 확인하세요.").replace(
                        "받은 설치판과 장비 선택을 확인하세요.", "설치판과 장비가 맞는지 확인하세요.").encode()


def profiles():
    raw = _read(ROOT / "docs/testing/assets/grade196/profiles.json", 32 << 10)
    _require(digest(raw) == "4c6b3094ac0ed06628c3c32af260eaf65a48473efc62d5b912e4bfbbbbf568b6", ERROR)
    return json.loads(raw)["profiles"]


def catalog(base):
    def row(name, pin, size):
        return dict(name=name, sha256=pin, size=size, release=intake.RELEASE, audience="institution")

    _require(digest(base) == original.CATALOG, ERROR)
    rows = [row("delivery.json", original.CATALOG, len(base))]
    for key, profile in sorted(profiles().items()):
        edition, target = profile["edition"], profile["target"]
        _require(profile["release"] == intake.RELEASE and key == edition + "-" + target
                 and profile["installer_sha256"] == trust._select(base, intake.server(edition), "institution")["sha256"], ERROR)
        package, page = offline.names(edition, target)
        html = guide(edition, target)
        rows.extend([row(package, profile["sha256"], profile["bytes"]), row(page, digest(html), len(html))])
    data = dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows)
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()


def handout(media):
    pinned = original.handout(media)
    original.compare(media / original.FOLDER, pinned)
    _require(digest(pinned["SHA256SUMS"]) == original.SUMS, ERROR)
    base = pinned["delivery.json"]
    extra = catalog(base)
    _require(digest(extra) == CATALOG, ERROR)
    # Reuse only the known modules from the locally rebuilt, pinned receiver.
    with ZipFile(BytesIO(pinned[original.TOOL])) as source:
        modules = {name: source.read(name) for name in (
            "guided_receive.py", "installer_reader.py", "intake.py", "receipt_io.py", "verifier.py")}
    modules["offline.py"] = _read(ROOT / "scripts/assisted_delivery/offline.py", 64 << 10)
    modules["__main__.py"] = (
        "import sys\ntry:\n    from offline import main\nexcept ImportError:\n"
        "    sys.exit('Python 3.12 전체 패키지와 인수 도구의 지문을 확인하세요.')\n"
        f"raise SystemExit(main({base!r}, {extra!r}))\n").encode()
    for name, content in modules.items():
        compile(content, name, "exec", dont_inherit=True)
    files = {TOOL: _bundle(modules), "offline.json": extra}
    files["SHA256SUMS"] = "".join(f"{digest(files[key])}  {key}\n" for key in sorted(files)).encode()
    return files


def publish(media, desk, *, verify=False):
    _require(desk.resolve() == desk and not media.is_relative_to(desk)
             and (not desk.is_relative_to(media) or desk == media / FOLDER), LOCATION)
    files = handout(media)
    if not verify:
        with io.destination(desk, media / original.FOLDER) as stage:
            for key, payload in files.items():
                io._write(stage / key, payload)
            original.compare(stage, files)
    original.compare(desk, files)
    return dict(ok=True, action="verify" if verify else "catalog", release=intake.RELEASE,
                manifest_sha256=original.CATALOG, offline_manifest_sha256=CATALOG,
                tool_sha256=digest(files[TOOL]), sha256sums=digest(files["SHA256SUMS"]),
                orders_created=0, production_approved=False, redistribution_approved=False)


def issue(media, desk, *, expect, target, signature, offline_signature, public_key, fingerprint, output):
    _require(desk.resolve(strict=True) == desk and output.resolve() == output and not os.path.lexists(output)
             and not output.is_relative_to(media) and not output.is_relative_to(desk), LOCATION)
    package, page = offline.names(expect, target)
    files = handout(media)
    original.compare(desk, files)
    base = _read(media / original.FOLDER / "delivery.json", 1 << 20)
    _require(digest(base) == original.CATALOG, ERROR)
    key = trust._read(public_key)
    with offline.phase("publisher"):
        io.authorize(base, trust._read(signature), key, fingerprint)
    with offline.phase("offline_signature"):
        proof = io.authorize(files["offline.json"], trust._read(offline_signature), key, fingerprint)
    with io.destination(output, media) as stage:
        original.issue(media, media / original.FOLDER, expect=expect, signature=signature,
                       public_key=public_key, fingerprint=fingerprint, output=stage / "portal")
        folder = stage / "offline"
        folder.mkdir(mode=0o700)
        io._write(folder / offline.SIGNATURE, proof["delivery.json.sig"])
        io._write(folder / page, guide(expect, target))
        with offline.phase("kit"):
            build_portal_offline.build(media, expect, target, folder / package)
        result = offline.receive(base, files["offline.json"], delivery=stage, expect=expect,
                                 target=target, fingerprint=fingerprint)
        original.compare(desk, files)
    return dict(result, action="issue", orders_created=1)


def main():
    os.umask(0o077)
    parser = trust._Parser(description="기관 평가용 오프라인 신규 설치 자료 준비", allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("catalog", "verify", "issue"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        paths = ["media", "desk"]
        if name == "issue":
            paths += ["signature", "offline-signature", "public-key", "output"]
            cmd.add_argument("--expect", choices=offline.LABELS, action="append", required=True)
            cmd.add_argument("--target", choices=offline.TARGETS, action="append", required=True)
            cmd.add_argument("--fingerprint", action="append", required=True)
        for key in paths:
            cmd.add_argument("--" + key, type=_cli_path, action="append", required=True)
    values = vars(parser.parse_args())
    action = values.pop("action")
    if any(len(group) != 1 for group in values.values()):
        parser.error("repeated option")
    args = {key: group[0] for key, group in values.items()}
    try:
        intake.environment()
        result = issue(**args) if action == "issue" else publish(**args, verify=action == "verify")
    except (OSError, ValueError, RuntimeError, KeyError, BadZipFile) as exc:
        message = str(exc) if str(exc) in offline.ADVICE.values() else ERROR
        result = dict(ok=False, message=message, action=action, production_approved=False)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
