"""Build a deterministic review kit for the seven pinned ZIPs of one release."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_cohort_receiving import _read
from scripts.build_compact_portal import archive, sums
from scripts.institution_packages import digest, require
from scripts.institution_receiving import receive
from scripts.portal_components import dossier, evidence
from scripts.portal_intake import catalog, intake, notices


HERE = ROOT / "scripts/portal_components"
NAME = f"Autograde-Review-{intake.RELEASE}.zip"


def screen(raw):
    page = _read(HERE / "review.html", 128 << 10).decode("utf-8")
    for token, value in (("__PAYLOAD__", b64encode(raw).decode()), ("__INDEX_SHA256__", digest(raw))):
        require(page.count(token) == 1, "검토 화면의 입력 위치를 확인하세요.")
        page = page.replace(token, value)
    for tag in ("style", "script"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        token = f"__{tag.upper()}_SHA256__"
        require(page.count(token) == 1, "화면 보호 정책을 확인하세요.")
        page = page.replace(token, b64encode(sha256(body.encode()).digest()).decode())
    return page.encode()


def bundle(media, number=52):
    files = dossier.generate(media, number)
    version = catalog.version(release=number)
    files["START.html"] = screen(files["index.json"])
    files["README.md"] = _read(HERE / "README.md", 16 << 10).replace(intake.RELEASE.encode(), version.encode())
    files["SHA256SUMS"] = sums({k: digest(v) for k, v in files.items()})
    files[f"Autograde-Review-{version}.zip"] = archive(files)
    return files


def check(folder, files):
    require(folder.resolve(strict=True) == folder and folder.is_dir(), "검사할 실제 폴더를 지정하세요.")
    expected = {folder / p for p in files}
    parents = {p for path in expected for p in path.parents if p.is_relative_to(folder) and p != folder}
    seen = set()
    for path in folder.rglob("*"):
        if path.name == ".DS_Store" and path.is_file() and not path.is_symlink():
            continue
        require(not path.is_symlink() and (path in expected or path in parents and path.is_dir()),
                "키트에 예상하지 않은 파일 또는 링크가 있습니다.")
        if path in expected:
            rel = path.relative_to(folder).as_posix()
            require(_read(path, len(files[rel])) == files[rel], f"파일 내용이 다릅니다. {rel}")
            seen.add(path)
    require(seen == expected, "키트에 필요한 파일이 없습니다.")


def run(media, output, verify, number=52):
    root = media.resolve(strict=True)
    output = output.absolute()
    sources = {catalog.source(root, name, release=number).parent for name in catalog.names(release=number)}
    sources.add(root / (evidence.BOARD + "-corrected"))
    require(not any(output.resolve().is_relative_to(p) for p in sources),
            "원본 설치·갱신·검토 자료 밖의 새 폴더를 지정하세요.")
    files = bundle(root, number)
    if verify:
        check(output, files)
    else:
        with receive.destination(output, root / (evidence.BOARD + "-corrected")) as stage:
            for key, data in sorted(files.items()):
                path = stage / key
                require(path.is_relative_to(stage) and ".." not in path.parts, "출력 경로를 확인하세요.")
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                receive._write(path, data)
            check(stage, files)
    data = json.loads(files["index.json"])
    filename = f"Autograde-Review-{data['release']}.zip"
    return {"operation": "check" if verify else "build", "release": data["release"],
            "archive": filename, "sha256": digest(files[filename]), "size": len(files[filename]),
            "index_sha256": digest(files["index.json"]), "files_in_zip": len(files)-1,
            "profiles": data["profiles"], "update": data["update"], "counts": data["counts"],
            "unique_packages": data["unique_packages"], **notices.FLAGS}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--compare-previous", action="store_true",
                      help="Compare the six dependency ZIPs and server inputs to the previous release")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--release", type=int, choices=catalog.RELEASES, default=52)
    args = parser.parse_args()
    if args.compare_previous and args.check:
        parser.error("--check requires --output")
    try:
        report = (evidence.compare_dependencies(args.media.resolve(strict=True), args.release)
                  if args.compare_previous else run(args.media, args.output, args.check, args.release))
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, f"검토 자료 확인 실패. {exc}\n")


if __name__ == "__main__":
    main()
