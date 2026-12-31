"""Match the pinned Mac 10.48 and 10.49 full Next.js distributions to the Babel input inventory, offline."""
from __future__ import annotations

import argparse
from collections import defaultdict
from html import escape
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote

if __package__:
    from . import check_babel_inputs as inputs, check_mac_trial_recheck as trial, mac_babel_lineage as lineage
    from .installation_review import kit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import check_babel_inputs as inputs
        import check_mac_trial_recheck as trial
        import mac_babel_lineage as lineage
        from installation_review import kit
    finally:
        sys.path.pop(0)


RELEASES = ("10.48.0", "10.48.1", "10.49.0", "10.49.2")
BOM = "babel-inputs.cdx.json"
EVIDENCE = "evidence.json"
BUILTINS = {"assert", "fs", "module", "os", "path", "util", "worker_threads"}
# Only the four directories proven by the pinned compiled tree. The adjacent
# top-level npm copies of semver and lru-cache have different versions.
NEXT = "next/dist/compiled/"
TARGETS = {
    **{NEXT + "babel/" + part: (126, "babel", part + ".js")
       for part in ("core", "parser", "traverse", "types")},
    NEXT + "browserslist": (128, "browserslist", "index.js"),
    NEXT + "lru-cache": (175, "lru-cache", "index.js"),
    NEXT + "semver": (218, "semver", "index.js"),
}


def require(condition):
    if not condition:
        raise ValueError(f"Mac {', '.join(RELEASES)} 전체 설치본과 Babel 입력 기록을 확인하세요.")


def _external(root, catalog, trace):
    require(len(trace) == 14 and {item["name"] for item in trace} == BUILTINS | TARGETS.keys())
    result = []
    for item in trace:
        name = item["name"]
        if name in BUILTINS:
            # Classification only. No assertion of Node execution or inclusion
            # of Node's implementation in the Babel chunk.
            result.append(dict(item, kind="node-builtin", catalog_ref="mac-node-34"))
            continue
        number, folder, entry = TARGETS[name]
        row = catalog["components"][number - 1]
        proof = row["version_proof"]
        require(proof["directory"] == folder)
        # These particular compiled directories contain only regular files.
        base = kit.regular_path(root / trial.versions.BASE / folder)
        hashes = {f.name: inputs.digest(kit._read(f, 3 << 20)) for f in base.iterdir()}
        require(len(hashes) == proof["files"] and entry in hashes
                and inputs.digest(lineage.sources.encode(hashes)) == proof["tree_sha256"])
        result.append(dict(item, kind="next-compiled-reference", catalog_ref=f"mac-next-{number}",
                           catalog_component=row["name"], catalog_version=row["version"],
                           entry=folder + "/" + entry, entry_sha256=hashes[entry],
                           tree_sha256=proof["tree_sha256"]))
    return result


def _key(item):
    return item["name"], item["version"]


