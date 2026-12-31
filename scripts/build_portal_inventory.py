"""Build an offline portal inventory from two pinned ZIPs. No installation."""
from argparse import ArgumentParser
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, Path as ZipPath, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import assemble_portal_delivery as assembly, build_portal_receiving as receiving
from scripts import bicycle_server_review as server, verify_bicycle_delivery as baseline
from scripts import build_cohort_receiving as kit, build_python_acceptance as packages
from scripts import build_opening_inventory as opening, institution_inventory as inventory
from scripts import inspect_portal_runtime as browser, portal_notices_python as python
from scripts.installation_review import web
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest, require

VERSION = "R10.49.48"
REFERENCE = "Autograde-Python-Review-R10.49.32.zip"
INPUTS = {
    **receiving.PACKAGES,
    REFERENCE: ("institution", "", 3328714, "35828c0bb10a5d6b9d4915f9d8ed7f7edcb6decf6a5c1e7d38314d666607dd20"),
}
ARCHIVE = f"Autograde-Portal-Inventory-{VERSION}.zip"
FLAGS = dict(production_approved=False, license_review_complete=False, full_sbom=False,
             live_host_inspected=False, redistribution_approved=False, signed=False)
GROUPS = {"npm": 69, "npm-nested": 149, "python": 22, "server": 1, "browser": 13}


def _servers(operator, delivery=assembly):
    """Only process bytes from snapshot(). Require identical fresh and update payloads."""
    release = delivery.release
    prefix = f"Autograde-Portal-{release.VERSION}/"
    with ZipFile(BytesIO(operator)) as outer:
        meta = json.loads(outer.read(prefix + "release.json"))
        sums = outer.read(prefix + "SHA256SUMS")
        update = outer.read(prefix + delivery.UPDATE)
        require(meta["trial"] is True and meta["production_approved"] is False
                and digest(update) == delivery.PINS[delivery.UPDATE], "기관 평가판 갱신 파일을 확인하세요.")
        kits = {}
        with ZipFile(BytesIO(update)) as updated:
            for edition, pin in release.ARCHIVES.items():
                row = meta["editions"][edition]
                installer = outer.read(prefix + row["file"])
                require(digest(installer) == row["zip_sha256"] == release.OPERATORS[edition],
                        "설치 ZIP이 발행 기록과 다릅니다.")
                with ZipFile(BytesIO(installer)) as installed:
                    raw = installed.read(f"{edition}.tar.gz")
                require(digest(raw) == pin == row["server_sha256"]
                        and raw == updated.read(f"server/{edition}.tar.gz"), "설치판과 갱신판의 서버가 다릅니다.")
                _check_sources(raw, row)
                kits[edition] = raw
    return kits, meta, digest(sums)


def _check_sources(raw, row):
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        manifest = archive.extractfile(server.PREFIX + ".autograde-source-manifest.json").read()
        require(digest(manifest) == row["manifest_sha256"], "소스 목록의 지문이 다릅니다.")
        inputs = json.loads(manifest)
        require(len(inputs) == 431 and inputs[browser.WHEEL] == row["wheel_sha256"], "서버 wheel을 확인하세요.")
        for name, pin in inputs.items():
            member = archive.getmember(server.PREFIX + name)
            require(member.isfile() and digest(archive.extractfile(member).read()) == pin,
                    "동봉한 소스와 소스 목록이 다릅니다.")


def _crosswalk(kits, reference):
    # Only the two authenticated tarballs need temporary files. The review ZIP
    # stays in memory and its programs are never imported or executed.
    texts = {}
    with ZipFile(BytesIO(reference)) as archive, TemporaryDirectory() as tmp:
        require(digest(archive.read("SHA256SUMS")) == baseline.REFERENCE, "이전 검토 기준을 확인하세요.")
        root = Path(tmp)
        (root / "server").mkdir()
        for edition, raw in kits.items():
            (root / f"server/{edition}.tar.gz").write_bytes(raw)
        rows = server.collect(root, ZipPath(archive), texts)
        previous = json.loads(archive.read("report.json"))["components"]
        usage = json.loads(archive.read("scope.json"))["usage"]
    # Retain paths and integrity values for each npm lock entry. Name alone
    # cannot distinguish two installations of the same npm package.
    indexed = {f"component-{i:04d}": row for i, row in enumerate(previous, 1)}
    selected = [(key, row) for key, row in indexed.items() if usage[key] in ("reference", "replaced")]
    for row, (key, old) in zip(rows, selected, strict=True):
        require((row["group"], row["name"]) == (old["group"], old["name"]), "이전 검토 목록의 순서를 확인하세요.")
        row["reference_id"] = key
        if row["group"] == "npm":
            row.update(lock_path=old["origin"], integrity=old["integrity"])
    return rows, texts


