"""Bind six browser references to the server templates for the selected release, offline.

The stock page has nine notices. Five more are supplied by the installed wheel.
Do not project a comparison version onto a separately unidentified binary.
"""
from base64 import b64decode
import json
from pathlib import Path
import re

from . import build_opening_inventory as opening
from . import institution_browser_provenance as provenance
from . import verify_pyodide_sources as upstream
from .institution_inventory import encode
from .institution_packages import digest, require
from .readiness_web_evidence import REPORT_SHA256, report_pin

SOURCE_SHA256 = "f7059aa6f6fbc092e73208efa3022201feb1edf333fedfa2470d8256bedd0188"
TREES = "browser/source-trees.json"
SELECTED = {
    "BLAKE2 · 참조 구현": "blake2", "HACL*": "hacl", "KaRaMeL · HACL* 지원 헤더": "karamel",
    "LLVM compiler-rt": "compiler-rt", "Stackframe": "stackframe", "musl": "musl",
}
MARKERS = {"blake2": "PyInit__blake2", "hacl": "./Modules/_hacl/Hacl_Hash_SHA3.c", "karamel": "KaRaMeL"}


def _current(kits, report):
    expected = opening.semver.STANDALONE_KITS.get(report.get("release"))
    require({k: digest(v) for k, v in kits.items()} == expected
            and kits.keys() == report["kits"].keys(), "두 설치판의 원본 지문을 확인하세요.")
    common = None
    for edition, raw in kits.items():
        source, items, assets = opening._browser(raw, edition)
        observed = source["page_sha256"], items, assets
        require(source == report["kits"][edition] and (common is None or common == observed),
                "두 설치판의 브라우저 실습 자료와 고지를 확인하세요.")
        common = observed
    # Both page digests matched. Inspect the two original JS slices in the
    # combined worker once, in addition to the whole-worker verification above.
    page, _ = opening.browser.server_sources(kits["standard"])
    require(digest(page) == common[0], "서버 기본 실습 화면의 지문이 다릅니다.")
    data = opening.browser.block(page, "data")
    tree = upstream.lab._embedded(data)
    wasm = b64decode(data["assets"]["pyodide.asm.wasm"], validate=True)
    notices, _ = opening.browser.notice_files(common[1])
    return tree, wasm, {n["key"]: n for n in notices}


def _compare(previous, tree, wasm, notices):
    directory = previous / "browser"
    record = json.loads(provenance._read(directory / "source-review.json", SOURCE_SHA256, 64 << 10))
    require(record["release"] == "R10.49.17" and record["files"] == upstream.lab.FILES
            and record["runtime_tree_sha256"] == tree
            and record["files"]["pyodide.asm.wasm"] == digest(wasm)
            and record["notices_sha256"] == {name: notices[name[:-4]]["sha256"] for name in provenance.NOTICES},
            "비교 기록의 Pyodide 실행 자료 5개와 고지 3개를 확인하세요.")
    raw = provenance._read(previous / TREES, provenance.TREES, 1 << 20)
    trees = json.loads(raw)
    upstream.validate(trees)
    paths = re.findall(rb"system/lib/compiler-rt/(lib/builtins/[a-z0-9_]+\.(?:c|inc))\x00", wasm)
    require(len(paths) == wasm.count(b"system/lib/compiler-rt/lib/builtins/") == 14
            and all(wasm.count(token.encode()) == 1 for token in MARKERS.values()),
            "현재 WASM의 구성 표시와 compiler-rt 경로를 확인하세요.")
    comparison = upstream.compare(trees, sorted(p.decode("ascii") for p in paths))
    require(record["inventory_sha256"] == provenance.TREES
            and all(record[key] == value for key, value in comparison.items()),
            "SDK 소스와 경로 대조 결과가 다릅니다.")
    return record, raw


