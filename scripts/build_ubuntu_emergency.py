"""Create the pinned disaster recovery tool and the browser-only faculty checklist."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_publication_operations as kit, build_board_restore_setup as preparation
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import BOARD, resolve

NAME = f"Autograde-Recovery-{BOARD}.pyz"
PAGE = f"Autograde-Ubuntu-Recovery-{BOARD}.html"
BUNDLE = f"Autograde-Ubuntu-Emergency-{BOARD}"
FOLDER = ROOT / "scripts/portal_installer"
ERROR = "복구 도구와 지정한 설치판의 운영 ZIP, 수령 도구, 점검표를 대조하세요."


def build():
    profile = resolve(BOARD)
    profile.check_evidence()
    tool = kit.tools(release=BOARD)[kit.TOOL]
    with ZipFile(BytesIO(tool)) as archive:
        files = {n: archive.read(n) for n in archive.namelist()}
    _require(set(files) == {"__main__.py", "transfer_check.py", "transfer_content.py",
             "relocation.py", "transfer_publications.py", "portal_boot.py", "reboot_check.py"}, ERROR)
    files["transfer_review.py"] = files.pop("__main__.py")
    main = _read(FOLDER / "emergency.py", 65536)
    _require(main.count(f'RELEASE = "{BOARD}"'.encode()) == 1, ERROR)
    compile(main, "__main__.py", "exec", dont_inherit=True)
    files["__main__.py"] = main
    return kit.review.first._archive(files)


def render():
    page = _read(FOLDER / "ubuntu_emergency.html", 65536).decode()
    _require(page.count("@@RELEASE@@") == 1, ERROR)
    page = page.replace("@@RELEASE@@", BOARD)
    for tag in ("script", "style"):
        start, stop, slot = f"<{tag}>", f"</{tag}>", f"@@{tag.upper()}@@"
        _require(page.count(start) == page.count(stop) == page.count(slot) == 1, ERROR)
        body = page.split(start)[1].split(stop)[0].encode()
        page = page.replace(slot, b64encode(sha256(body).digest()).decode("ascii"))
    _require("@@" not in page, ERROR)
    return page.encode()


def contents(media):
    profile = resolve(BOARD)
    _require(media.resolve(strict=True) == media and
             kit.publish(media, media / (profile.kit + ".zip"), True, release=BOARD) == profile.operations, ERROR)
    installer = preparation.build()
    _require(_read(media / preparation.NAME, len(installer)) == installer, ERROR)
    return {NAME: build(), PAGE: render(), preparation.NAME: installer,
            profile.kit + ".zip": _read(media / (profile.kit + ".zip"), 1 << 20)}


def manuals():
    """Offline documents refer to neighbours in the kit, never a source checkout."""
    docs = {}
    for name, source in (("README.md", "ubuntu-emergency-recovery"), ("REPLACEMENT.md", "ubuntu-board-restore"),
                         ("INTAKE.md", "ubuntu-board")):
        text = _read(ROOT / "docs/operations" / (source + ".md"), 65536).decode()
        text = text.replace("](ubuntu-board-restore.md", "](REPLACEMENT.md").replace("](ubuntu-board.md", "](INTAKE.md")
        text = text.replace("](../testing/assets/seat140/recovery.html)", f"]({PAGE})")
        text = re.sub(r"\]\(\.\./testing/assets/seat13[89]/([a-z]+\.html)\)", r"](\1)", text)
        text = text.replace("[시험 범위와 한계](../testing/ubuntu-emergency-recovery.md)를 먼저 확인하세요.",
                            "이 자료는 기관 인수 시험용입니다. 실제 기관 장비와 인증 계정, 백업 보관소에서 별도로 검증해야 합니다.")
        text = re.sub(r" · \[검증 범위와 남은 과제\]\([^)]+\)", "", text)
        text = re.sub(r" \[(오류 화면 예시|교수자 현황판 읽기|시험한 범위와 남은 항목)\]\([^)]+\)", "", text)
        text = re.sub(r" \[데스크톱 예시\].*?사용합니다\. 웹에 공개된 예시 화면만으로", " 화면만으로", text)
        if name == "INTAKE.md":
            text = text.replace("`START.html`", "`autograde-new/START.html`")
        _require("](../" not in text and "](http" not in text, ERROR)
        docs[name] = text.encode()
    return docs


def previous_page(seat, name):
    proofs = ROOT / "docs/testing/assets" / seat
    listing = _read(proofs / "SHA256SUMS", 65536).decode().splitlines()
    body = _read(proofs / name, 131072)
    _require(listing.count(f"{sha256(body).hexdigest()}  {name}") == 1, ERROR)
    return body


def package(media):
    from scripts.portal_installer import emergency_manual
    files = contents(media)
    docs = manuals()
    files.update(docs)
    files["START.html"] = emergency_manual.render(docs, BOARD, PAGE)
    for name in ("readiness.html", "receive.html", "handover.html", "restore.html"):
        files[name] = previous_page("seat139" if name == "restore.html" else "seat138", name)
    files["SHA256SUMS"] = "".join(f"{sha256(value).hexdigest()}  {key}\n"
                                    for key, value in sorted(files.items())).encode()
    return kit.review.first._archive(files, BUNDLE + "/")


def publish(media, target, verify=False):
    _require(target.parent.resolve(strict=True) == target.parent, ERROR)
    if target.name == BUNDLE + ".zip":
        data = package(media)
    else:
        _require(target.name in (NAME, PAGE), ERROR)
        data = contents(media)[target.name]
    if not verify:
        _require(not os.path.lexists(target), ERROR)
        _write(target, data)
    _require(_read(target, len(data)) == data, ERROR)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--release", required=True, action="append", choices=(BOARD,))
    cli.add_argument("--media", required=True, type=_cli_path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    _require(args.release == [BOARD], ERROR)
    os.umask(0o077)
    target = args.output or args.verify
    print(publish(args.media, target, args.verify is not None), target.name)
