"""Bind the existing offline Pyodide source comparisons to the reviewed student labs."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from . import institution_feedback_browser as browser
from . import verify_pyodide_sources as upstream
from .institution_packages import digest, require


REFERENCE = "24f3138cab739e701d04257d0558728a7836b3a32580be681966d503f6da609f"
TREES = "6c3de23a9b116fa781c93408b69d3ab0e5c6eb45062abf87cb33fce638b67c24"
STUDENT = "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693"
NOTICES = ("stackframe.txt", "musl.txt", "compiler-rt.txt")


def _read(path, pin, limit):
    data = browser.portal.kit._read(path, limit)
    require(digest(data) == pin, f"{path.name}의 검토 대상과 SHA-256이 다릅니다.")
    return data


def _compare(raw, trees, prior, *, release=browser.RELEASE):
    upstream.validate(trees)
    require(prior["release"] == "R10.49.7" and prior["files"] == upstream.lab.FILES
            and prior["source_trees_sha256"] == upstream.PINS
            and prior["source_files_sha256"] == {k: item[1] for k, item in upstream.PUBLIC.items()},
            "소스 출처 대조 기준을 확인하세요.")
    with ZipFile(BytesIO(raw)) as z:
        require(z.namelist() == [browser.review.PAGE], "학생용 실습 원본이 필요합니다.")
        page = browser.reader._member(z, browser.review.PAGE, browser.reader._MAX_HTML)
    # _page checks the five embedded files (including the two individual
    # JS slices of the combined worker), the adapter and the complete notices.
    items, _, tree = browser.review._page(page, "data")
    _, texts = browser.portal.notice_files(items)
    pins = {name: digest(texts["notices/" + name]) for name in NOTICES}
    require(pins == prior["notices_sha256"] == {k: upstream.lab.REFS[k][1] for k in NOTICES},
            "학생용 파일과 원본의 보충 고지가 다릅니다.")
    paths = upstream.sdk._markers(raw)
    comparisons = upstream.compare(trees, paths)
    require(all(prior[key] == value for key, value in comparisons.items()),
            "WASM에 남은 경로와 SDK 파일 기록을 확인하세요.")
    return dict(schema="autograde.institution-browser-source-check.v1",
                release=release, reference_release=prior["release"], reference_sha256=REFERENCE,
                student=browser.STUDENT, student_sha256=digest(raw), page_sha256=digest(page),
                runtime_tree_sha256=tree, files=upstream.lab.FILES, notices_sha256=pins,
                pyodide=prior["pyodide"], sdk=prior["sdk"], source_trees_sha256=upstream.PINS,
                inventory_sha256=TREES, source_urls=prior["source_urls"], **comparisons,
                independent_binary_versions_confirmed=False, publisher_verified=False,
                production_approved=False, license_review_complete=False)


def _guide(record):
    musl, crt = record["musl"], record["compiler_rt"]
    rows = "\n".join(f"| `{name}` | `{pin}` |" for name, pin in sorted(record["files"].items()))
    links = "\n".join(f"- [{name}](../notices/{pin}.txt)" for name, pin in record["notices_sha256"].items())
    return f"""# 학생용 Python 실습의 소스 출처 대조

{record["release"]} 자전거 연습 ZIP에서 Pyodide 0.27.7 실행 자료 5개와 고지 원문 3개를 직접 읽었습니다. R10.49.7의 공개 소스 대조 기록과 일치했습니다. 이번 점검은 오프라인으로 진행했습니다. 두 버전 전체가 같다는 뜻은 아닙니다.

## 현재 배포 파일에서 확인한 내용

학생용 `{record["student"]}`의 SHA-256은 `{record["student_sha256"]}`입니다. 두 JavaScript 파일은 결합된 워커에서 원본 파일 길이만큼 각 구간을 대조했습니다. 나머지 세 파일은 HTML에 내장된 원래 바이트를 대조했습니다.

