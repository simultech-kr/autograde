"""Offline browser evidence for the three frozen R10.49.32 handouts.

Read only pinned snapshots, without running a lesson or installing a wheel.
Historical source comparisons are distinct from observed runtime bytes.
"""
from base64 import b64decode
from hashlib import sha1
import json
from pathlib import Path

from . import build_coaching_classroom as demo, portal_browser_sources_4929 as portal
from . import portal_review_reference as prior, readiness_browser_evidence as lineage
from .classroom_coaching_policy import COACHING
from .institution_packages import digest, require

CATALOG = portal.intake.catalog(demo.RELEASE)
TARGETS = "review-targets.json"
ARCHIVE = "professor/Browser-Notices.zip"
TRY = "professor/visit/TRY.html"
EDITOR = "professor/MAKE-LESSON.html"
TREES = "source-trees.json"


def _teaching(payload, student):
    parts = portal._members(payload, [demo.STUDENT, TRY, EDITOR, ARCHIVE])
    require(parts[demo.STUDENT] == student, "학생용 ZIP과 시연 ZIP 안의 연습 파일이 다릅니다.")
    page = portal.faculty._student(student)
    nested = demo.STUDENT + "!/" + demo.visit.PAGE
    # Recreate the original .31 inventory with its original relative paths,
    # then map the relocated TRY page to its actual path in the .32 ZIP.
    pages = {"TRY.html": parts[TRY], EDITOR: parts[EDITOR], nested: page}
    entries = (("TRY.html", "data"), (EDITOR, "runtime"), (nested, "data"))
    rebuilt = demo.visit.evidence._bundle(pages, entries, demo.receiving.PRACTICE_RELEASE,
                                          Path(demo.VISIT).name, "교수자 시연과 학생 실습")
    require(rebuilt == parts[ARCHIVE] and digest(rebuilt) == demo.PROFESSOR_FILES[ARCHIVE],
            "세 화면에서 다시 만든 고지와 시연 ZIP의 고지가 다릅니다.")
    inventory = json.loads(portal._members(rebuilt, ["inventory.json"])["inventory.json"])
    screens = [dict(row, location=TRY if row["location"] == "TRY.html" else row["location"])
               for row in inventory["pages"]]
    texts = portal._members(rebuilt, [row["path"] for row in inventory["notices"]])
    return inventory, screens, texts, portal.opening.browser.block(page, "data")


def _servers(payload, targets, inventory, previous):
    archives = portal._members(payload, [f"server/{edition}.tar.gz" for edition in COACHING])
    servers = {}
    for edition, pin in COACHING.items():
        raw = archives[f"server/{edition}.tar.gz"]
        require(digest(raw) == pin, f"{edition} 서버 원본을 확인하세요.")
        source, items, components = portal.opening._browser(raw, edition)
        notices, _ = portal.opening.browser.notice_files(items)
        baseline = previous["server"][edition]["browser"]
        require(source["wheel_sha256"] == targets["server_wheel_sha256"]
                and all(source[k] == baseline[k] for k in
                        ("page_sha256", "stock_zip_sha256", "supplemental_file_sha256"))
                and components == inventory["components"] and notices == inventory["notices"],
                f"{edition}의 브라우저 실습 원본과 설치 wheel의 보충 고지를 확인하세요.")
        servers[edition] = source
    return servers


def _offsets(data, *tokens):
    offsets = {}
    for token in tokens:
        raw = token.encode()
        require(data.count(raw) == 1, f"실행 자료의 표시를 확인하세요. {token}")
        offsets[token] = data.index(raw)
    return offsets