def _match(root, trace, bundle, catalog, inventory):
    inputs.check_scope(trace)
    require(trace["host"] == "next@16.4.6" and trace["name"] == "babel-packages"
            and trace["outputs"] == bundle["assembly"]["files"]
            and trace["original_receipt_sha256"] == bundle["reproduction"]["receipt_sha256"]
            and trace["graph_sha256"] == bundle["reproduction"]["materials_sha256"])
    direct = {_key(p): p for p in bundle["direct_dependencies"]}
    ids = [trace["entry"]["module_id"], *(e["module_id"] for e in trace["external"])]
    purls = defaultdict(list)
    texts = defaultdict(list)
    for component in inventory["components"]:
        if "purl" in component:
            purls[component["purl"]].append(component["bom-ref"])
    for name, digest in catalog["notices"].items():
        texts[digest].append(name)
    packages = []
    for p in trace["packages"]:
        pin = p["notice"]["sha256"]
        if p["relationship"] == "direct":
            ref = direct.pop(_key(p), None)
            require(ref is not None and p["sha256"] == ref["sha256"] and p["url"] == ref["url"]
                    and pin == ref["notice_sha256"])
        ids.extend(m["module_id"] for m in p["modules"])
        url = "pkg:npm/" + quote(p["name"], safe="/") + "@" + quote(p["version"], safe="")
        packages.append(dict(p, purl=url, matching_parent_purls=sorted(purls[url]),
                             matching_notice_paths=sorted(texts[pin])))
    require(not direct and len(ids) == len(set(ids)) == 306)
    counts = dict(trace["counts"],
                  new_purls=sum(not p["matching_parent_purls"] for p in packages),
                  new_texts=len({p["notice"]["sha256"] for p in packages if not p["matching_notice_paths"]}))
    require((counts["new_purls"], counts["new_texts"]) == (127, 19))
    release = catalog["release"]
    catalog_pin, sbom_pin = trial.original.integrated_pins()[release][2:]
    return dict(schema="autograde.mac-babel-input-addendum.v1", release=release, full_install_only=True,
                review_required=True, production_approved=False, license_review_complete=False,
                catalog_row=125, host=trace["host"], bundle_version=None, review_items_unchanged=9,
                source_report_sha256=inputs.REVIEW, receipt_sha256=trace["original_receipt_sha256"],
                catalog_sha256=catalog_pin, parent_sbom_sha256=sbom_pin,
                counts=counts, outputs=trace["outputs"], packages=packages, entry=trace["entry"],
                external=_external(root, catalog, trace["external"]), runtime=trace["runtime"],
                build_only=trace["build_only"], scope=trace["scope"])


def _inventory(evidence):
    # Source-package PURLs identify the inputs. The tarball and notice digests
    # describe evidence, not executable component bytes in the application.
    properties = trial.notices.inventory._properties
    components = []
    for p in evidence["packages"]:
        label = p["notice"]
        components.append({
            "type": "library", "bom-ref": p["purl"], "purl": p["purl"],
            "name": p["name"], "version": p["version"],
            "licenses": [{"expression": p["license"], "acknowledgement": "declared"}],
            "properties": properties(relationship=p["relationship"], modules=len(p["modules"]),
                                     source_archive_sha256=p["sha256"], license_input_sha256=label["sha256"],
                                     license_input_scope=label["scope"]),
        })
    return {
        "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {
            "component": {"type": "library", "name": "babel-packages", "bom-ref": "mac-next-125"},
            "properties": properties(scope=evidence["scope"], host=evidence["host"], release=evidence["release"],
                                     parent_sbom_sha256=evidence["parent_sbom_sha256"],
                                     source_report_sha256=evidence["source_report_sha256"],
                                     production_approved="false", license_review_complete="false"),
        },
        "components": components, "compositions": [{"aggregate": "incomplete"}],
    }


def _page(info, pins):
    rows = []
    for p in info["packages"]:
        category = "직접" if p["relationship"] == "direct" else "전이"
        existing = " · 기존 명세와 식별자 일치" if p["matching_parent_purls"] else ""
        same = "기존 목록과 해시 일치" if p["matching_notice_paths"] else "추가 원문 해시"
        rows.append(f'<li><strong>{escape(p["name"])} {escape(p["version"])}</strong>'
                    f'<br>{category} 입력 · 모듈 {len(p["modules"])}개{existing}'
                    f'<br>{escape(p["license"])} 선언 · {escape(p["notice"]["member"])} · {same}</li>')
    links = "".join(f'<li><a href="{key}" download>{key}</a><br><code>{value}</code></li>'
                    for key, value in pins.items())
    return f"""<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Mac {info["release"]} · Babel 입력 검토</title>
<style>
html{{color-scheme:light dark}}body{{max-width:58rem;margin:auto;padding:1rem;font:16px/1.6 system-ui;
overflow-wrap:anywhere;word-break:keep-all}}li{{margin:0 0 1em}}h1{{font-size:1.65em}}h2{{font-size:1.2em}}
li,summary{{break-inside:avoid}}ul{{padding-left:1.2em}}summary{{cursor:pointer;padding:1rem 0}}
</style>
<main><p>Autograde · Mac {info["release"]} 전체판 · 내부 검토용</p>
<h1>Next.js의 Babel 번들에 들어간 입력</h1>
<p>보완본 125번의 두 파일을 대조했습니다. 번들의 독립 버전은 확인되지 않았습니다.
기존 검토 항목 9건은 유지됩니다. 판매와 배포는 별도 승인이 필요합니다.</p>
<h2>패키지 129개 · 직접 17개와 전이 112개</h2>
<p>추적한 입력 모듈은 291개입니다. 기존 명세와 패키지 URL이 같은 항목은 2개이며 127개가 새로 확인됐습니다.
같은 식별자가 같은 설치 파일을 뜻하지는 않습니다.</p>
<p>원문 27개의 해시 중 19개는 기존 목록에 없습니다. esrecurse는 README의 License 절을 사용했습니다.
수록한 값은 제작자가 선언한 내용과 확인한 입력의 해시입니다. 원문과 프로그램 코드는 이 보고서에 없습니다.</p>
<h2>별도로 표시한 항목</h2>
<p>외부 참조 14개는 Node.js 내장 이름 7개와 Next.js 파일 참조 7개입니다.
별도 런타임 모듈 2개와 빌드 전용 후보 6개도 패키지 수에서 제외했습니다.
실행 여부나 외부 참조의 모든 하위 의존성은 확인하지 않았습니다.</p>
<h2>검토 자료와 SHA-256</h2>
<p>첫 파일은 입력 모듈과 출처, 두 번째 파일은 입력 패키지 명세입니다.</p>
<ul>{links}</ul><details><summary>패키지별 근거 129개 확인하기</summary>
<ol>{"".join(rows)}</ol></details></main></html>""".encode()