| Pyodide 실행 자료 | SHA-256 |
| --- | --- |
{rows}

## 버전 숫자를 읽는 방법

- **Stackframe**의 1.3.4는 Pyodide에서 TypeScript로 옮긴 코드와 비교한 원본 패키지의 버전입니다. 학생 장비에 독립적으로 설치된 버전은 확인하지 않았습니다.
- **musl**의 1.2.5는 비교한 소스의 버전입니다. Emscripten 3.1.58의 {musl['base']['sdk_files']:,}개 파일 중 기본 저장소와 {musl['base']['matching']:,}개, 수정 저장소와 {musl['fork']['matching']:,}개의 경로와 Git 파일 ID가 일치합니다.
- **compiler-rt**의 17.0.4는 설명 파일에 적힌 값입니다. 내장 함수 관련 파일 {crt['base']['sdk_files']}개 중 LLVM 18.1.2와 {crt['base']['matching']}개, 수정 저장소와 {crt['fork']['matching']}개가 일치합니다. 이번 학생용 WASM에서 다시 읽은 경로 {len(crt['matching_wasm_paths'])}개는 세 소스에서 모두 일치했습니다.

각 소스의 비교 결과만으로 개별 바이너리 버전, 전체 빌드 과정, 실제 실행 여부와 고지 적용 범위를 확정할 수 없습니다. 구성표의 미확인 버전은 그대로 유지합니다.

## 검토 자료

현재 [파일별 대조 결과](source-review.json)의 `source_urls`에 공개 소스 위치가 있습니다. [비교한 경로와 Git 파일 ID](source-trees.json)는 [이전 공개 소스 대조 기록](reference-r10.49.7.json)과 함께 읽으세요. 이전 기록의 배포 파일 정보는 R10.49.7에만 해당합니다. 고지 원문은 기관 검토 묶음의 공통 폴더를 사용합니다.

