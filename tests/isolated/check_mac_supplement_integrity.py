"""Match original and supplemental inventories, then exercise mixed and damaged handoffs."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_mac_trial_recheck as tool, check_mac_trial_sbom as audit, collect_mac_trial_texts
finally:
    sys.path.pop(0)


def check(root, folder, sources):
    docs, report = tool.build(root)
    release = report["release"]
    assert release in audit.integrated_pins()
    tool.deliver(docs, root, folder, True)
    bundle = folder.with_name(folder.name + ".zip")
    tool.bundle(docs, root, bundle, True)
    catalog, sbom = root / tool.notices.CATALOG, root / tool.notices.SBOM
    old = json.loads(catalog.read_bytes())
    new = json.loads(docs[tool.CATALOG])
    proofs = new["supplement"]["receipts"]
    collect_mac_trial_texts.run(catalog, sources, True)
    assert new["supplement"]["notice_references"] == json.loads((sources / "sources.json").read_bytes())
    changed = []
    for previous, row in zip(old["components"], new["components"], strict=True):
        assert previous["notices"] == row["notices"] and previous["name"] == row["name"]
        if previous["version"] != row["version"]:
            assert not previous["version"] and row["version_proof"]["receipt_sha256"] in proofs
            changed.append(row["name"])
    assert len(changed) == 10 and new["notices"] == old["notices"]
    original = audit.review_list(old, json.loads(sbom.read_bytes()), audit.integrated_pins()[release][0])
    updated = folder / f"Autograde-review-{release}-supplement.json"
    desired = [item for item in original["items"] if item["name"] not in changed]
    assert len(desired) == 9 and desired == json.loads(updated.read_bytes())["items"]
    args = [folder / tool.CATALOG, folder / f"Autograde-Python-{release}-supplement.cdx.json", None, updated]
    assert audit.verify(*args)["review_items"] == 9
    passed = []

    def reject(label, action):
        try:
            action()
        except ValueError:
            passed.append(label)
        else:
            raise AssertionError(label)

    with TemporaryDirectory() as tmp:
        temp = Path(tmp).resolve()
        for i in (0, 1, 3):
            wrong = temp / args[i].name
            wrong.write_bytes(args[i].read_bytes() + b" ")
            argv = args.copy()
            argv[i] = wrong
            reject("changed-" + wrong.name, lambda: audit.verify(*argv))
        reject("original-list-supplement-bom", lambda: audit.verify(catalog, args[1]))
        reject("supplement-list-original-bom", lambda: audit.verify(args[0], sbom))
        data = bundle.read_bytes()
        broken = temp / "wrong.zip"
        broken.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        reject("changed-archive", lambda: tool.bundle(docs, root, broken, True))
        export = temp / "export"
        tool.deliver(docs, root, export, False)
        (export / "extra.txt").write_text("synthetic")
        reject("unexpected-file", lambda: tool.deliver(docs, root, export, True))
        known = tool.compiled_files(root / tool.versions.BASE)
        for collector in (tool.rsc, tool.fontbuild, tool.extra):
            name = next(iter(proofs[collector.PIN]["modules"]))
            index = next(i for i in known if i.startswith(name + "/"))
            bad = {**known, index: "0" * 64}
            reject("different-module-" + name, lambda: tool.enrich_current(old, bad))
    assert len(passed) == 10
    return dict(release=report["release"], production_approved=False, retained_all_notices=True,
                additional_versions=changed, rejected=passed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("installed", "folder", "sources"):
        cli.add_argument("--" + name, type=Path, required=True)
    if not __debug__:
        cli.error("Run with assertions enabled.")
    opts = cli.parse_args()
    print(json.dumps(check(opts.installed, opts.folder, opts.sources), indent=2))