def _locks(kits, rows, texts, target=VERSION):
    evidence, web_lock = {}, None
    for edition, raw in kits.items():
        locks = opening._locks(raw, edition)
        packages = python._requirements(locks["server-requirements.txt"])
        wheels = [r for r in rows if r["group"] == "python" and
                  any(t.startswith(edition + "/") for t in r["targets"])]
        require({r["name"] for r in wheels} == packages.keys()
                and all(r["version"] == packages[r["name"]][0] and r["evidence"] in packages[r["name"]][1]
                        for r in wheels), "Python 3.12 버전과 wheel 해시를 확인하세요.")
        current = web._expected(locks["package-lock.json"], locks["package.json"])
        require(web_lock is None or current == web_lock, "두 설치판의 웹 의존성이 다릅니다.")
        web_lock = current
        source, notices, assets = opening._browser(raw, edition)
        _, originals = browser.notice_files(notices)
        require(all(texts.get(inventory._text(data)) == data for data in originals.values()),
                "브라우저 실습 고지 원문이 다릅니다.")
        # The QA lock used for baseline verification is generated, not shipped.
        evidence[edition] = dict(
            file_sha256={name: digest(data) for name, data in locks.items() if name != "qa-requirements.txt"},
            python={name: dict(version=version, allowed_sha256=sorted(pins)) for name, (version, pins) in packages.items()},
            browser=dict(source=source, assets=assets, notice_count=len(originals)))
    reviewed = {r["lock_path"]: r for r in rows if r["group"] == "npm"}
    require(len(reviewed) == GROUPS["npm"] and reviewed.keys() <= web_lock.keys(), "npm 잠금 경로를 확인하세요.")
    npm = []
    for path, item in web_lock.items():
        selected = reviewed.get(path)
        if selected:
            require(all(item[k] == selected[k] for k in ("name", "version", "integrity")), "npm 구성 근거가 다릅니다.")
        else:
            require(item["optional"], "필수 npm 패키지가 검토 목록에 없습니다.")
        npm.append(dict({k: item[k] for k in ("path", "name", "version", "license", "dev", "optional", "integrity")},
                        reference_targets=selected["targets"] if selected else []))
    return dict(release=target, editions=evidence, npm=npm, **FLAGS)


def collect(folder, *, target=VERSION):
    catalog = receiving.catalog(target)
    delivery = assembly
    if target == receiving.LAB_RELEASE:
        from scripts import assemble_lab_delivery as delivery
    elif target == receiving.UX_RELEASE:
        from scripts import assemble_ux_delivery as delivery
    require(target == delivery.release.VERSION, "고정된 배포 버전을 확인하세요.")
    specs = INPUTS if target == VERSION else {**catalog, REFERENCE: INPUTS[REFERENCE]}
    inputs = kit.snapshot(folder, specs)
    operator = inputs[next(iter(catalog))]
    operator_files = None
    if target == receiving.LAB_RELEASE:
        operator_files = receiving.check_lab_operator(operator)
    elif target == receiving.UX_RELEASE:
        operator_files = receiving.check_ux_operator(operator)
    kits, meta, sums = _servers(operator, delivery)
    rows, texts = _crosswalk(kits, inputs[REFERENCE])
    locks = _locks(kits, rows, texts, target)
    require({name for r in rows for name in r["notices"]} == texts.keys()
            and all(inventory._text(data) == name for name, data in texts.items()), "고지 원문 지문이 다릅니다.")
    counts = dict(rows=len(rows), originals=len(texts), groups=dict(Counter(r["group"] for r in rows)),
                  issues=sum(bool(r["issues"]) for r in rows), missing_version=sum(not r["version"] for r in rows),
                  missing_text=sum(not r["notices"] for r in rows),
                  targets=dict(Counter(t for r in rows for t in r["targets"])), npm_paths=len(locks["npm"]),
                  unreviewed_optional=sum(not r["reference_targets"] for r in locks["npm"]))
    require(counts["groups"] == GROUPS and counts["npm_paths"] == 98 and counts["originals"] == 189,
            "설치판의 구성 수 또는 고지 원문 수가 다릅니다.")
    report = dict(schema="autograde.portal-inventory.v1", release=target, sha256sums=sums,
                  inputs={name: digest(data) for name, data in inputs.items()},
                  reference_release="R10.49.32", reference_sha256sums=baseline.REFERENCE,
                  scope="Operator server archives and locks matched to prior macOS arm64 and Ubuntu amd64 selections",
                  exclusions=["Installed hosts", "Ubuntu ARM64", "Windows/WSL", "Grader image",
                              "System packages", "Other optional packages", "QA tooling", "Complete dependency graph"],
                  editions=meta["editions"], source_commit=meta["source_commit"], source_files_per_edition=431,
                  update_sha256=delivery.PINS[delivery.UPDATE], locks_sha256=digest(encode(locks)),
                  labels={group: inventory.LABELS[group] for group in GROUPS}, counts=counts, components=rows, **FLAGS)
    if operator_files is not None:
        report["operator_files"] = operator_files
    return report, locks, texts


