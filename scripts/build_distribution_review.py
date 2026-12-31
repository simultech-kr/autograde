"""Build the separate, offline institutional review for the Python classroom and its two graders.

Inputs are approved byte comparisons, never runnable imports. Keep the server review
intact and separate from evidence about independently delivered items.
"""
from __future__ import annotations

import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom_receiving as intake, build_opening_inventory as opening
from scripts import build_receipt_review as server, check_receipt_runtime_sources as browser
from scripts import institution_grader_review as images, institution_inventory as inventory
from scripts import prepare_offline_classroom as offline
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest, require

RELEASE = intake.AUTHOR_RELEASE
CATALOG = intake.catalog(RELEASE)
SERVER_REVIEW = "29377242c240d09e1375ed8c9f25ac2d8d6e331cbd01677755602a2ca804ce7c"
BROWSER_PROOF = "29743afd96f4adba2f7890dfe4fda434e9bb5565a890c0f5d2ed1109498f39e1"
ARCHES = ("amd64", "arm64")
GUIDE = ROOT / "docs/operations/python-distribution-review.md"
TEMPLATE = Path(__file__).with_name("distribution_review.html")


def pinned(path, pin, limit):
    raw = offline.local(path, limit)
    require(digest(raw) == pin, f"검토한 원본과 다른 파일입니다. {path.name}")
    return raw


def _original(raw):
    with ZipFile(BytesIO(raw)) as z:
        contents = {name: z.read(name) for name in z.namelist()}
        require(len(contents) == len(z.infolist()), "중복된 구성 검토 파일입니다.")
    listing = contents.pop("SHA256SUMS")
    require(checksums(contents) == listing, "검토 패키지의 파일 지문을 확인하세요.")
    return {**contents, "SHA256SUMS": listing}


def handoffs(folder, review, sources):
    """Cross-check the actual three ZIPs, including both server builds and nested student file."""
    archive = pinned(review, SERVER_REVIEW, 3 << 20)
    files = _original(archive)
    packages = {}
    for name, (role, subdir, size, pin) in CATALOG.packages.items():
        raw = pinned(folder / subdir / name, pin, size)
        require(len(raw) == size, "수업 배포 파일 크기를 확인하세요.")
        packages[role] = dict(name=name, bytes=size, sha256=pin, release=CATALOG.versions[role])
        if role == "instructor":
            with ZipFile(BytesIO(raw)) as z:
                nested = z.read("lab/bicycle-120/student/" + intake.STUDENT)
        elif role == "student":
            student = raw
    require(student == nested, "학생용 ZIP과 교수자 패키지의 파일이 다릅니다.")
    _, kits, refs, _ = server.read_kit(folder / intake.OPERATIONS)
    require(all(files[k] == v for k, v in refs.items()), "운영판과 검토 자료의 설치 기준이 다릅니다.")
    originals = json.loads(files["report.json"])
    require(originals["release"] == server.RELEASE and originals["production_approved"] is False
            and originals["license_review_complete"] is False
            and {k: digest(v) for k, v in kits.items()} == server.SERVERS
            == {k: v["archive_sha256"] for k, v in originals["kits"].items()},
            "운영판에 포함된 서버와 검토판을 확인하세요.")
    _, new = browser.demo_inventory(folder / CATALOG.instructor, guided=True, workshop=True)
    proof = pinned(sources, BROWSER_PROOF, 1 << 20)
    before = json.loads(files["browser-sources.json"])
    current = json.loads(proof)
    before["professor"][RELEASE] = new
    before["scope"] = current["scope"]
    require(current == before and new["sha256"] == packages["instructor"]["sha256"],
            "교수자 편집기 또는 브라우저 실습 자료의 출처를 확인하세요.")
    with ZipFile(BytesIO(student)) as z:
        page, = z.namelist()
        require(any(item["location"].endswith("!/" + page) and item["page_sha256"] == digest(z.read(page))
                    for item in new["pages"]), "학생 실습 페이지와 고지를 확인하세요.")
    evidence = {"server/" + k: v for k, v in files.items()}
    evidence["browser-sources.json"] = proof
    return packages, json.loads(files["scope.json"])["environments"], evidence


def grader_name(arch):
    require(arch in ARCHES, "지원하는 Linux 채점기 CPU를 확인하세요.")
    return f"Autograde-Python-Grader-linux-{arch}.pyz"


