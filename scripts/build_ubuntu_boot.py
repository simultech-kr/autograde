"""Build or compare the separate Ubuntu boot kit. Do not install, enable or restart anything."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_boot import portal_boot as boot

SERVICE = "autograde-portal@.service"
SOURCES = ROOT / "scripts/ubuntu_boot"
MEDIA = {
    "08ca712571a0": ("Autograde-Portal-Python-08ca712571a0",
                     "b389b41a3d08af8e53c346ded28de9fa444825afbf91029ea9bcf4db326fb102",
                     "a3fce23bd067ac1734a534f8febdfbcc5e29de3377fed4deea9916194b813529"),
    "6e6e9655ee88": ("Autograde-Portal-Review-6e6e9655ee88/candidate/portal",
                     "e6067c238f056b41557281ce98d9522ec616fe530d36e9e420c36c5f4bdafcf4",
                     "f68bb9d9bec2d9a8c65e2b8f82ea035c23add5fe9cc2a89f2feed52cc29fd667"),
}


def releases(media):
    pins = {}
    for release, (folder, standard, google) in MEDIA.items():
        for edition, original in (("standard", standard), ("google", google)):
            archive = _read(media / folder / f"Autograde-Portal-{edition}.zip", 16 << 20)
            _require(sha256(archive).hexdigest() == original, "Review portal ZIP")
            with ZipFile(BytesIO(archive)) as z:
                blob = z.read(edition + ".tar.gz")
            with tarfile.open(fileobj=BytesIO(blob)) as server:
                members = {m.name.partition("/source/")[2]: m for m in server if "/source/" in m.name}
                manifest = json.load(server.extractfile(members.pop(".autograde-source-manifest.json")))
                _require(manifest.keys() <= members.keys() and all(
                    m.isfile() and sha256(server.extractfile(m).read()).hexdigest() == manifest[k]
                    for k, m in members.items() if k in manifest), "Release contents differ")
                pins[sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()] = (release, edition)
    _require(pins == boot.MANIFESTS, "Review portal boot compatibility")


def files():
    result = {name: _read(SOURCES / name, 64 << 10) for name in ("portal_boot.py", SERVICE)}
    result["README.md"] = _read(ROOT / "docs/operations/ubuntu-boot.md", 64 << 10)
    result["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {key}\n"
                                   for key, data in sorted(result.items())).encode()
    return result


def package(contents):
    """Stable bytes for the offline transfer, with no filesystem owner or timestamps."""
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in sorted(contents.items()):
            item = ZipInfo("Autograde-Ubuntu-Boot/" + name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            archive.writestr(item, data)
    return stream.getvalue()


def publish(media, folder, *, verify, bundle=None):
    releases(media)
    contents = files()
    _require(folder.resolve(strict=False) == folder, "Check boot kit location")
    if bundle:
        _require(bundle.resolve(strict=False) == bundle and not bundle.is_relative_to(folder)
                 and (verify or not os.path.lexists(bundle)), "Use a separate boot ZIP path")
    if not verify:
        folder.mkdir(mode=0o700)
        for name, data in contents.items():
            _write(folder / name, data)
    _require({f.name for f in folder.iterdir()} == set(contents)
             and all(_read(folder / key, len(data)) == data for key, data in contents.items()),
             "Check boot kit files")
    if bundle:
        expected = package(contents)
        if not verify:
            _write(bundle, expected)
        _require(_read(bundle, len(expected)) == expected, "Review boot ZIP")
    return sha256(contents["SHA256SUMS"]).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--bundle", type=_cli_path, help="Additional ZIP for transfer")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    os.umask(0o077)
    print(publish(args.media, args.verify or args.output, verify=args.verify is not None, bundle=args.bundle), " SHA256SUMS")


if __name__ == "__main__":
    main()
