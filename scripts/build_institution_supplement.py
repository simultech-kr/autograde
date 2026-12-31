"""Assemble a separate, reproducible R10.49.17 technical evidence packet."""
import argparse
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_institution_review as delivery
from scripts import institution_rust_supplement as rust
from scripts import institution_web_supplement as web
from scripts import prepare_offline_classroom as offline
from scripts.build_python_handoff import checksums
from scripts.institution_packages import digest, require


GUIDE = """# Python 수업 평가판 R10.49.17 · 기관 검토 보충 자료

전산 담당자는 기존 review-v2의 35개 검토 항목과 함께 읽어 주세요.
이 자료는 기존 설치본의 출처를 설명합니다. 이후 개발 버전의 의존성이나 직접 설치한 Node.js는 포함하지 않습니다.
원본 명세, 판정, 배포 승인 상태를 변경하지 않습니다.

| 확인할 질문 | 근거 | 남은 과제 |
| --- | --- | --- |
| SWC에 사용된 Rust 패키지에 원문이 빠져 있나요? | [대조표](rust/review.csv)에서 자체 원문이 없는 70건을 확인합니다. 37건은 SWC 소스와 버전을 대조했습니다. 기존 참조 20건도 구분했습니다. | [판정 기준](rust/README.md)에 따라 React 버전 차이 11건과 별도 고지 원문 미확인 2건을 먼저 검토하세요. 바이너리에 실제 포함됐는지 별도로 확인합니다. |
| 웹 설치 묶음 4개에 포함된 fetch의 출처가 같나요? | [웹 대조 결과](web/README.md)와 [파일별 지문](web/evidence.json)에서 JavaScript 11개와 고지문 1개를 확인합니다. | 내장 소스와 독립 패키지의 버전을 구분합니다. |
| fontkit의 고지문이 설치된 버전에도 적용되나요? | [후속 고지문](web/fontkit-LICENSE.txt)을 별도로 보관했습니다. | 입력 시점보다 70개 커밋 뒤에 추가한 원문입니다. 적용 범위를 확인하세요. |

숫자는 서로 다른 검토 단위를 가리킵니다. Rust 하위 패키지 수를 기존 검토 항목 수에서 빼지 않습니다.
우선 검토할 항목과 수량은 [summary.json](summary.json)에서 확인할 수 있습니다.

별도 경로로 전달받은 체크섬과 압축 파일을 먼저 대조하세요. 압축을 풀고 해당 폴더에서
`shasum -a 256 -c SHA256SUMS`로 개별 파일을 확인합니다.
`rust/original.zip`은 오프라인 재검증용 원본입니다. 표와 설명은 압축을 다시 풀지 않고 열 수 있습니다.
이 묶음에는 기관의 서명이나 배포 승인이 없습니다.
"""


def collect(review, bundles, web_folder, rust_archive):
    # Check both inputs against the immutable receipt before opening the ZIP.
    web_files = web.build(review, bundles, sources=web_folder)
    report = rust.verify(review, rust_archive)
    original = offline.local(rust_archive, 1 << 20)
    require(digest(original) == rust.ZIP_SHA256, "Rust 검토 자료가 변경되었습니다.")
    counts = Counter(row["kind"] for row in report["rows"].values())
    require(counts == {"workspace": 37, "workspace-version-differs": 11, "existing-repository": 20,
                       "unresolved": 2}, "Rust 패키지 검토 범위가 다릅니다.")
    summary = dict(release="R10.49.17", review_sha256sums=rust.REVIEW, existing_review_items=35,
                   production_approved=False, signed=False, rust=counts, rust_zip_sha256=rust.ZIP_SHA256,
                   web_sha256sums=web.SUMS_SHA, fetch_files_matched=12, fontkit_notice="later-commit")
    files = {"README.md": GUIDE.encode(), "rust/original.zip": original,
             "summary.json": (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode()}
    with ZipFile(BytesIO(original)) as bundle:
        names = {"README.md", "review.csv", "review.json", "SHA256SUMS"}
        names.update(f"references/{pin}.txt" for _, _, pin in rust.REPOS.values())
        require(sorted(bundle.namelist()) == sorted(names), "Rust 검토 자료 목록이 다릅니다.")
        files.update({"rust/" + name: bundle.read(name) for name in names})
    files.update({"web/" + name: data for name, data in web_files.items()})
    files["SHA256SUMS"] = checksums(files)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("review", "offline", "web", "rust"):
        parser.add_argument("--" + key, type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    for key in ("output", "archive", "check", "check-archive"):
        group.add_argument("--" + key, type=Path)
    args = parser.parse_args()
    try:
        sources = [offline._location(Path(os.path.abspath(x))) for x in
                   (args.review, args.offline, args.web, args.rust)]
        target = offline._location(Path(os.path.abspath(args.output or args.archive or args.check or args.check_archive)))
        creating = bool(args.output or args.archive)
        if creating:
            require(not any(target.is_relative_to(src) for src in sources),
                    "검토 원본과 다른 새 위치를 지정하세요.")
        files = collect(*sources)
        publish = delivery.bundle_archive if args.archive or args.check_archive else delivery.publish
        pin = publish(files, **{"output" if creating else "check": target})
        print(json.dumps(dict(sha256=pin, entries=len(files), production_approved=False)))
    except (OSError, ValueError, KeyError, BadZipFile, offline.Stop) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