{links}
""".encode()


def collect(folder: Path, sources: Path, *, release=browser.RELEASE) -> tuple[dict, dict[str, bytes]]:
    require(release in (browser.RELEASE, browser.FOLLOWUP, browser.GUIDED), "검토 대상 버전을 확인하세요.")
    reference = _read(sources / upstream.REPORT, REFERENCE, 64 << 10)
    trees = _read(sources / upstream.INVENTORY, TREES, 1 << 20)
    student = _read(folder / browser.STUDENT, STUDENT, 8 << 20)
    record = _compare(student, json.loads(trees), json.loads(reference), release=release)
    payload = upstream.sdk._encode(record, pretty=True) + b"\n"
    files = {"browser/README.md": _guide(record), "browser/source-review.json": payload,
             "browser/source-trees.json": trees, "browser/reference-r10.49.7.json": reference}
    summary = dict(release=record["release"], reference_release=record["reference_release"],
                   pyodide=record["pyodide"]["version"], runtime_files=len(record["files"]),
                   notices=len(record["notices_sha256"]), source_trees=len(record["source_trees_sha256"]),
                   wasm_paths=len(record["compiler_rt"]["matching_wasm_paths"]),
                   student_sha256=STUDENT, reference_sha256=REFERENCE, review_sha256=digest(payload),
                   independent_binary_versions_confirmed=False, production_approved=False,
                   license_review_complete=False)
    return summary, files


# These are source records for the three *supplemental* CPython notices.
# Do not rewrite the six pending browser records or the earlier release.
_CPYTHON = "0b05ead877f909b7efe712db758012d9dbece7ce"
_HACL = "bb3d0dc8d9d15a5cd51094d5b69e70aa09005ff0"
_LIBB2 = "620681a3b15c4d7239b9323b9da5ea208a959d3d"
_MERGE = "51aa35e9e17eef60d04add9619fe2a7eb938358c"
_CPY = upstream.RAW + f"python/cpython/{_CPYTHON}/"
_DIST = upstream.RAW + f"hacl-star/hacl-star/{_HACL}/dist/"
_PR = "https://api.github.com/repos/python/cpython/pulls/6286"
_SOURCES = {
    "env": upstream.lab.REFS["env"],
    "version": (_CPY + "Include/patchlevel.h",
                "1ed375c3c731e1d43f1a055c65d81bed4369f841a515dcb5cc3ef0da5b6d3d00"),
    "refresh": (_CPY + "Modules/_hacl/refresh.sh",
                "d8b79058056e8ed823d3191ab98a45196379989c51aafa918d4005f4bfeec7ab"),
    "hacl": (_CPY + "Modules/_hacl/Hacl_Hash_SHA3.c",
             "17c0db96d40d1849f02546d5f55428fa89b61b07748d5b5df45cec25c5f29c0f"),
    "ref_hacl": (_DIST + "gcc-compatible/Hacl_Hash_SHA3.c",
                 "17c0db96d40d1849f02546d5f55428fa89b61b07748d5b5df45cec25c5f29c0f"),
    "karamel": (_CPY + "Modules/_hacl/include/krml/internal/target.h",
                "d16a59f37a1d4982626870e370889eb9d332a9ad035661b8062f549fc734d061"),
    "ref_karamel": (_DIST + "karamel/include/krml/internal/target.h",
                    "58de767703e6401ba2a97b5a76d9ed950576b3dd09d9cc85873dbbb77e062ea0"),
    "blake2": (_CPY + "Modules/_blake2/impl/blake2b-ref.c",
               "07b257d44e9cc2d95d4911629c92138feafd16d63fef0a5fa7b38914dfd82349"),
    "ref_blake2": (upstream.RAW + f"BLAKE2/libb2/{_LIBB2}/src/blake2b-ref.c",
                   "628c4e70b2e509015381853ccc978c05c2c701ace3d9f5540051616a2b5ac037"),
}
_COPYRIGHT = {
    "hacl": "998ce04fb8ad9dedb0bc1b44938f8c3dcf1089780fa105ce1c8c30fb5554d78c",
    "karamel": "6b7cb4bd5441f287eeb8b745073c11bc5d2974252bec3b6d8c101ff67f918a26",
    "blake2": "071a570858ce312cfa2167828590e4926ad367e446d4f7774a89d2169e32123d",
}


def _copyright(data: bytes) -> bytes:
    # Combined notices put a second license text after the complete comment.
    comment, sep, _ = data.partition(b"*/\n")
    require(comment.startswith(b"/*") and sep, "선두 고지의 경계를 확인하세요.")
    return comment + sep


def _refresh_sources():
    # Recheck content without executing or retaining any downloaded file.
    files = {}
    for key, (url, pin) in _SOURCES.items():
        raw = upstream.lab._fetch(url)
        require(digest(raw) == pin, f"출처 원문 지문을 확인하세요. {key}")
        files[key] = raw
    require(b"export PYVERSION ?= 3.12.7" in files["env"].splitlines()
            and b'#define PY_VERSION              "3.12.7"' in files["version"].splitlines()
            and f"expected_hacl_star_rev={_HACL}".encode() in files["refresh"].splitlines()
            and all(name in files["refresh"] for name in (b"Hacl_Hash_SHA3.c", b"include/krml/internal/target.h")),
            "Pyodide의 CPython 기본 버전과 CPython의 공급원 기록을 확인하세요.")
    pull = json.loads(upstream.lab._fetch(_PR))
    require(pull.get("merged") is True and pull.get("number") == 6286 and pull.get("merge_commit_sha") == _MERGE
            and f"https://github.com/BLAKE2/libb2/commit/{_LIBB2}" in (pull.get("body") or "").splitlines(),
            "CPython 변경 기록에 있는 libb2 비교 리비전을 확인하세요.")
    for key, pin in _COPYRIGHT.items():
        original = _copyright(files[key])
        require(digest(original) == pin and original == _copyright(files["ref_" + key]),
                "CPython과 비교 파일의 선두 고지를 확인하세요.")


def python_source_evidence(kits: dict[str, bytes], report: dict, *, refresh=False) -> dict:
    """Bind pinned upstream observations to both server editions. No network by default."""
    from . import readiness_browser_evidence as current

    report_pin = current.report_pin(report.get("release"), current.REPORT_SHA256)
    require(digest(current.encode(report)) == report_pin, "설치 구성 명세의 지문을 확인하세요.")
    tree, wasm, notices = current._current(kits, report)
    require(digest(wasm) == upstream.lab.FILES["pyodide.asm.wasm"], "실습용 WASM 지문을 확인하세요.")
    # The installed wheel and the template sources have already been compared
    # by _current. Isolate only their initial comment for this upstream check.
    extras = current.opening.browser.NOTICES["extra_notices"]()
    texts = {item["url"]: item["text"].encode() for item in extras}
    descriptions = {
        "hacl": ("CPython 3.12.7의 Hacl_Hash_SHA3.c 전체가 refresh.sh에서 지정한 HACL* 파일과 일치합니다.",
                 "실제 빌드에 선택된 다른 파일과 빌드 설정을 확인하세요."),
        "karamel": ("CPython 3.12.7의 target.h는 지정된 HACL* 저장소의 KaRaMeL 헤더와 첫 고지가 같고 파일 전체는 다릅니다.",
                    "CPython의 헤더 가공 범위와 실제 포함한 헤더를 확인하세요."),
        "blake2": ("CPython 3.12.7의 blake2b-ref.c는 PR 6286이 인용한 libb2 파일과 첫 고지가 같고 파일 전체는 다릅니다.",
                   "비교 리비전과 실제 참조 구현의 선택 및 수정 이력을 구분해 확인하세요."),
    }
    rows = []
    for name, key in current.SELECTED.items():
        if key not in _COPYRIGHT:
            continue
        notice = notices[key]
        match = [r for r in report["components"] if r["group"] == "browser" and r["name"] == name]
        require(len(match) == 1 and match[0]["version"] == "" and match[0]["issues"]
                and match[0]["origin"] == notice["source"] and match[0]["evidence"] == notice["sha256"]
                and notice["supplemental"] and wasm.count(current.MARKERS[key].encode()) == 1,
                "브라우저 실행 자료와 보충 고지를 확인하세요.")
        body = texts.get(notice["source"], b"")
        require(digest(body) == notice["sha256"] and digest(_copyright(body)) == _COPYRIGHT[key],
                "배포 고지와 원문 첫 고지를 확인하세요.")
        summary, remaining = descriptions[key]
        rows.append(dict(key=key, name=name, evidence=notice["sha256"], version="", review_required=True,
                         wasm_marker=current.MARKERS[key], copyright_sha256=_COPYRIGHT[key], copyright_match=True,
                         whole_file_match=_SOURCES[key][1] == _SOURCES["ref_" + key][1],
                         summary=summary, remaining=remaining))
    require({r["key"] for r in rows} == _COPYRIGHT.keys(), "세 가지 보충 고지를 확인하세요.")
    if refresh:
        _refresh_sources()
    return dict(schema="autograde.institution-python-source.v1", release=report["release"],
                report_sha256=report_pin, kits=report["kits"], runtime_tree_sha256=tree,
                sources={k: dict(url=url, sha256=pin) for k, (url, pin) in _SOURCES.items()},
                pyodide_revision=upstream.PYODIDE, cpython_revision=_CPYTHON, cpython_default="3.12.7",
                hacl_reference_revision=_HACL, libb2_reference_revision=_LIBB2, libb2_pull=_PR, merge=_MERGE,
                rows=rows, independent_binary_versions_confirmed=False, production_approved=False,
                license_review_complete=False)
