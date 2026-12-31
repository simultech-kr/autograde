"""Tie browser components to the selected pair of installers without executing their code.

Parent versions and pinned comparison sources are not independent release versions.
Only the trusted repository reader and digest-pinned local archives are used.
"""
import ast
from base64 import b64decode
from io import BytesIO
import json
from zipfile import ZipFile

from scripts import build_portal_inventory as inventory
from scripts import coaching_browser_sources as coach
from scripts import inspect_portal_runtime as browser
from scripts import readiness_browser_evidence as lineage
from scripts.institution_packages import digest, require
from scripts.portal_update import lab_release, ux_release


_CONFIG = "_sysconfigdata__emscripten_wasm32-emscripten.py"
_PARENTS = {"blake2": "CPython", "hacl": "CPython", "karamel": "CPython",
            "stackframe": "Pyodide", "compiler-rt": "Emscripten", "musl": "Emscripten"}


def _config(data):
    """Read only literal build fields. Never import the bundled sysconfig module."""
    payload = b64decode(data["assets"]["python_stdlib.zip"], validate=True)
    with ZipFile(BytesIO(payload)) as archive:
        source = archive.read(_CONFIG)
    require(digest(source) == "68d1b35c565992f6f4e4c399209e964deaf9dc53dba3e08006151ff576c40a66",
            "CPython 빌드 설정 파일이 다릅니다.")
    assignments = [
        n.value for n in ast.parse(source).body if isinstance(n, ast.Assign)
        and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "build_time_vars"]
    require(len(assignments) == 1 and isinstance(assignments[0], ast.Dict), "CPython 설정 항목을 확인하세요.")
    settings = assignments[0]
    cfg = {k.value: v.value for k, v in zip(settings.keys, settings.values, strict=True)
           if isinstance(k, ast.Constant) and isinstance(v, ast.Constant)}
    require(cfg["MULTIARCH"] == "wasm32-emscripten"
            and cfg["MODULE__SHA3_STATE"] == cfg["MODULE__BLAKE2_STATE"] == "yes"
            and "Modules/_hacl/Hacl_Hash_SHA3.o" in cfg["MODOBJS"].split()
            and "-I./Modules/_hacl/include" in cfg["LIBHACL_CFLAGS"].split(),
            "CPython 빌드 설정과 실습 실행 환경이 다릅니다.")
    objects = cfg["MODOBJS"].split()
    sources = [name for name in cfg["MODULE__BLAKE2_DEPS"].split() if name.endswith(".c")]
    require(len(sources) == 4 and sum(path.endswith("-ref.c") for path in sources) == 2,
            "CPython의 BLAKE2 의존성 목록이 다릅니다.")
    return {
        "file": "python_stdlib.zip!/" + _CONFIG, "sha256": digest(source),
        "target": cfg["MULTIARCH"],
        "blake2": {"MODOBJS": [name for name in objects if name.startswith("Modules/_blake2/")],
                   "MODULE__BLAKE2_DEPS_c_files": sources},
        "hacl": {"MODOBJS": [name for name in objects if name.startswith("Modules/_hacl/")],
                 "LIBHACL_SHA2_A": cfg["LIBHACL_SHA2_A"]},
        "karamel": {"LIBHACL_CFLAGS_include": "-I./Modules/_hacl/include"},
    }


