"""Rebuild both server wheels and the .51 update ZIP from pinned .50/.51 inputs.

Reuse the .50 lab and unchanged sources. Read changed sources, instructions,
profile examples and the original trial metadata from the .51 distribution.
Do not use Git state or the current application checkout as build inputs.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_python_institution as kit
from scripts.build_operations_update import PORTAL_51
from scripts.classroom_maintenance import checked
from scripts.portal_update import ops_release, ux_release

PIN = "cebe92f6eb8830db40d3a01ffb51c1e276cec804bf4678c5884727dcb2b1d851"
MODULES = {"backup_health", "deployment_backup", "instructor_design", "operations", "operations_cli",
           "operations_readiness", "operations_web"}
CHANGES = {"scripts/deploy/deploy.py", *("src/autograde/" + name + ".py" for name in MODULES)}
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
GENERATED = {WHEEL, kit.deploy.SERVER_REQUIREMENTS, kit.deploy.PYTHON_LAB}


def unpack(data, expected, directory):
    assert sha256(data).hexdigest() == expected
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        assert all(item.isfile() and item.name.startswith(kit.NAME + "/") for item in archive)
        archive.extractall(directory, filter="data")
    return directory / kit.NAME


def compare(media, source, work, dest, edition, tools):
    old_zip = media / ("Autograde-Portal-" + ux_release.VERSION) / f"Autograde-Portal-{edition}.zip"
    with ZipFile(BytesIO(checked(old_zip, ux_release.OPERATORS[edition], 16 << 20))) as old:
        previous = unpack(old.read(edition + ".tar.gz"), ux_release.ARCHIVES[edition], work / "original")
    current = unpack(source, ops_release.ARCHIVES[edition], work / "trial")
    old = kit.deploy.source_files(previous / "source")
    new = kit.deploy.source_files(current / "source")
    diff = {p for p in set(old) | set(new) if old.get(p) != new.get(p)}
    assert diff == CHANGES | {WHEEL} and set(new) - set(old) == {"src/autograde/backup_health.py"}
    assert set(old) - set(new) == set() and len(new) == 432
    metadata = json.loads((current / "RELEASE.json").read_bytes())
    assert metadata["trial"] and not metadata["production_approved"]
    assert bool(metadata.get("google_client_available")) == (edition == "google")
    # Only the selected .51 edits are inputs. No packaged wheel, runtime
    # or exported requirements are present in the isolated build directory.
    build = work / "build"
    inputs = {p: digest for p, digest in new.items() if p not in GENERATED}
    for name in inputs:
        target = build / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile((current if name in CHANGES else previous) / "source" / name, target)
        assert kit.sha(target) == inputs[name]
    kit.build_server(build, inputs, work, previous / "source" / kit.deploy.PYTHON_LAB,
                     build_tools=tools, with_google=edition == "google")
    assert inputs == new
    for name in new:
        shutil.copyfile(build / name, current / "source" / name)
    kit.deploy.write_json(current / "source" / kit.deploy.EXPORT_MANIFEST, inputs)
    (current / "SHA256SUMS").unlink()
    kit.archive(current, dest)
    assert kit.sha(dest) == ops_release.ARCHIVES[edition]
    return dict(before=ux_release.ARCHIVES[edition], after=kit.sha(dest), files=len(inputs),
                identical_runtime_inputs=len(set(old) - diff), wheel_sha256=inputs[WHEEL],
                requirements_sha256=inputs[kit.deploy.SERVER_REQUIREMENTS], lab_sha256=inputs[kit.deploy.PYTHON_LAB])


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--update", type=Path, required=True)
    parser.add_argument("--build-tools", type=Path, default=kit.DEFAULT_BUILD_TOOLS)
    args = parser.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 12):
        parser.error("Use Python 3.12 with assertions enabled")
    os.umask(0o077)
    editions = {}
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with ZipFile(BytesIO(checked(args.update, PIN, 24 << 20))) as archive:
            for edition in ("standard", "google"):
                output = base / f"Autograde-Operations-{edition}-trial.tar.gz"
                editions[edition] = compare(args.media, archive.read(f"server/{edition}.tar.gz"), base / edition,
                                             output, edition, args.build_tools)
        assert PORTAL_51.build(base, base / PORTAL_51.guide.ARCHIVE) == PIN
    print(json.dumps(dict(update_sha256=PIN, changed_inputs=sorted(CHANGES), editions=editions,
                          guides_and_metadata_reused=True, production_approved=False,
                          python=sys.version.split()[0], uv=kit.UV_VERSION, setuptools=kit.SETUPTOOLS_VERSION),
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
