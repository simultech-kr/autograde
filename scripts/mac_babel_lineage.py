"""Offline identity of Next's generated Babel file, not a standalone Babel release."""
from __future__ import annotations

import json
from pathlib import Path

if __package__:
    from . import check_mac_trial_sbom as sbom, mac_trial_sources as sources, mac_trial_versions as versions
    from . import collect_mac_babel_lineage as collector
    from .installation_review import kit
else:
    import check_mac_trial_sbom as sbom
    import collect_mac_babel_lineage as collector
    import mac_trial_sources as sources
    import mac_trial_versions as versions
    from installation_review import kit


# Hashes of the shipped npm files.
NEXT_MANIFEST = "ed29e68845a44d4cd30518dd0df0554fcf6f6ada99b81f4e8798d26dc6964f82"
BUNDLE_JS = "1a20ee41e0ac0a702c4fa96a1b85530a14f8bc35a58c38df5cd0e3e738cc3c8e"
MANIFEST = b'{"name":"babel-packages","main":"./packages-bundle.js"}\n'
# The same reviewed inputs are present in these full Mac builds. The
# catalog, parent catalog and parent SBOM hashes are distinct for each one.
RELEASES = ("10.46.1", "10.47.0", "10.48.0", "10.48.1", "10.49.0", "10.49.2")


def _check(ok):
    if not ok:
        raise ValueError("Next.js에 포함된 Babel 파일과 검토 자료가 일치하지 않습니다.")


def inspect_babel(web: Path, catalog: dict) -> dict:
    """Check the supplemental catalog and installed bytes without invoking npm or running JS."""
    _check(isinstance(catalog, dict) and catalog.get("release") in RELEASES)
    base, bom, supplement, _ = sbom.integrated_pins()[catalog["release"]]
    _check(sources.digest(sources.encode(catalog)) == supplement
           and catalog["supplement"]["catalog_sha256"] == base and catalog["supplement"]["sbom_sha256"] == bom)
    parent, bundle = (catalog["components"][i - 1] for i in (78, 125))
    _check(parent["name"] == "next" and parent["version"] == "16.4.6")
    _check(bundle["name"] == "babel-packages" and not bundle["version"]
           and bundle["version_proof"]["kind"] == "unresolved")
    _check(all(catalog["web_evidence"][k] == v for k, v in versions.provenance().items()))

    # No path in the input JSON is used to select a file on disk.
    root = Path(web) / "node_modules/next"
    meta = kit._read(root / "package.json", 64 << 10)
    _check(sources.digest(meta) == NEXT_MANIFEST)
    directory = kit.regular_path(root / "dist/compiled/babel-packages")
    files = {"package.json": sources.digest(MANIFEST), "packages-bundle.js": BUNDLE_JS}
    _check(directory.is_dir() and {p.name for p in directory.iterdir()} == files.keys())
    for name, expected in files.items():
        _check(sources.digest(kit._read(directory / name, 2 << 20)) == expected)
    tree = sources.digest(sources.encode(files))
    _check(tree == bundle["version_proof"]["tree_sha256"])

    # The upstream task ncc_babel_bundle_packages creates exactly MANIFEST after compilation.
    # The pinned tarball notices describe 17 direct *inputs*, not the entire runtime graph.
    refs = bundle["evidence"]["sources"]
    upstream = [dict(url=url, sha256=pin) for url, pin in
                (sources.FIXED[key] for key in ("babel", "deps", "lock", "task"))]
    _check([dict(url=r["url"], sha256=r["sha256"]) for r in refs[:4]] == upstream)
    dependencies = []
    for item, name in zip(refs[4:], bundle["notices"], strict=True):
        package, version = item["name"].split()
        dependencies.append(dict(name=package, version=version, url=item["url"], sha256=item["sha256"],
                                 notice=name, notice_sha256=catalog["notices"][name]))
    _check(len(dependencies) == len({d["name"] for d in dependencies}) == 17)
    # The receipt describes the two actual outputs. A count of build inputs
    # cannot identify all code incorporated into those outputs.
    receipt = collector.read_receipt()
    _check(receipt["schema"] == "autograde.next-babel.v1" and receipt["inputs_sha256"] == versions.PIN)
    _check(receipt["files"] == files and receipt["source_sha256"] ==
           {key: sources.FIXED[key][1] for key in ("task", "lock", "babel", "deps")})
    _check(receipt["direct"] == [{k: dep[k] for k in ("name", "version", "sha256")} for dep in dependencies])
    return dict(
        catalog_row=125, name=bundle["name"], version=None, version_basis="unresolved",
        summary="Next.js 16.4.6의 직접 입력 17개를 사용해 번들을 다시 만들고 배포 파일 2개가 일치함을 확인했습니다. "
                "번들 자체 버전은 표시되지 않습니다. 하위 의존성은 별도 확인이 필요합니다.",
        parent=dict(catalog_row=78, name=parent["name"], version=parent["version"],
                    integrity=versions.SRI, url=versions.NPM, manifest_sha256=NEXT_MANIFEST),
        assembly=dict(task="ncc_babel_bundle_packages", manifest=json.loads(MANIFEST),
                      tree_sha256=tree, files=files),
        reproduction=dict(receipt_sha256=collector.PIN, compiler=receipt["compiler"],
                          build_packages=receipt["packages"], materials_sha256=receipt["materials_sha256"],
                          driver_sha256=receipt["driver_sha256"], matched_files=len(files)),
        direct_dependencies=dependencies, references=upstream,
    )
