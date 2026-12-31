"""Trace bundled components from each approved input review to the original R10.49.32 evidence."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.verify_bicycle_delivery import fingerprint, require, verify_folder

CURRENT = "40ff5ccd79fcb3f286c61c982c4d548ea27c570747780765c418b8321246ce23"
REVIEWS = {
    CURRENT: ("1.10.0", "R10.49.41"),
    "c525a560228dbf58a4405875490d0a7f86d90909dba1eb69700ef3243266932d": ("1.11.0", "R10.49.43"),
    "e52516a873f1d45d4d9408299f0736c2514c8452c7985030ae79fe3e81594a29": ("1.12.0", "R10.49.44"),
}
REFERENCE = "2fed9660006d6b55ec001e0a940590e4f6c9ffb8fd85db2b8d983f83dff83f4e"
BROWSER = "browser/index.json"
BABEL = "web/babel/babel-inputs.json"
FETCH = "web/web/fetch.json"
PARENTS = {
    "BLAKE2 · 참조 구현": ("CPython", "수정한 참조 구현", BROWSER),
    "HACL*": ("CPython", "SHA3 소스 한 파일 일치", BROWSER),
    "KaRaMeL · HACL* 지원 헤더": ("CPython", "수정한 지원 헤더", BROWSER),
    "LLVM compiler-rt": ("Emscripten", "SDK 내장 함수 비교", BROWSER),
    "Stackframe": ("Pyodide", "TypeScript 이식본", BROWSER),
    "musl": ("Emscripten", "SDK의 수정된 libc", BROWSER),
    "babel-packages": ("next", "재현한 번들", BABEL),
    "undici/lib/web/fetch": ("undici", "내장 fetch 구현", FETCH),
}


def relate(components, prior):
    """Names alone do not identify the runtime, especially the three CPython uses."""
    matches = []
    for row in components:
        if row["version"]:
            continue
        name = row["name"]
        require(name in PARENTS, "검토할 구성품이 변경됐습니다.")
        parent, kind, source = PARENTS[name]
        chain = [r for r in prior if r["name"] == name and r["evidence"] == row["evidence"]]
        group = row["group"].removesuffix("-nested")
        hosts = [r for r in components if r["name"] == parent and r["group"] == group
                 and r["targets"] == row["targets"] and r["version"]]
        require(len(chain) == len(hosts) == 1 and not chain[0]["version"], "원본 대조 기록 또는 상위 구성품 불일치")
        matches.append((row, hosts[0], chain[0], kind, source))
    expected = Counter({name: 1 if source == FETCH else 2 for name, (_, _, source) in PARENTS.items()})
    require(Counter(row["name"] for row, *_ in matches) == expected
            and len({row["id"] for row, *_ in matches}) == 15, "배포 위치 15건을 확인하세요.")
    return matches


def resolve(review, reference):
    return _resolve(review, reference, fingerprint(review / "SHA256SUMS"))


def _resolve(review, reference, pin):
    require(pin in REVIEWS, "SHA256SUMS 지문을 확인하세요.")
    current = verify_folder(review, pin)
    old = verify_folder(reference, REFERENCE)

    def read(root, name):
        data = (root / name).read_bytes()
        digest = (current if root == review else old)[name]
        require(hashlib.sha256(data).hexdigest() == digest, "검토 파일이 변경됐습니다.")
        return json.loads(data)

    report = read(review, "review.json")
    base = read(reference, "review.json")
    require((report["mac_version"], report["release"], base["release"]) == (*REVIEWS[pin], "R10.49.32")
            and report["pinned_inputs"]["reference"] == REFERENCE
            and report["production_approved"] is False and report["complete_sbom"] is False, "검토 범위 불일치")
    browser, babel, fetch = (read(reference, file) for file in (BROWSER, BABEL, FETCH))
    inventory = read(review, "inventory/mac-app.json")
    prefix = "Contents/Resources/Room/Autograde-Institution-Python/source/web/node_modules/next/dist/compiled/babel-packages/"
    require({k.removeprefix(prefix): v for k, v in inventory.items() if k.startswith(prefix)} == babel["outputs"]
            and len(babel["outputs"]) == 2 and not babel["version"], "Mac 앱의 Babel 번들이 다릅니다.")
    matches = relate(report["components"], base["rows"])
    for row, host, _, _, source in matches:
        evidence = row["evidence"]
        if source == BROWSER:
            versions = {"CPython": browser["lock"]["python"], "Pyodide": browser["lock"]["version"],
                        "Emscripten": browser["lock"]["platform"].removeprefix("emscripten_").replace("_", ".")}
            require(browser["independent_binary_versions_confirmed"] is False
                    and versions[host["name"]] == host["version"]
                    and any(item["name"] == row["name"] and item["evidence"] == evidence
                            and not item["independent_version"] for item in browser["items"]), "브라우저 실행 환경 불일치")
        elif source == BABEL:
            require(babel["host"] == "next@" + host["version"] and babel["outputs"]["package.json"] == evidence,
                    "Next.js와 내장 번들 불일치")
        else:
            require(fetch["independent_version_confirmed"] is False and fetch["notice_sha256"] == evidence
                    and fetch["parent_sha256"] == host["evidence"] and fetch["parent_version"] == host["version"],
                    "undici 패키지 또는 고지 불일치")
    return matches, current, old


def render(review, reference):
    pin = fingerprint(review / "SHA256SUMS")
    matches, current, old = _resolve(review, reference, pin)
    mac, release = REVIEWS[pin]
    lines = ["# Autograde Python · 내장 구성품 버전 대조", "",
             f"Mac {mac}과 기관판 {release}의 내부 검토용 자료입니다. **판매·재배포 미승인** 상태입니다.",
             "배포 위치 15건, 구성품 8종 모두 상위 제품과 이전 근거가 일치했습니다. 독립 버전이 새로 확인된 항목은 0건입니다.",
             "상위 제품 버전과 비교용 원본 버전은 내장 코드의 독립 버전으로 사용하지 마세요. 기존 구성품 목록과 고지 파일은 그대로 유지합니다.",
             "", "## 배포 위치별 대조", "",
             "| 검토 번호 | 적용 위치 | 구성품 | 독립 버전 | 상위 제품·버전 | 상위 검토 번호 | 연결 근거 |",
             "|---|---|---|---|---|---|---|"]
    for row, host, prior, kind, _ in matches:
        target = "Mac 앱" if row["targets"] == ["mac-app"] else "기관 두 판"
        lines.append(f"| {row['id']} | {target} | `{row['name']}` | 미확인 | {host['name']} {host['version']} "
                     f"| {host['id']} | {kind} · {prior['code']} |")
    lines += ["", "## 구성품별 확인 사항", "",
              "근거 지문은 고지문 또는 패키지 메타데이터의 SHA-256입니다. 실행 파일의 지문과 구분하세요.",
              "아래 대조 결과는 R10.49.32의 검토 기록에서 가져왔습니다. 근거 파일 경로는 그 검토 폴더를 기준으로 합니다."]
    seen = set()
    for row, _, prior, _, source in matches:
        if row["name"] in seen:
            continue
        seen.add(row["name"])
        name = row["name"].replace("*", r"\*")
        lines += ["", f"### {name} · {prior['code']}", "", prior["finding"], "", "**후속 확인** · " + prior["remaining"],
                  "", f"근거 파일 `{source}` · 항목 지문 `{row['evidence']}`"]
    lines += ["", "## 대조한 원본의 SHA-256", "",
              "각 폴더의 SHA256SUMS와 전체 파일을 확인한 뒤 원본 기록을 연결했습니다. 현장 설치 상태와 라이선스 적합성은 별도 검토가 필요합니다.",
              "", "| 원본 | SHA-256 |", "|---|---|",
              f"| {release} SHA256SUMS | `{pin}` |", f"| {release} review.json | `{current['review.json']}` |",
              f"| R10.49.32 SHA256SUMS | `{REFERENCE}` |"]
    for file in ("review.json", BROWSER, "browser/source-trees.json", BABEL, FETCH):
        lines.append(f"| R10.49.32 {file} | `{old[file]}` |")
    return ("\n".join(lines) + "\n").encode()


def publish(output, data):
    output = output.absolute()
    require(output.suffix == ".md" and output.parent.resolve(strict=True) == output.parent
            and not os.path.lexists(output), "새 Markdown 파일 경로를 지정하세요.")
    with TemporaryDirectory(dir=output.parent) as folder:
        stage = Path(folder) / "report.md"
        stage.write_bytes(data)
        stage.chmod(0o600)
        os.link(stage, output)
    return hashlib.sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("review", "reference", "output"):
        parser.add_argument("--" + option, required=True, type=Path)
    args = parser.parse_args()
    try:
        require(not any(args.output.resolve().is_relative_to(p.resolve()) for p in (args.review, args.reference)),
                "원본 폴더 밖의 출력 경로를 지정하세요.")
        print(publish(args.output, render(args.review, args.reference)), args.output.name, sep="  ")
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