def _describe(key, record):
    if key in MARKERS:
        label = {
            "blake2": "CPython 모듈 초기화 이름 PyInit__blake2를 확인했습니다. 참조 구현 파일은 특정할 수 없습니다.",
            "hacl": "Modules/_hacl/Hacl_Hash_SHA3.c 경로를 확인했습니다.",
            "karamel": "KaRaMeL 문자열을 확인했습니다. 사용한 헤더 전체를 특정할 수 없습니다.",
        }[key]
        return (f"두 설치판의 실습 WASM에서 {label} 서버 패키지에는 CPython 3.12.7에서 가져온 보충 고지가 있습니다.",
                "빌드에 포함한 소스와 수정 이력을 확인하세요. CPython 버전은 상위 프로젝트에만 해당합니다.",
                dict(wasm_marker=MARKERS[key], parent="CPython 3.12.7"))
    if key == "stackframe":
        return ("Pyodide 0.27.7의 실행 자료 5개와 Stackframe 고지가 대조 기록과 같습니다. "
                "1.3.4는 TypeScript 이식 전 비교한 패키지의 버전입니다.",
                "이식한 코드와 실제 빌드에 포함한 변경 범위를 확인하세요.",
                dict(pyodide=record["pyodide"]))
    if key == "musl":
        item = record["musl"]
        summary = (f"Emscripten 3.1.58의 musl 소스 {item['base']['sdk_files']:,}개 중 경로와 Git 파일 ID가 "
                   f"비교용 1.2.5와 {item['base']['matching']:,}개, 수정 저장소와 {item['fork']['matching']:,}개 일치합니다.")
    else:
        item = record["compiler_rt"]
        summary = (f"WASM에 남은 내장 함수 경로 {len(item['matching_wasm_paths'])}개는 SDK·LLVM 18.1.2·수정 "
                   "저장소에서 같은 Git 파일 ID를 가집니다. 17.0.4는 설명 파일에 적힌 버전입니다.")
    return (summary, "실제 빌드에 링크한 파일과 수정 이력을 확인하세요. 소스 비교만으로 독립 버전을 확정할 수 없습니다.",
            dict(sdk=record["sdk"], comparison=item, inventory_sha256=record["inventory_sha256"]))


def collect(previous: Path, kits: dict[str, bytes], report: dict) -> tuple[list[dict], dict[str, bytes]]:
    """Return pending rows, with only metadata and the pinned source file IDs."""
    require(digest(encode(report)) == report_pin(report.get("release"), REPORT_SHA256),
            "설치 구성 명세를 확인하세요.")
    pending = [item for item in report["components"] if item["group"] == "browser" and item["issues"]]
    require(len(pending) == len(SELECTED) and {item["name"] for item in pending} == SELECTED.keys(),
            "브라우저 검토 대상 6건을 확인하세요.")
    tree, wasm, notices = _current(kits, report)
    record, trees = _compare(previous, tree, wasm, notices)
    entries, files = [], {TREES: trees}
    for item in pending:
        key = SELECTED[item["name"]]
        notice = notices[key]
        pin = notice["sha256"]
        require(item["version"] == "" and item["evidence"] == pin and item["origin"] == notice["source"]
                and item["notices"] == [f"notices/{pin}.txt"] and notice["supplemental"] == (key in MARKERS),
                "브라우저 구성 항목의 고지 지문, 출처와 버전 범위를 확인하세요.")
        summary, remaining, detail = _describe(key, record)
        path = f"browser/{key}.json"
        links = [path, TREES] if key in {"compiler-rt", "musl"} else [path]
        files[path] = encode(dict(
            schema="autograde.readiness-browser-source.v1", release=report["release"], name=item["name"],
            kits=report["kits"], notice=notice, runtime_tree_sha256=tree, runtime_files=record["files"],
            comparison_sha256=SOURCE_SHA256, independent_binary_versions_confirmed=False, review_required=True,
            summary=summary, remaining=remaining, **detail))
        entries.append(dict(group="browser", name=item["name"], version="", evidence=pin, summary=summary,
                            remaining=remaining, review_required=True, files=links))
    return entries, files
