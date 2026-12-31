"""Verify the three school acceptance records against their archived 3405e7cc80d5 inputs."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from scripts.delivery_signature.verify import _regular, _unique
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import operations_history_release as previous
from scripts.qa_files import _cli_path, _read, _require

RELEASE = "3405e7cc80d5"
PROOFS = ROOT / "docs/testing/assets"
RECORDS = {
    "grade205": "dd1005299f9043f4725d454284e09e3bb74b1e14acd9af94e7c803e3a7c5172a",
    "grade206": "86b0c2680b5db3962b5b6086ee558718bc14d746938ec3d77312d674e389b6d3",
    "grade207": "489664f1d91912e4a01e5a663411aca6a685c0775010c0d9e60cf35f25b7a760",
}
ARCHIVED = {
    "scripts/deploy/deploy.py": "544214552d9d3ee8c468730e228215f75a46df3393f9fdcb8440668c0f6d8074",
    "src/autograde/operations_readiness.py": "99c1069b8095a23742aa31068b7013ba736c59b9ff2c7bbab91f046dc9867b20",
}
INSPECTOR = "scripts/build_portal_inspect.py"
ERROR = "학교 인수판 3405e7cc80d5의 보관 매체와 검증 기록을 확인하세요."


def _prepare(media, tree):
    """Read both reviewed server archives. Neither archive is placed on the import path."""
    _require(previous.COMMITS[2][:12] == RELEASE, ERROR)
    folder = media / ("Autograde-Portal-Review-" + RELEASE) / "candidate/portal"
    for edition in ("standard", "google"):
        raw = _read(folder / f"Autograde-Portal-{edition}.zip", 34 << 20)
        _require(sha256(raw).hexdigest() == previous.INSTALLERS[edition, 2], ERROR)
        files = verified_server(BytesIO(raw), edition, previous.ARCHIVES[edition])
        for name, expected in ARCHIVED.items():
            data = files["source/" + name]
            _require(sha256(data).hexdigest() == expected, name)
            dest = tree / name
            if edition == "standard":
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                dest.write_bytes(data)
            else:
                _require(_read(dest, 256 << 10) == data, name)
    # Only the pinned inspector is loaded from this private directory. Its policy
    # extractor reads deploy.py as text and performs its own original hash check.
    for name in (INSPECTOR, "scripts/deploy/deployment_config.py", "scripts/deploy/installation_profile.py",
                 "scripts/check_gradebook_site.py", "scripts/portal_installer/install_diagnosis.py",
                 "scripts/portal_installer/portal_failure.py", "scripts/portal_installer/portal_inspect.py",
                 "docs/operations/portal-install-help.md"):
        target = tree / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.write_bytes(_read(ROOT / name, 256 << 10))
    _require(sha256(_read(tree / INSPECTOR, 16 << 10)).hexdigest() ==
             "3fd34281af4ba77aade68fed45c3d1c5fc31b13e9aeccdb1eea9f5b9537e49b3", ERROR)


def _check_list(raw, base, *, archive=None, lists=None):
    seen = set()
    for line in raw.decode().splitlines():
        digest, name = line.split("  ", 1)
        path = Path(name)
        _require(path.as_posix() == name and not path.is_absolute() and ".." not in path.parts
                 and name not in seen, ERROR)
        seen.add(name)
        root = archive if archive is not None and name in ARCHIVED else base
        if lists is not None and name in ("source.sha256", "media.sha256"):
            lists[name] = _read(root / path, 32 << 10)
            actual = sha256(lists[name])
        else:
            with _regular(root / path) as (stream, size):
                _require(size <= 128 << 20, ERROR)
                actual = file_digest(stream, "sha256")
        _require(actual.hexdigest() == digest, f"{name} — 보관 기록과 지문이 다릅니다.")
    return len(seen)


def _records(media, tree):
    verified = {}
    for grade, pin in RECORDS.items():
        folder = PROOFS / grade
        manifest = _read(folder / "SHA256SUMS", 32 << 10)
        _require(sha256(manifest).hexdigest() == pin, ERROR)
        # Parse exactly the subsidiary lists verified against the outer index.
        lists = {}
        count = _check_list(manifest, folder, lists=lists)
        verified[grade] = dict(records=count, source=_check_list(lists["source.sha256"], ROOT, archive=tree),
                               media=_check_list(lists["media.sha256"], media))
    return verified


# Isolate module caching and load only the checkout's pinned inspector from the
# staging tree. The archived deployment and readiness sources are data only.
VERIFY = """
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
here, tree, media = map(Path, sys.argv[1:])
sys.path[:0] = [str(here), str(here.parents[1])]
import scripts
spec = spec_from_file_location("scripts.build_portal_inspect", tree / "scripts/build_portal_inspect.py")
inspector = module_from_spec(spec)
sys.modules[spec.name] = inspector
spec.loader.exec_module(inspector)
assert inspector.ROOT == tree and str(tree) not in sys.path

import check_intake_records as intake
import check_classroom_network207 as lab
from scripts.classroom_accept import package
assert package.kit.school.previous.desk.helpkit.original is inspector
proof = here.parents[1] / "docs/testing/assets"
kit = media / package.ZIP
checks = dict(intake=intake.check(media),
              components=lab.reference.verify(media, proof / "grade206/components.json"),
              package=package.build(media, kit, check=True),
              network=lab.verify(media, kit, proof / "grade207/network.json"))
print(json.dumps(checks, sort_keys=True))
"""


def check(media):
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir(), ERROR)
    with TemporaryDirectory(prefix="ag-school-archive-") as tmp:
        tree = Path(tmp).resolve()
        _prepare(media, tree)
        verified = _records(media, tree)
        output = subprocess.check_output([sys.executable, "-ISB", "-c", VERIFY, HERE, tree, media],
                                         text=True, timeout=180, stdin=subprocess.DEVNULL)
        report = json.loads(output, object_pairs_hook=_unique)
        kit = json.loads(_read(PROOFS / "grade207/kit.json", 4096), object_pairs_hook=_unique)
        cleanup = json.loads(_read(PROOFS / "grade207/cleanup.json", 4096), object_pairs_hook=_unique)
        _require(json.dumps(kit, sort_keys=True) == json.dumps(report["package"], sort_keys=True)
                 and kit["release"] == report["components"]["release"] == RELEASE
                 and cleanup["executables_equal"] and cleanup["intermediate_removed"]
                 and cleanup["removed_sha256"]["lab.zip"] == report["network"]["tested_zip_sha256"]
                 and cleanup["removed_sha256"]["review2.zip"] == kit["zip_sha256"]
                 == report["network"]["current_zip_sha256"]
                 and report["network"]["executables_match"] and not report["network"]["same_archive"]
                 and report["intake"]["orders_created"] == 0 and _records(media, tree) == verified, ERROR)
    _require(not os.path.lexists(tree), ERROR)
    return dict(report, release=RELEASE, records_verified=True, checksums=verified,
                archived_inputs=ARCHIVED, temporary_removed=True, orders_created=0,
                live_test=False, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(cli.parse_args().media), sort_keys=True, indent=2))
