"""Build or check an offline supplement for pinned 10.41, 10.45, 10.46, 10.47 and 10.48 Mac trials.

This checks the pinned catalog, notice texts and compiled Next.js files only.
It never runs the installed application or reads a class database.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

if __package__:
    from . import check_mac_trial_sbom as original, mac_trial_notices as notices, mac_trial_versions as versions
    from . import mac_trial_followup_page as followup
    from . import collect_mac_trial_extra as extra, collect_mac_trial_rsc as rsc, collect_mac_trial_texts as texts
    from . import collect_mac_trial_fontbuild as fontbuild
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import check_mac_trial_sbom as original
        import mac_trial_notices as notices
        import mac_trial_versions as versions
        import mac_trial_followup_page as followup
        import collect_mac_trial_extra as extra
        import collect_mac_trial_rsc as rsc
        import collect_mac_trial_texts as texts
        import collect_mac_trial_fontbuild as fontbuild
    finally:
        sys.path.pop(0)

RECEIPT = versions.REBUILT
PIN = versions.REBUILT_PIN
GRAPH = versions.GRAPH
GRAPH_PIN = versions.GRAPH_PIN
CATALOG = "components-supplement.json"
SBOM = "Autograde-Python-10.41.13-supplement.cdx.json"
REVIEW = "Autograde-review-10.41.13-supplement.json"
check = versions.check
digest = notices.digest
encode = notices.encode


def compiled_files(base):
    """Reject unexpected names, parent aliases, nonregular files and unbounded scans."""
    check(base.absolute() == base.resolve(strict=True) and base.is_dir())
    pending, files = [base], {}
    total = entries = 0
    while pending:
        for path in pending.pop().iterdir():
            entries += 1
            check(entries < 2048 and not path.is_symlink())
            if path.is_dir():
                pending.append(path)
                continue
            check(path.is_file() and path.stat().st_nlink == 1)
            with path.open("rb") as stream:
                data = stream.read(3 << 20)
            total += len(data)
            check(len(data) < 3 << 20 and total < 96 << 20 and len(files) < 1112)
            files[path.relative_to(base).as_posix()] = digest(data)
    versions.verify_tree(files)
    return files


def enrich(report, files, receipt):
    updated = deepcopy(report)
    versions.apply_reproduction(updated["components"], files, receipt)
    updated["supplement"] = dict(receipt_sha256=PIN, catalog_sha256=original.V13_CATALOG,
                                 sbom_sha256=original.V13_SBOM, reproduction=receipt)
    return updated


def enrich_graph(report, files, receipt):
    """Attach exact output matches without changing the previously reviewed rows."""
    check(report["release"] == "10.41.14" and "supplement" not in report)
    updated = deepcopy(report)
    versions.apply_graph(updated["components"], files, receipt)
    updated["supplement"] = dict(receipt_sha256=GRAPH_PIN, catalog_sha256=original.V14_CATALOG,
                                 sbom_sha256=original.V14_SBOM, reproduction=receipt)
    return updated


def enrich_current(report, files):
    """Require the installed manifest, tree and every additional match. Leave the input untouched."""
    pins = original.integrated_pins()
    check(report["release"] in pins)
    catalog_pin, sbom_pin, _, _ = pins[report["release"]]
    check(digest(encode(report)) == catalog_pin)
    updated = deepcopy(report)
    rows = updated["components"]
    receipts = {}
    for collector in (rsc, extra, fontbuild):
        receipt = collector.read_receipt()
        collector.apply(rows, files, receipt)
        receipts[collector.PIN] = receipt
    changed = [(old, row) for old, row in zip(report["components"], rows, strict=True) if old != row]
    check(len(changed) == 10 and all(not old["version"] and row["version"] for old, row in changed))
    evidence = texts.manifest(encode(report))
    for item in evidence["entries"]:
        row = rows[item["catalog_row"] - 1]
        detail = row["evidence"]
        check(row["name"] == item["name"] and detail["scope"] == "declaration")
        detail["note"] = item["note"]
        if row["name"] == "fontkit":
            detail["sources"].append(dict(name="프로젝트에 나중에 추가된 고지", **evidence["sources"]["fontkit"]))
            detail["sources"].append(dict(name="프로젝트 구성원 설명 · 표준화한 응답의 SHA-256",
                                          **evidence["sources"]["comment"]))
        else:
            detail["sources"].append(dict(name="고지 생성기 · 연도와 작성자 처리", **evidence["sources"]["oss_fields"]))
            detail["sources"].append(dict(name="생성기가 사용하는 서식 패키지", **evidence["sources"]["oss_template"]))
    for item in evidence["unlinked"]:
        row = rows[item["catalog_row"] - 1]
        check(not row["notices"] and row["name"] == item["name"])
        row["evidence"]["note"] += " 원저작자에게 해당 버전의 고지문과 저작권 표기를 요청하세요."
    for row in rows:
        if row["name"] == "babel-packages":
            row["version_proof"]["note"] = ("17개 패키지를 합친 파일입니다. 각 입력의 출처는 아래에서 확인하세요. "
                                           "제작자에게 번들의 버전과 하위 의존성 명세를 요청하세요.")
    updated["supplement"] = dict(catalog_sha256=catalog_pin, sbom_sha256=sbom_pin,
                                 receipts=receipts, notice_references=evidence)
    return updated


def build_current(root, before, schemas):
    catalog_pin, _, updated_pin, updated_sbom_pin = original.integrated_pins()[before["release"]]
    report = json.loads(original.pinned(root / notices.CATALOG, catalog_pin, "설치본 원본 목록"))
    files = compiled_files(root / versions.BASE)
    updated = enrich_current(report, files)
    catalog = encode(updated)
    sbom = notices.inventory.create(updated, catalog)
    bodies = {k: original.pinned(root / "notices" / k, pin, "고지 원문").decode()
              for k, pin in report["notices"].items()}
    if schemas is not None:
        original.validate_schema(schemas, sbom)
    review = original.review_list(updated, sbom, digest(catalog))
    unknown = sum(not c.get("version") for c in sbom["components"])
    count = len(review["items"])
    modules = [module for collection in updated["supplement"]["receipts"].values()
               for module in collection["modules"].values()]
    matched = sum(len(m["files"]) for m in modules)
    check((before["unknown_versions"], unknown, count, len(modules), matched) == (14, 4, 9, 10, 191))
    check(not updated["production_approved"] and not updated["license_review_complete"])
    release = updated["release"]
    page = followup.template(len(modules), unknown, count, release=release)
    data = encode(sbom)
    check(digest(catalog) == updated_pin and digest(data) == updated_sbom_pin)
    docs = {CATALOG: catalog, f"Autograde-Python-{release}-supplement.cdx.json": data,
            f"Autograde-review-{release}-supplement.json": json.dumps(review, ensure_ascii=False, indent=2).encode(),
            "START.html": notices.render(updated, bodies, sbom, template=page)}
    stats = dict(release=release, components=len(sbom["components"]), files_checked=len(files),
                 additional_versions=len(modules), matched_output_files=matched, unknown_versions=unknown,
                 review_items=count, original_sbom_sha256=before["sbom_sha256"], catalog_sha256=digest(catalog),
                 sbom_sha256=digest(data), schema_validated=schemas is not None,
                 production_approved=False, license_review_complete=False)
    return docs, stats


def template():
    # Keep the historical notice page and its CSP byte-for-byte unchanged.
    # Apply only to this separate document, before the CSP hashes are computed.
    page = notices.TEMPLATE.read_text(encoding="utf-8")
    replacements = [
        ("<title>오픈소스 고지", "<title>구성 명세 보완본"),
        ("<h1>오픈소스 고지</h1>", "<h1>구성 명세 보완본</h1>"),
        ('<strong id="inventory"></strong>',
         '<strong id="inventory"></strong><p>설치본과 대조해 60개 모듈의 버전을 추가로 확인했습니다. '
         '버전 미확인 68건과 고지 검토 5건이 남았습니다.</p>'),
        ("const basisOptions={unknown:", "const basisOptions={rebuilt:'이번에 확인한 버전',unknown:"),
        ("function hasBasis(r,key){", "function hasBasis(r,key){\n"
         "  if(key==='rebuilt')return !!r.version_proof?.receipt_sha256;"),
        ("const proof=index.web_evidence.reproduction;", "const proof=index.supplement.reproduction;"),
        ("'components.json'", f"'{CATALOG}'"),
        ("'Autograde-Python-'+index.release+'.cdx.json'", f"'{SBOM}'"),
        ("'Autograde-review-'+index.release+'.json'", f"'{REVIEW}'"),
    ]
    for old, new in replacements:
        check(page.count(old) == 1)
        page = page.replace(old, new)
    return page


def build(root, schemas=None):
    catalog, bom = root / notices.CATALOG, root / notices.SBOM
    before = original.verify(catalog, bom)
    if before["release"] in original.integrated_pins():
        return build_current(root, before, schemas)
    current = before["release"] == "10.41.14"
    check(before["release"] in {"10.41.13", "10.41.14"})
    catalog_pin = original.V14_CATALOG if current else original.V13_CATALOG
    report = json.loads(original.pinned(catalog, catalog_pin, "기존 고지 목록"))
    source, pin = (GRAPH, GRAPH_PIN) if current else (RECEIPT, PIN)
    receipt = json.loads(original.pinned(source, pin, "추가 대조 기록"))
    files = compiled_files(root / versions.BASE)
    if current:
        updated = enrich_graph(report, files, receipt)
        sbom_name, review_name = followup.SBOM, followup.REVIEW
    else:
        updated = enrich(report, files, receipt)
        check(len(receipt["modules"]) == 60 and sum(len(m["files"]) for m in receipt["modules"].values()) == 174)
        sbom_name, review_name = SBOM, REVIEW
    bodies = {k: original.pinned(root / "notices" / k, pin, "고지 원문").decode()
              for k, pin in report["notices"].items()}
    data = encode(updated)
    sbom = notices.inventory.create(updated, data)
    if schemas is not None:
        original.validate_schema(schemas, sbom)
    review = original.review_list(updated, sbom, digest(data))
    unknown = sum(not c.get("version") for c in sbom["components"])
    check((before["unknown_versions"], unknown, len(review["items"])) == ((68, 14, 19) if current else (128, 68, 73)))
    check(not updated["production_approved"] and not updated["license_review_complete"])
    page = followup.template(len(receipt["modules"]), unknown, len(review["items"])) if current else template()
    docs = {CATALOG: data, sbom_name: encode(sbom),
            review_name: json.dumps(review, ensure_ascii=False, indent=2).encode(),
            "START.html": notices.render(updated, bodies, sbom, template=page)}
    stats = dict(release=updated["release"], components=len(sbom["components"]), files_checked=len(files),
                 modules_rebuilt=len(receipt["modules"]) - int(current), unknown_versions=unknown,
                 review_items=len(review["items"]), original_sbom_sha256=before["sbom_sha256"],
                 sbom_sha256=digest(docs[sbom_name]),
                 schema_validated=schemas is not None, production_approved=False, license_review_complete=False)
    if current:
        check(digest(data) == original.V14_SUPPLEMENT_CATALOG
              and digest(docs[sbom_name]) == original.V14_SUPPLEMENT_SBOM)
        stats.update(copied_modules=1, additional_versions=54, matched_output_files=162)
    return docs, stats


def deliver(docs, root, folder, verify):
    folder = folder.absolute()
    check(not folder.is_symlink() and folder.resolve() == folder and not folder.is_relative_to(root.resolve()))
    if verify:
        # Finder can create its own metadata after the recipient opens a folder.
        check(folder.is_dir() and {p.name for p in folder.iterdir()} - {".DS_Store"} == set(docs))
        for name, data in docs.items():
            path = folder / name
            if path.is_symlink() or not path.is_file() or path.stat().st_size != len(data) or path.read_bytes() != data:
                raise ValueError("보완본이 설치본에서 다시 만든 결과와 다릅니다. " + name)
    else:
        folder.mkdir(mode=0o700)
        for name, data in docs.items():
            with (folder / name).open("xb") as stream:
                stream.write(data)


def bundle(docs, root, target, verify):
    """Only package the four regenerated documents. No directory walks or installation paths."""
    target = target.absolute()
    check(target.suffix == ".zip" and not target.is_symlink() and target.resolve() == target
          and not target.is_relative_to(root.resolve()))
    release = json.loads(docs[CATALOG])["release"]
    check(release in {"10.41.13", "10.41.14", *original.integrated_pins()})
    check(set(docs) == {CATALOG, "START.html", f"Autograde-Python-{release}-supplement.cdx.json",
                        f"Autograde-review-{release}-supplement.json"})
    payload = io.BytesIO()
    with ZipFile(payload, "w") as archive:
        for name, content in sorted(docs.items()):
            info = ZipInfo(f"Autograde-Python-{release}-Supplement/{name}")
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, content)
    data = payload.getvalue()
    if verify:
        # Do not unzip the file under examination.
        if not target.is_file() or target.stat().st_size != len(data) or target.read_bytes() != data:
            raise ValueError("ZIP이 이 환경에서 다시 만든 파일과 다릅니다. 출처와 압축 도구를 확인하세요.")
    else:
        with target.open("xb") as stream:
            stream.write(data)
    return digest(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--installed", type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path, help="New directory outside the installation")
    group.add_argument("--zip", type=Path, help="New supplement ZIP outside the installation")
    group.add_argument("--verify", type=Path, help="Recheck a supplement directory or ZIP")
    parser.add_argument("--schemas", type=Path, help="Optional pinned CycloneDX 1.6 schema directory")
    args = parser.parse_args()
    try:
        docs, result = build(args.installed, args.schemas)
        if args.zip or (args.verify and args.verify.suffix == ".zip" and not args.verify.is_dir()):
            result["zip_sha256"] = bundle(docs, args.installed, args.zip or args.verify, bool(args.verify))
        else:
            deliver(docs, args.installed, args.output or args.verify, bool(args.verify))
    except ImportError:
        parser.error("스키마 검사에는 jsonschema와 referencing이 필요합니다.")
    except FileExistsError:
        parser.error("이미 존재하는 경로입니다. 새 출력 폴더 또는 ZIP 파일 이름을 지정하세요.")
    except OSError:
        parser.error("설치본과 보완본 경로 및 권한을 확인하세요.")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