def _read(kits, reference, version):
    release = {lab_release.VERSION: lab_release, ux_release.VERSION: ux_release}.get(version)
    require(release is not None and {key: digest(raw) for key, raw in kits.items()} == release.ARCHIVES,
            "표준판과 Google 연동판의 설치 원본을 확인하세요.")
    require((len(reference), digest(reference)) == inventory.INPUTS[inventory.REFERENCE][2:],
            "브라우저 비교용 검토 ZIP을 확인하세요.")
    with ZipFile(BytesIO(reference)) as previous:
        index = json.loads(previous.read("browser/index.json"))
        baseline = [row for row in json.loads(previous.read("review.json"))["rows"] if row["group"] == "browser"]
        raw = previous.read("browser/source-trees.json")
    proof = coach.portal.REFERENCE.read_bytes()
    require(digest(proof) == index["source_review_sha256"] == coach.portal.PRIOR_PROOF and
            digest(raw) == index["source_trees_sha256"] == lineage.provenance.TREES,
            "소스와 SDK 비교 자료가 일치하지 않습니다.")
    trees = json.loads(raw)
    lineage.upstream.validate(trees)

    # Check the primary page in both servers and supplemental notices in
    # both current wheels without assuming the rest of either wheel is unchanged.
    pages = {}
    for edition in release.ARCHIVES:
        page, source = browser.server_sources(kits[edition])
        saved = index["servers"][edition]
        require(digest(page) == saved["page_sha256"] and
                all(source[k] == saved[k] for k in ("stock_zip_sha256", "supplemental_file_sha256")),
                f"{edition} 브라우저 화면과 추가 고지를 확인하세요.")
        pages[edition] = page
    require(pages["standard"] == pages["google"], "두 설치판의 실습 화면이 다릅니다.")
    data = browser.block(pages["standard"], "data")
    items = data["notices"] + browser.NOTICES["extra_notices"]()
    notices, texts = browser.notice_files(items)
    require(browser.canonical(items) == index["notices_sha256"] == browser.FULL_DIGEST
            and notices == index["notices"] and lineage.upstream.lab._embedded(data) == index["runtime_tree_sha256"]
            and index["pyodide_files"] == lineage.upstream.lab.FILES,
            "브라우저의 실행 자료 5개와 고지 14건을 확인하세요.")
    lock, observations = coach._observations(data, json.loads(proof), trees, texts)
    require(lock == index["lock"] and all(i["observed"] == observations[i["key"]] for i in index["items"]),
            "이전 대조 기록과 현재 실행 자료의 근거가 다릅니다.")
    return index, _config(data), baseline


def _match(components, baseline):
    subset = [row for row in components if row["group"] == "browser"]
    rows = {row["name"]: row for row in subset}
    require(len(rows) == len(subset) == len(baseline) == 13
            and {r["name"] for r in subset if r["issues"]} == lineage.SELECTED.keys(),
            "브라우저 구성품 명세와 확인 대상 6건을 대조하세요.")
    for item in baseline:
        row = rows.get(item["name"])
        require(row and row["reference_id"] == item["code"] and
                all(row[field] == item[field] for field in ("evidence", "version", "targets", "notices")),
                "브라우저 구성품의 근거 번호, 버전, 적용 범위와 고지를 확인하세요.")
    return rows


def collect(components, kits: dict[str, bytes], reference: bytes, *, version=lab_release.VERSION) -> dict[str, dict]:
    """Return six rows by reference_id for a validated portal inventory."""
    index, config, baseline = _read(kits, reference, version)
    rows = _match(components, baseline)
    lock = index["lock"]
    versions = {"CPython": lock["python"], "Pyodide": lock["version"],
                "Emscripten": lock["platform"].removeprefix("emscripten_").replace("_", ".")}
    notes = {
        "blake2": "빌드 설정은 참조 구현과 대체 구현을 함께 의존성으로 기록합니다.",
        "hacl": "빌드 설정에 Hacl_Hash_SHA3.o가 있습니다.",
        "karamel": "빌드 설정의 헤더 검색 경로만으로 사용한 헤더 전체를 확정할 수 없습니다.",
    }
    result = {}
    for item in index["items"]:
        key = item["key"]
        row = rows[item["name"]]
        name = _PARENTS[key]
        parent = rows[name]
        require(parent["version"] == versions[name] and row["version"] == "" and
                item["independent_version"] is None and row["evidence"] == item["evidence"],
                f"{key}의 상위 구성품, 고지와 버전 범위를 확인하세요.")
        obs = item["observed"]
        sources = [item["origin"]]
        if key in notes:
            sources += [obs["cpython"]["url"], obs["upstream"]["url"]]
        else:
            sources += [r["url"] for r in item["source_reference"]["references"]]
        result[row["reference_id"]] = dict(
            summary=" ".join(filter(None, (f"{name} {versions[name]} 기준.", notes.get(key), item["finding"]))),
            remaining=item["remaining"], sources=list(dict.fromkeys(sources)),
            parent_name=name, parent_version=versions[name], parent_reference_id=parent["reference_id"],
            independent_version=None, review_required=True, notice_sha256=row["evidence"],
            observed=obs, runtime_file_sha256=index["pyodide_files"][obs["file"]],
            runtime_tree_sha256=index["runtime_tree_sha256"], source_trees_sha256=index["source_trees_sha256"],
            source_comparison_sha256=index["source_review_sha256"],
            build_settings=(dict(file=config["file"], sha256=config["sha256"], target=config["target"],
                                 fields=config[key]) if key in notes else None))
    return result
