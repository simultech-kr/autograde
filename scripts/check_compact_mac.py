"""Compare issued Mac 1.13 files with the original app and review, without execution.

Only the two exact, archived releases are accepted. A fresh local compilation
will have its own identity and must be reviewed before it is added here.
"""
from __future__ import annotations

from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import bicycle_compact_mac as compact, bicycle_notice_page as reader
from scripts import verify_bicycle_delivery as check
from scripts.bicycle_mac_payload import APP, LAUNCHER, SEAL, identify
from scripts.build_bicycle_review import digest, encode
from scripts.verify_bicycle_delivery import require

RELEASE = "2b40188a294aa2bda7df5c1b16e7dce612a098ac6e487b3ec69d5d56bf08ceaf"


def package(file):
    return "/".join(file.split("/")[:2]) if file.startswith("@") else file.split("/", 1)[0]


def compare(original, actual, kept):
    omitted = {p for p in original if p.startswith(compact.MODULES)
               and p.removeprefix(compact.MODULES) not in kept}
    references = {compact.RES + name for name in (compact.SCOPE, "Notices.html", "QuizBrief.html")}
    require(original.keys() - actual.keys() == omitted, "실행에 필요한 파일이 빠졌거나 제외 목록이 다릅니다.")
    require(actual.keys() - original.keys() == references, "경량판에 원하지 않은 파일이 있습니다.")
    changed = {p for p in original.keys() & actual.keys() if original[p] != actual[p]}
    require(changed == {"Contents/Info.plist", LAUNCHER, SEAL}, "유지할 원본과 다른 내용이 있습니다.")
    return dict(unchanged=len(original)-len(omitted)-len(changed), excluded=len(omitted),
                added=sorted(references), updated=sorted(changed))


def verify(parent, review, current):
    base, source = compact.source_files(parent, review)
    receipt = check.verify_folder(current, RELEASE, omit_app=True)
    release, _ = identify(current / APP, original=True)
    require((release.version, release.build) == compact.mac.COMPACT and
            receipt[check.ZIP] == release.archive, "검토한 경량판과 다릅니다.")
    actual = check.compare_app(current, release.files)
    compact.check_resources(current / APP)
    with ZipFile(parent / check.ZIP) as z:
        kept, scope = compact.plan(z, base, source)
    facts = compare(base, actual, kept)
    report = json.loads((current / "CHECK.json").read_bytes())
    require(report["compact"] == scope and actual[compact.RES + compact.SCOPE] == digest(encode(scope))
            and report["sha256"] == release.archive and report["production_approved"] is False
            and report["notarized"] is False, "서명된 앱과 외부 확인 기록이 다릅니다.")
    require(digest(reader.render(review, kept)) == actual[compact.RES + "Notices.html"],
            "고지 화면을 같은 원본에서 재현할 수 없습니다.")
    rows = [r for r in json.loads((review / "review.json").read_bytes())["components"]
            if "mac-app" in r["targets"]]
    counts = reader._owners(rows, kept)
    require(sum(counts.values()) == len(kept), "출처를 연결하지 못한 웹 파일이 있습니다.")
    open_rows = [dict(id=r["id"], name=r["name"], version=r["version"], files=counts[r["id"]])
                 for r in rows if not r["notices"]]
    packages = sorted(set(map(package, kept)))
    return dict(mac=release.version, build=release.build, sha256=release.archive, parent_sha256=source,
                server=release.server, diff=facts, web=scope["selected"], packages=packages,
                notice_inventory_rows=len(rows), web_paths_with_files=len(counts),
                original_missing_notice_rows=open_rows, bundled_code_review_complete=False,
                production_approved=False, license_review_complete=False, notarized=False)


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("parent", "review", "current"):
        cli.add_argument("--"+name, required=True, type=Path)
    try:
        print(encode(verify(**vars(cli.parse_args()))).decode(), end="")
    except (OSError, ValueError, BadZipFile) as error:
        cli.error(str(error))