def render(report):
    template = kit._read(ROOT / "scripts/portal_inventory/review.html", 48 << 10).decode()
    template = template.replace(VERSION, report.get("release", VERSION))
    data = encode(report).decode().replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    require(template.count("@@DATA@@") == 1, "검토 화면의 구성 목록이 없습니다.")
    page = template.replace("@@DATA@@", data)
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        page = page.replace(f"@@{tag.upper()}@@", b64encode(sha256(block.encode()).digest()).decode())
    require("@@" not in page, "검토 화면을 확인하세요.")
    return page.encode()


def _guide(target):
    guide = kit._read(ROOT / "docs/operations/portal-inventory.md", 16 << 10)
    if target == VERSION:
        return guide
    text = (guide.decode().replace(VERSION, target)
            .replace(' --folder "$files"', f' --target {target} --folder "$files"'))
    note = ("운영자 ZIP의 파일 9개와 각 SHA-256은 `report.json`의 `operator_files`에서 확인합니다. "
            "기존 R10.49.48용 Nginx 설정 보조 도구와 실습실 점검 도구는 파일 검증만 했으며 "
            "아래 서버 의존성 집계에 포함하지 않았습니다.")
    if target == receiving.UX_RELEASE:
        note = ("운영자 ZIP의 파일 8개와 각 SHA-256은 `report.json`의 `operator_files`에서 확인합니다. "
                "두 신규 설치판과 갱신판의 서버 파일을 대조했습니다. 실습실 연결 점검 도구는 파일만 "
                "확인했으며 별도 Ubuntu 모의 수업 ZIP과 함께 서버 의존성 집계에서는 제외합니다.")
    return text.replace("## 검토한 범위", "## 검토한 범위\n\n" + note).encode()


def build(folder, output, *, check=False, target=VERSION):
    report, locks, texts = collect(folder) if target == VERSION else collect(folder, target=target)
    files = {**texts, "report.json": encode(report), "locks.json": encode(locks), "START.html": render(report),
             "software.cdx.json": encode(inventory.sbom(report)), "issues.csv": inventory.issues_csv(report["components"]),
             "README.md": _guide(target)}
    files["SHA256SUMS"] = checksums(files)
    archive = f"Autograde-Portal-Inventory-{target}.zip"
    files[archive] = packages._archive(files)
    pin = digest(files[archive])
    if check:
        require(output.absolute() == output.resolve(strict=True), "실제 검토 폴더를 지정하세요.")
        baseline.verify_folder(output, digest(files["SHA256SUMS"]), extra={archive: pin})
    else:
        kit._write(output, files)
    return dict(release=target, counts=report["counts"], archive_sha256=pin, **FLAGS)


def review_options(parser, default_target):
    options = vars(parser.parse_args())
    options["target"] = options["target"] or [default_target]
    for name in ("target", "folder", "output"):
        if len(options[name]) != 1:
            parser.error("각 항목을 한 번만 입력하세요.")
        options[name], = options[name]
    return options


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--target", action="append", choices=receiving.TARGETS, help=f"운영자 ZIP 버전 (기본 {VERSION})")
    parser.add_argument("--folder", action="append", required=True, type=Path, help="운영자 ZIP과 R10.49.32 검토 ZIP이 있는 폴더")
    parser.add_argument("--output", action="append", required=True, type=Path)
    parser.add_argument("--check", action="store_true", help="입력과 기존 결과를 변경 없이 대조합니다.")
    options = review_options(parser, VERSION)
    try:
        result = build(**options)
    except FileExistsError:
        parser.exit(1, "기존 폴더를 덮어쓰지 않습니다. 새 출력 경로를 지정하세요.\n")
    except (ValueError, OSError, RuntimeError, KeyError, BadZipFile, tarfile.TarError):
        parser.exit(1, "검토 중단 · 배포 원본과 검토 기준, 기존 검토 결과 및 접근 권한을 확인하세요.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