def grade_inventory(paths, pip_zip, *, release=RELEASE):
    """Read the two pinned OCI files and compare the vendored files with the pip supplement."""
    require(set(paths) == set(ARCHES), "두 채점기 파일이 모두 필요합니다.")
    supplement = pinned(pip_zip, images.pip.PIN, 4 << 20)
    with ZipFile(BytesIO(supplement)) as z:
        vendor = json.loads(z.read("review.json"))
    files = {"pip-source-review.json": encode(vendor)}
    outputs, pins = {}, {"pip": digest(supplement)}
    ix = inventory.Index()
    for arch in ARCHES:
        name = grader_name(arch)
        require(paths[arch].name == name, f"{name} 파일 이름을 확인하세요.")
        raw = pinned(paths[arch], images.vendor.GRADERS[name], images.graders.MAX_GRADER)
        # collect() reconstructs the manifest, OCI layers, package list and bundled
        # notices. Only after this verification do we use the packaged inventory.
        rows, texts = images.collect(raw, arch, vendor_archive=pip_zip)
        with ZipFile(BytesIO(raw)) as z:
            content = z.read("inventory.json")
        facts = json.loads(content)
        manifest, tar = images.vendor.IMAGES[arch]
        require(facts["arch"] == arch and facts["os"] == "linux" and not facts["missing_notices"]
                and facts["manifest_sha256"] == manifest and facts["archive_sha256"] == tar
                and facts["production_approved"] is False and facts["license_review_complete"] is False,
                "채점 이미지의 플랫폼과 원문 목록을 확인하세요.")
        require(Counter(r["group"] for r in rows) == {
            "grader-os": 105, "grader-runtime": 1, "grader-python": 2, "grader-vendor": 18
        } and all(r["notices"] for r in rows), "채점기 내장 목록이 변경되었습니다.")
        files[f"{arch}.json"] = content
        ix.add(arch, rows, texts)
        pins[arch] = digest(raw)
        outputs[arch] = dict(name=name, bytes=len(raw), sha256=pins[arch], manifest_sha256=manifest,
                             python=facts["python_version"], pip=facts["pip_version"],
                             runner_image=f"docker.io/library/autograde-kit-python-312-{manifest[:16]}@sha256:{manifest}",
                             components=len(rows), os_packages=len(facts["debian_packages"]),
                             vendors=len(facts["pip_vendored"]))
    parts = ix.components()
    require({path for part in parts for path in part["notices"]} == ix.texts.keys()
            and all(inventory._text(v) == k for k, v in ix.texts.items()), "채점기 고지 원문과 경로를 확인하세요.")
    report = dict(schema="autograde.grader-review.v1", release=release, inputs=pins, components=parts,
                  sha256sums=digest(encode(pins)), license_review_complete=False, production_approved=False,
                  full_sbom=False, live_host_inspected=False, images=outputs)
    bom = inventory.sbom(report)
    bom["metadata"]["component"]["name"] = "Autograde Python grading images"
    files.update(ix.texts)
    files["report.json"] = encode(report)
    files["software.cdx.json"] = encode(bom)
    files["SHA256SUMS"] = checksums(files)
    return outputs, parts, {"grader/" + k: v for k, v in files.items()}


def selected(environments, graders, *, servers=None):
    """Keep cross-edition and cross-architecture identities distinct."""
    out = {}
    for edition, kit in (server.SERVERS if servers is None else servers).items():
        for platform, arch in (("macos-arm64", "arm64"), ("ubuntu-amd64", "amd64")):
            key = edition + "/" + platform
            row = environments[key]
            require(row["kit_sha256"] == kit and row["reference_count"] == len(row["reference_components"])
                    == len(set(row["reference_components"]))
                    and graders[arch]["name"] == grader_name(arch), "선택한 서버와 채점기 구성을 확인하세요.")
            out[key] = {k: v for k, v in row.items() if k != "reference_components"}
            out[key].update(arch=arch, server=edition + ".tar.gz")
    require(out.keys() == environments.keys(), "확인하지 않은 설치 환경입니다.")
    return out


WEB = {
    "font": "af2eb44928f48f4a2ffe7f810687906b1c28f53cf1903f6957963f1d791b2341",
    "unistore": "c024c8e3b8a18137b0628c6e6d43e72ca5d8144c7d19d16b7d726fd66aaa3a54",
}
WEB_INPUTS = Path(__file__).with_name("distribution_inputs")


EXERCISE_PROOF = "a0e55ed2e7ee84a51720f3942de4cd488e3e897e60f812b38cd7a1ef6f125854"


