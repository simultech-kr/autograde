"""Recheck the 3405e7cc80d5 Installed-Pack record in an updated checkout, without installation."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import check_archived_school as archive
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require

PROOF = ROOT / "docs/testing/assets/grade194"
SUMS = "a20007e1354b74219eac5b633dbf32e236ec91279f098040b8c7fd6e4711a9ba"
ERROR = "운영 이력판의 설치 패키지 점검 도구와 보관 기록, 원본 매체를 확인하세요."


def records(media):
    raw = _read(PROOF / "SHA256SUMS", 32 << 10)
    _require(sha256(raw).hexdigest() == SUMS, ERROR)
    lists = {}
    count = archive._check_list(raw, PROOF, lists=lists)
    return dict(records=count, source=archive._check_list(lists["source.sha256"], ROOT),
                media=archive._check_list(lists["media.sha256"], media))


# The two archived application sources are data only. Inject just the private,
# hash-checked inspector into an isolated process before importing the old verifier.
VERIFY = """
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
here, tree, media = map(Path, sys.argv[1:4])
sys.path[:0] = [str(here), str(here.parents[1])]
import scripts
from scripts.qa_files import _read
assert str(tree) not in sys.path and str(media) not in sys.path
path = tree / "scripts/build_portal_inspect.py"
assert sha256(_read(path, 16 << 10)).hexdigest() == "3fd34281af4ba77aade68fed45c3d1c5fc31b13e9aeccdb1eea9f5b9537e49b3"
spec = spec_from_file_location("scripts.build_portal_inspect", path)
inspector = module_from_spec(spec)
sys.modules[spec.name] = inspector
spec.loader.exec_module(inspector)
import check_installed_pack_records as prior
import check_history_release as release
assert inspector.ROOT == tree and release.desk.helpkit.original is inspector
assert prior.kit.site.VERSION == release.desk.VERSION == "3405e7cc80d5"
print(json.dumps(prior.check(media, recompute=sys.argv[4] == "yes"), sort_keys=True))
"""


def check(media, *, recompute=False):
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir()
             and type(recompute) is bool and archive.RELEASE == "3405e7cc80d5", ERROR)
    counts = records(media)
    expected = json.loads(_read(PROOF / "verification.json", 4096), object_pairs_hook=_unique)
    _require(expected["recomputed"] is True and expected["records_verified"] is True, ERROR)
    with TemporaryDirectory(prefix="ag-installed-archive-") as scratch:
        tree = Path(scratch).resolve()
        archive._prepare(media, tree)
        result = subprocess.check_output(
            [sys.executable, "-ISB", "-c", VERIFY, HERE, tree, media, "yes" if recompute else "no"],
            stdin=subprocess.DEVNULL, timeout=240, text=True)
        report = json.loads(result, object_pairs_hook=_unique)
        _require(json.dumps(report, sort_keys=True) == json.dumps(dict(expected, recomputed=recompute),
                                                                   sort_keys=True), ERROR)
    _require(not os.path.lexists(tree) and records(media) == counts, ERROR)
    return dict(report, release=archive.RELEASE, checksums=counts, temporary_removed=True, live_test=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--recompute", action="store_true", help="원본 의존성 묶음 6개에서 기준을 다시 계산")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as a regular user.")
    options = cli.parse_args()
    os.umask(0o077)
    print(json.dumps(check(options.media, recompute=options.recompute), sort_keys=True))