def _observations(data, reference, trees, texts):
    # The JS member boundaries are authenticated by portal._sources and
    # checked again before interpreting byte positions relative to pyodide.js.
    worker = data["worker"].encode()
    api = worker[1_255_689:1_255_689 + 14_913]
    wasm = b64decode(data["assets"]["pyodide.asm.wasm"], validate=True)
    lock = json.loads(b64decode(data["assets"]["pyodide-lock.json"], validate=True))["info"]
    require(digest(api) == reference["pyodide_files"]["pyodide.js"]
            and lock["version"] == reference["pyodide"]["version"] and lock["python"] == "3.12.7"
            and lock["platform"] == "emscripten_" + reference["sdk"]["version"].replace(".", "_")
            and lock["arch"] == "wasm32", "Pyodide 내장 파일과 환경 정보가 다릅니다.")
    paths = reference["verified_compiler_paths"]  # Re-extracted in portal._sources.
    comparison = lineage.upstream.compare(trees, paths)
    observations = {
        "blake2": _offsets(wasm, "PyInit__blake2", "_blake2b provides BLAKE2b for hashlib"),
        "hacl": _offsets(wasm, "./Modules/_hacl/Hacl_Hash_SHA3.c"),
        "karamel": _offsets(wasm, "KaRaMeL incomplete match at %s:%d"),
        "stackframe": _offsets(api, '"StackFrame"', "getFunctionName", '"isToplevel"'),
        "compiler-rt": _offsets(wasm, *("system/lib/compiler-rt/" + path for path in paths)),
        "musl": {},
    }
    details = {key: dict(file="pyodide.js" if key == "stackframe" else "pyodide.asm.wasm",
                         offsets=offsets) for key, offsets in observations.items()}
    details["musl"]["literal_musl_count"] = wasm.count(b"musl")
    for key, tree, name in (("musl", "sdk_musl", "COPYRIGHT"),
                            ("compiler-rt", "sdk_builtins", "LICENSE.TXT")):
        notice = texts[f"notices/{key}.txt"]
        # Git object ID for comparison only. All inputs are SHA-256 pinned.
        blob = sha1(b"blob %d\0" % len(notice) + notice, usedforsecurity=False).hexdigest()
        require(blob == trees[tree][name], f"{key} 고지와 SDK의 Git 파일 ID가 다릅니다.")
        details[key].update(notice_git_blob=blob, tree=tree, path=name,
                            comparison=comparison[key.replace("-", "_")])
    for key in lineage.MARKERS:
        heading = lineage.provenance._copyright(texts[f"notices/{key}.txt"])
        source = reference["pending"][key]
        require(digest(heading) == source["copyright_sha256"], f"{key} 저작자 고지를 확인하세요.")
        details[key].update(copyright_sha256=digest(heading), source_diff=source["source_diff"],
                            cpython=reference["cpython_sources"][key],
                            upstream=reference["cpython_sources"]["ref_" + key])
    details["stackframe"]["comparison"] = reference["pyodide"]
    return lock, details


def _findings(details):
    musl = details["musl"]["comparison"]["fork"]
    return {
        "blake2": ("WASM에 PyInit__blake2와 BLAKE2b 설명이 있습니다. 기존 소스 대조에서 CPython의 "
                   "blake2b-ref.c는 libb2 비교 파일보다 7행이 적고 한 행이 바뀌었습니다.",
                   "빌드 로그에서 실제 선택한 구현 파일과 적용한 패치를 확인하세요."),
        "hacl": ("WASM에서 Hacl_Hash_SHA3.c 경로를 찾았습니다. 기존 기록에서 CPython과 HACL*의 "
                 "이 파일은 SHA-256이 같습니다.",
                 "실제 빌드에 사용한 HACL* 커밋과 함께 컴파일한 다른 파일도 확인하세요."),
        "karamel": ("WASM에서 KaRaMeL 오류 문구를 찾았습니다. 기존 소스 대조에서 CPython의 target.h에는 "
                    "비교 헤더의 두 구간 총 91행이 빠져 있습니다.",
                    "빌드에 포함한 헤더 목록과 KaRaMeL 원본 커밋, 변경 내역을 확인하세요."),
        "compiler-rt": ("WASM의 내장 함수 경로 14개 모두 SDK, LLVM 18.1.2 비교본과 수정 저장소에서 "
                        "Git 파일 ID가 같습니다. 고지도 세 저장소와 일치합니다.",
                        "링크 기록에서 실제 사용한 객체와 소스 커밋을 확인하세요. 17.0.4는 SDK 설명 파일의 표기입니다."),
        "stackframe": ("Pyodide의 pyodide.js에서 StackFrame과 getFunctionName을 확인했습니다. "
                       "1.3.4는 TypeScript 이식 전 비교한 패키지 버전입니다.",
                       "실제 빌드에 사용한 이식본의 커밋과 추가 변경 내역을 확인하세요."),
        "musl": (f"SDK의 파일 {musl['sdk_files']:,}개를 musl 수정 저장소와 대조했습니다. "
                 f"{musl['matching']:,}개는 경로와 Git 파일 ID가 같고 {len(musl['changed'])}개는 내용이 다릅니다. "
                 f"{len(musl['sdk_only'])}개는 SDK에만 있습니다. COPYRIGHT는 일치합니다.",
                 "비교용 1.2.5와 구분해 실제 링크한 libc의 소스와 SDK 변경 파일의 포함 여부를 확인하세요."),
    }


