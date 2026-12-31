"""Rebuild both Mac classroom portals offline from verified minimal inputs.

Pass the .14 source including installed web/node_modules, the generated .14
portal, the intact .8 professor ZIP and the reviewed Apple Silicon esbuild.
The two builds share only the approved React packages. No setup app is run.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import mac_portal_static as portal
    import mac_static_notices as notices
finally:
    sys.path.pop(0)

OLD_HANDOUT = "b4003a8d753c5a116464d3444e23d5846c4d0489ec2ac6cd2803f7c9e79a84ad"
OLD_STATIC = ".runtime/static-portal/"
OLD_SOURCE = ".runtime/Autograde-Institution-Python/source/"
FRAME = "web/src/app/python-lab/frame/route.ts"
BUILDER = "scripts/build_mac_portal_static.mjs"


def digest(raw):
    return sha256(raw).hexdigest()


def checked_archive(path):
    with path.open("rb") as stream:
        raw = stream.read((140 << 20) + 1)
    assert digest(raw) == OLD_HANDOUT
    with ZipFile(BytesIO(raw)) as delivery:
        setup = delivery.read("mac/Autograde-Python-Classroom-Setup-10.49.8-arm64.zip")
    with ZipFile(BytesIO(setup)) as installer:
        return installer.read("Autograde Python Setup.app/Contents/Resources/Trial.pyz")


def rebuild(release, inventory, builder, source, binary):
    pin = notices.inventory_pin(release)
    assert digest(inventory) == pin
    record = json.loads(inventory)
    assert digest(builder) == record["builder"]["script_sha256"]
    assert record["builder"]["esbuild"]["sha256"] == digest(binary.read_bytes())
    with TemporaryDirectory() as private:
        root = Path(private).resolve()
        output = root / "static"
        (root / "scripts").mkdir()
        (root / BUILDER).write_bytes(builder)
        for name, expected in record["inputs"].items():
            raw = source(name)
            assert digest(raw) == expected, name
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(raw)
        subprocess.run(["node", str(root / BUILDER), "--esbuild", str(binary),
                        "--output", str(output)], cwd=root, check=True, timeout=45,
                       stdout=subprocess.DEVNULL)
        assert (output / "inventory.json").read_bytes() == inventory
        pages = portal.load(output, pin)
        assert set(pages) == set(record["routes"])
        assert len(pages) == 20
        return dict(inputs=len(record["inputs"]), routes=len(pages), inventory=pin)


def check(portal_dir, source, previous, esbuild):
    if not __debug__:
        raise ValueError("Enable assertions before verifying a classroom portal")
    source = source.resolve(strict=True)
    binary = esbuild.resolve(strict=True)
    live = "10.49.14"
    legacy = "10.49.8"
    portal.load(portal_dir, notices.inventory_pin(live))
    data = {p.relative_to(portal_dir).as_posix(): p.read_bytes()
            for p in portal_dir.rglob("*") if p.is_file()}
    current = data["inventory.json"]
    manifest = json.loads(current)
    builder = (ROOT / BUILDER).read_bytes()

    def inputs(name):
        path = source / name
        assert path.resolve(strict=True) == path and path.is_file()
        return path.read_bytes()

    result = {live: rebuild(live, current, builder, inputs, binary)}
    with ZipFile(BytesIO(checked_archive(previous))) as archive:
        old = archive.read(OLD_STATIC + "inventory.json")
        assert digest(old) == notices.inventory_pin(legacy)
        earlier = json.loads(old)
        assert earlier["packages"] == manifest["packages"]
        # Only the pinned frame changed in the builder. Restore the earlier
        # pin in a private copy. Check its whole digest before execution.
        prior_builder = builder.replace(manifest["inputs"][FRAME].encode(),
                                        earlier["inputs"][FRAME].encode())

        def previous_input(name):
            return inputs(name) if name.startswith("web/node_modules/") else archive.read(OLD_SOURCE + name)

        result[legacy] = rebuild(legacy, old, prior_builder, previous_input, binary)
        generated = notices.documents(archive.read("notices/original-10.49.2.html"), manifest, data, release=live)
        assert generated["notices/static-inventory.json"] == current
        report = json.loads(generated["notices/static-portal.json"])
        assert report["release"] == live and report["license_review_complete"] is False
        for item in report["packages"] + report["supplemental"]:
            assert digest(generated[item["file"]]) == item["sha256"]
        result["notice_texts"] = len(report["packages"]) + len(report["supplemental"])
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("portal", "source", "previous", "esbuild"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.portal, args.source, args.previous, args.esbuild), indent=2))