def exercise_record(graders):
    """Bind a past cross-CPU smoke test to its actual images and test script. Never check a live host here."""
    raw = pinned(WEB_INPUTS / "dual-cpu.json", EXERCISE_PROOF, 16 << 10)
    item = json.loads(raw)
    procedure = ROOT / "tests/isolated/check_distribution_images.py"
    require(item["host_cpu"] == "arm64" and item["index"] == images.graders.BUILDER["INDEX"]
            and item["procedure_sha256"] == digest(procedure.read_bytes())
            and item["workshop_sha256"] == intake.AUTHOR_PIN[1] and item["workshop"] == RELEASE
            and item["simulated_scores"] is True and item["official_submissions"] is False
            and item["seat_handoff_tested"] is False and item["production_approved"] is False,
            "시험 절차와 확인 범위를 대조하세요.")
    for arch in ARCHES:
        result = item["results"][arch]
        require(result["manifest"] == graders[arch]["manifest_sha256"]
                and result["native_cpu"] is (arch == item["host_cpu"]) and result["probe"] == "ok"
                and result["runs"] == 25
                and result["scores"] == {"addition": [70, 100], "bicycle": [60, 120, 60]},
                "채점기 CPU와 합성 답안 시험 결과를 대조하세요.")
    return raw


def web_sources(files, review, folder, macos, ubuntu):
    from scripts import receipt_registry_evidence as npm

    for key, pin in WEB.items():
        raw = pinned(WEB_INPUTS / (key + ".json"), pin, 128 << 10)
        item = json.loads(raw)
        require(item["release"] == server.RELEASE and item["production_approved"] is False
                and item["review_required"] is True, "외부 비교 자료의 범위를 확인하세요.")
        if key == "font":
            source = json.loads(files["server/web/font-build.json"])
            require(item["review_sha256"] == SERVER_REVIEW and item["release_notice_confirmed"] is False
                    and item["compiled_sha256"] == source["compiled_files"]["dist/fontkit/index.js"],
                    "fontkit의 내장 파일과 출처 기록이 다릅니다.")
        else:
            source = json.loads(files["server/web/unistore.json"])
            require(item["binding"]["bundle_sha256"] == source["compiled_files"]["unistore.js"]
                    and item["binding"]["next_tarball_sha256"] == source["parent_sha256"]
                    and item["release_license_text_verified"] is False,
                    "unistore의 내장 파일과 출처 기록이 다릅니다.")
        files[f"web/{key}.json"] = raw
    source = WEB_INPUTS / "registry.json"
    files["web/registry.json"] = pinned(source, npm.EVIDENCE, 128 << 10)
    result = npm.verify(review, source)
    result["verified_tarball_copies"] = npm.verify_materials(review, folder / intake.OPERATIONS, macos, ubuntu)
    require(result["verified_tarball_copies"] == 272 and result["packages"] == 71
            and result["production_approved"] is False and result["license_review_complete"] is False,
            "웹 공급 목록과 설치용 압축 파일을 확인하세요.")
    return result


def collect(folder, review, sources, paths, pip_zip, macos, ubuntu):
    packages, environments, files = handoffs(folder, review, sources)
    registry = web_sources(files, review, folder, macos, ubuntu)
    graders, components, details = grade_inventory(paths, pip_zip)
    files.update(details)
    files["dual-cpu.json"] = exercise_record(graders)
    report = dict(schema="autograde.classroom-distribution.v1", release=RELEASE, server=server.RELEASE,
                  packages=packages, graders=graders, registry=registry,
                  environments=selected(environments, graders),
                  example_results_sha256=EXERCISE_PROOF,
                  server_review_sha256=SERVER_REVIEW, browser_proof_sha256=BROWSER_PROOF,
                  production_approved=False, license_review_complete=False, signed=False, live_host_inspected=False)
    files["distribution.json"] = encode(report)
    files["README.md"] = GUIDE.read_bytes()
    data = dict(report, entries=[{k: row[k] for k in ("name", "version", "group", "targets", "notices")}
                                 for row in components])
    template = TEMPLATE.read_text(encoding="utf-8")
    require(template.count("@LOGIC@") == 1, "검토 화면 스크립트 위치를 확인하세요.")
    logic = TEMPLATE.with_suffix(".js").read_text(encoding="utf-8")
    files["START.html"] = opening.render(data, template=template.replace("@LOGIC@", logic))
    files["SHA256SUMS"] = checksums(files)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("folder", "server-review", "browser-sources", "pip-notices", "macos", "ubuntu", *ARCHES, "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    try:
        files = collect(options.folder, options.server_review, options.browser_sources,
                        {arch: getattr(options, arch) for arch in ARCHES}, options.pip_notices, options.macos, options.ubuntu)
        result = server.publish(options.output, files, check=options.check)
        print(json.dumps(dict(result, release=RELEASE, server=server.RELEASE), sort_keys=True))
    except ModuleNotFoundError as exc:
        if exc.name != "cryptography":
            raise
        parser.exit(1, "npm 서명 검증에 cryptography가 필요합니다. 설치된 Python 환경에서 -S 없이 실행하세요.\n")
    except (ValueError, OSError, IndexError, KeyError, TypeError, BadZipFile, offline.Stop) as exc:
        parser.exit(1, f"기관 배포 검토 실패 · {exc}\n")


if __name__ == "__main__":
    main()