def collect(classroom: Path, previous: Path) -> dict[str, bytes]:
    """Return only notice texts and source metadata, never code or lesson data."""
    classroom, previous = map(portal._path, (classroom, previous))
    read = demo.visit.read_pinned
    targets = json.loads(read(classroom / TARGETS, demo.COMPARISON[TARGETS], 64 << 10))
    before = json.loads(read(previous / "browser-sources.json", prior.BROWSER, 64 << 10))
    raw = read(previous / "server/browser" / TREES, lineage.provenance.TREES, 1 << 20)
    trees = json.loads(raw)
    lineage.upstream.validate(trees)
    files = portal.intake.kit.snapshot(classroom, CATALOG.packages)
    student = files[portal.intake.STUDENT]
    inventory, pages, texts, data = _teaching(files[CATALOG.instructor], student)
    reference = portal._sources(student, inventory)
    require(targets["release"] == demo.RELEASE and targets["kits"] == COACHING
            and before["release"] == prior.RELEASE and before["source_review"] == reference
            and before["source_review_sha256"] == portal.PRIOR_PROOF
            and before["runtime_components"] == inventory["components"]
            and before["notices"] == inventory["notices"]
            and reference["source_trees_sha256"] == digest(raw), "실습 자료와 비교 기록이 다릅니다.")
    servers = _servers(files[portal.intake.COACHING_SERVER], targets, inventory, before)
    lock, details = _observations(data, reference, trees, texts)
    findings = _findings(details)
    notices = {item["key"]: item for item in inventory["notices"]}
    rows = [item for item in targets["components"] if item["group"] == "browser"]
    require(len(rows) == 6 and {row["name"] for row in rows} == lineage.SELECTED.keys(),
            "브라우저 검토 대상 6건을 확인하세요.")
    for row in rows:
        key = lineage.SELECTED[row["name"]]
        notice = notices[key]
        require(row["version"] == "" and row["status"] == "pending" and row["review_required"] is True
                and row["origin"] == notice["source"]
                and row["evidence"] == notice["sha256"] == digest(texts[notice["path"]]),
                f"{key}의 고지와 검토 대상을 확인하세요.")
        finding, remaining = findings[key]
        row.update(key=key, notice=notice["path"], finding=finding, remaining=remaining,
                   independent_version=None, observed=details[key],
                   source_reference=inventory["source_references"][notice["title"]])
    index = dict(schema="autograde.coaching-browser-sources.v1", release=demo.RELEASE,
                 scope="학생용 연습, 교수자 시연·편집기, 두 서버 설치판의 브라우저 Python 자료를 대조했습니다. "
                       "서버에는 기본 고지 9건과 wheel의 보충 고지 5건이 있습니다. "
                       "소스 비교에는 기존 기록을 사용했습니다. 위치는 각 파일의 첫 바이트부터 0으로 셉니다.",
                 packages={(Path(CATALOG.packages[name][1]) / name).as_posix(): digest(value)
                           for name, value in files.items()},
                 targets_sha256=demo.COMPARISON[TARGETS], previous_sha256=prior.BROWSER,
                 previous_release=prior.RELEASE, source_review_sha256=portal.PRIOR_PROOF,
                 source_trees_sha256=digest(raw), sdk=reference["sdk"], lock=lock,
                 tree_references={key: dict(repository=repo, revision=revision)
                                  for key, (repo, revision) in lineage.upstream.TREE_IDS.items()
                                  if key in ("sdk", "musl", "musl_fork", "llvm", "llvm_fork")},
                 diff_format=reference["diff_format"],
                 runtime_tree_sha256=reference["runtime_tree_sha256"], pyodide_files=reference["pyodide_files"],
                 pages=pages, servers=servers, inventory_release=inventory["release"],
                 notices_archive_sha256=demo.PROFESSOR_FILES[ARCHIVE], notices=inventory["notices"],
                 notices_sha256=inventory["notices_sha256"], items=rows,
                 signed=False, full_sbom=False, **portal.FLAGS)
    return {"index.json": portal.encode(index), TREES: raw, **texts}
