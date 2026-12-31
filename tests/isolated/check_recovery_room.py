"""Compare the offline .45 Ubuntu VM input with the final delivery without installing the kit."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_recovery_room as room, build_publication_room as pack
from scripts.classroom_recovery_policy import RECOVERY

NAME = room.NAME
ASSETS = Path(room.__file__).parent / "distribution_inputs/classroom-4945"
DIRECT = "START.html"


def check_zip(folder, records, digest):
    path = folder / (NAME + ".zip")
    with path.open("rb") as src:
        assert file_digest(src, "sha256").hexdigest() == digest
    assert (folder / (path.name + ".sha256")).read_text() == f"{digest}  {path.name}\n"
    direct = (folder / DIRECT).read_bytes()
    assert digest.encode() in direct
    if records:
        assert direct == pack.operator_page(direct_hash=digest, release=room.RELEASE)
    checked = {}
    with ZipFile(path) as z:
        assert len(z.namelist()) == len(set(z.namelist()))
        checked["__main__.py"] = sha256(z.read("__main__.py")).hexdigest()
        assert z.read("__main__.py") == pack.command(direct=True, release=room.RELEASE)
        paths = [item for item in z.namelist() if item != "__main__.py"]
        assert all(item.startswith(NAME + "/") for item in paths)
        entries = {item.removeprefix(NAME + "/"): item for item in paths}
        sums = z.read(entries.pop("SHA256SUMS")).decode()
        if records:
            assert z.read(entries[DIRECT]) == pack.operator_page(release=room.RELEASE)
        assert z.read(entries["check-lab.py"]) == pack.command(direct=False, release=room.RELEASE)
        assert z.read(entries["RESULTS.html"]) == room.measurement_page(records)
        required = {"check-lab.py", "RESULTS.html", "README.md", DIRECT}
        for cpu, pin in room.KITS.items():
            bundle = f"{cpu}/{NAME}-{cpu}.zip"
            raw = z.read(entries[bundle])
            assert sha256(raw).hexdigest() == pin
            required.add(bundle)
            with ZipFile(BytesIO(raw)) as kit:
                assert sha256(kit.read("QA3.pyz")).hexdigest() == pack.RUNNER
                for edition in RECOVERY:
                    assert sha256(kit.read(f"server/{edition}.tar.gz")).hexdigest() == RECOVERY[edition]
                    cache = f"offline/{edition}/ubuntu-{cpu}.zip"
                    required.add(cache)
                    assert sha256(z.read(entries[cache])).hexdigest() == pack.room.BUNDLES[cpu][edition]
            required.update({f"{cpu}/README.md", f"{cpu}/START.html"})
        assert required == set(entries)
        pins = []
        for name, member in entries.items():
            raw = z.read(member)
            if name.endswith((".html", ".md")) and name != DIRECT:
                assert raw == (folder / name).read_bytes()
            key = sha256(raw).hexdigest()
            pins.append(f"{key}  {name}\n")
            if name not in {DIRECT, "RESULTS.html", "README.md"}:
                checked[name] = key
        assert "".join(sorted(pins)) == sums
    return checked


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap", type=Path, required=True)
    parser.add_argument("--delivery", type=Path, required=True)
    parser.add_argument("--bootstrap-sha256", required=True)
    parser.add_argument("--delivery-sha256", required=True)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated:
        parser.error("Use Python -IB with assertions enabled")
    inputs = check_zip(args.bootstrap, [], args.bootstrap_sha256)
    outputs = check_zip(args.delivery, [ASSETS / "workers4", ASSETS / "workers8"], args.delivery_sha256)
    assert inputs == outputs
    print(json.dumps(dict(release=room.VERSION, bootstrap=args.bootstrap_sha256, delivery=args.delivery_sha256,
                          matched=inputs, server=RECOVERY, runner=pack.RUNNER, production_approved=False),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