def build(installed, supplement, folder, target, *, verify=False, schemas=None):
    root, supplement, folder, target = map(kit.regular_path, (installed, supplement, folder, target))
    require(root.is_dir() and supplement.is_dir() and folder.is_dir() and target.parent.is_dir()
            and not any(target.is_relative_to(p) for p in (root, supplement, folder))
            and (target.is_dir() if verify else not target.exists()))
    docs, stats = trial.build(root)
    release = stats["release"]
    require(release in RELEASES and stats["review_items"] == 9 and stats["unknown_versions"] == 4
            and stats["production_approved"] is False and stats["license_review_complete"] is False)
    trial.deliver(docs, root, supplement, True)
    parent_sbom = docs.get(f"Autograde-Python-{release}-supplement.cdx.json")
    require(parent_sbom and (inputs.digest(docs[trial.CATALOG]), inputs.digest(parent_sbom))
            == trial.original.integrated_pins()[release][2:])
    catalog = json.loads(docs[trial.CATALOG])
    require(catalog["release"] == release)
    bundle = lineage.inspect_babel(root / trial.versions.ROOT, catalog)
    inputs.verify(folder)  # Includes the 27 pinned notice texts.
    raw = inputs.read(folder / inputs.FILE)
    require(inputs.digest(raw) == inputs.REVIEW)
    evidence = _match(root, json.loads(raw), bundle, catalog, json.loads(parent_sbom))
    inventory = _inventory(evidence)
    if schemas is not None:
        trial.original.validate_schema(schemas, inventory)
    data = {EVIDENCE: inputs.encode(evidence), BOM: inputs.encode(inventory)}
    data["START.html"] = _page(evidence, {name: inputs.digest(body) for name, body in data.items()})
    if verify:
        require({p.name for p in target.iterdir()} - {".DS_Store"} == data.keys())
        for name, body in data.items():
            require(kit._read(target / name, len(body)) == body)
    else:
        trial.deliver(data, root, target, False)
    return dict(files={name: inputs.digest(body) for name, body in data.items()}, release=release,
                counts=evidence["counts"], review_items_unchanged=9, schema_validated=schemas is not None,
                production_approved=False, license_review_complete=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("installed", "supplement", "inputs"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--schemas", type=Path, help="Optional offline directory of pinned CycloneDX schemas")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="New review directory outside the inputs")
    mode.add_argument("--verify", type=Path, help="Existing review directory to compare, without writing")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.installed, args.supplement, args.inputs, args.output or args.verify,
                               verify=args.verify is not None, schemas=args.schemas), sort_keys=True))
    except (ValueError, OSError, KeyError, ImportError, RuntimeError) as exc:
        cli.error(str(exc))
