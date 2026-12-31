"""Create one offline order sheet from a verified, approved installer catalog."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_publication_handoff as delivery
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

TEMPLATE = Path(__file__).with_name("portal_installer") / "ubuntu_choice.html"


def render(folder, release):
    profile = delivery.resolve(release)
    raw = _read(folder / "delivery.json", 65536)
    delivery.shared._verify_catalog(folder, delivery._approved_files(raw, profile))
    choices = []
    for arch in delivery.ARCHES:
        for edition in delivery.EDITIONS:
            name = delivery.filename(edition, arch, release=release)
            row = delivery.trust._select(raw, name, "institution")
            _require(row["release"] == release, "선택한 설치판과 배포 목록이 다릅니다.")
            choices.append(dict(arch=arch, edition=edition, name=name, size=row["size"], sha256=row["sha256"]))
    page = _read(TEMPLATE, 32768).decode()
    for token, value in (("@@VERSION@@", release), ("@@PACKAGES@@", json.dumps(choices, sort_keys=True))):
        _require(page.count(token) == 1, "설치판 선택 서식을 확인하세요.")
        page = page.replace(token, value)
    _require(page.count("<script>") == page.count("</script>") == page.count("@@SCRIPT@@") == 1,
             "설치판 선택 화면의 스크립트를 확인하세요.")
    script = page.split("<script>")[1].split("</script>")[0]
    return page.replace("@@SCRIPT@@", b64encode(sha256(script.encode()).digest()).decode()).encode()


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--catalog", type=_cli_path, required=True)
    cli.add_argument("--release", choices=delivery.PROFILES, required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    os.umask(0o077)
    target = args.output or args.verify
    _require(target.suffix == ".html" and target.parent.resolve(strict=True) == target.parent and
             not target.is_relative_to(args.catalog), "검증 도구와 분리한 HTML 파일 경로를 선택하세요.")
    page = render(args.catalog, args.release)
    if args.output:
        _write(target, page)
    _require(_read(target, len(page)) == page, "설치판 선택 화면을 확인하세요.")
    print(sha256(page).hexdigest(), target.name)


if __name__ == "__main__":
    main()
