"""Test the final school ZIP with a disposable ledger and four signatures, one machine at a time."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_ledger_intake as prior
import ledger_supplier
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.deadlines_school import distribution as package, registry
from scripts.qa_files import _cli_path, _read


def trial_bytes():
    raw = _read(HERE / "ledger_intake_guest.py", 64 << 10)
    assert sha256(raw).hexdigest() == "a386440cea774c85f8711d9fa5cd1ff31ea2dfb5f9c22895a5943f44161c8b45"
    source = replace_once(raw.decode(), 'count = 503 if edition == "standard" else 504',
                          '''count = 505 if edition == "standard" else 506
        assert receipt["release"] == pins["release"] == "3d1ca87cd4ba"
        note = json.loads((order / "support/dispatch.json").read_bytes())
        assert note["receiver_sha256"] == digest(tool)
        assert note["release"] == pins["release"] and note["target"] == target
        assert "서명 4개" in (classroom / "START.html").read_text()
        assert pins["release"] in (classroom / "school/START.html").read_text()''')
    return replace_once(source, "grader_verified=True, offline_verified=True,",
                        "grader_verified=True, offline_verified=True, issuer_bound_to_tool=True,").encode()


def run(media, target, output):
    supplier = _private(ledger_supplier, "b2cbc63b730327bfb0f19d147e3b6aa816ef688c6eb38dbe69aab2a35611ef8e")
    supplier.kit, supplier.order = package.kit, package.order
    supplier.receipt, supplier.main = package.receipt, registry
    test = _private(prior, "283eaa79ec9abeed82e1238374a1b43df79d0b2d66235b2e5bf177e474dbe302")
    test.issue, test.package = supplier.issue, package
    test.order, test.receipt = package.order, package.receipt
    test._read = lambda path, limit: trial_bytes() if path == HERE / "ledger_intake_guest.py" else _read(path, limit)
    test.run(media, media / package.ZIP, target, output)


def browser(media, output):
    from check_intake_guide import check
    assert not output.is_relative_to(media) and not output.exists()
    archive = media / package.ZIP
    proof = package.build(media, archive, check=True)
    with TemporaryDirectory(prefix="school-intake-ui-") as temp:
        root = Path(temp).resolve()
        with ZipFile(archive) as z:
            for name in (package.TOOL, "START.html", "SHA256SUMS"):
                (root / name).write_bytes(z.read("tool/" + name))
        assert proof["guide_sha256"] == package.digest((root / "START.html").read_bytes())
        result = check(root / "START.html")
    assert not root.exists()
    with output.open("xb") as stream:
        stream.write(package.receipt.encode(dict(browser=result, archive=proof, temporary_removed=True)))


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--target", required=True, choices=[*package.order.offline.TARGETS, "browser"])
    parser.add_argument("--output", required=True, type=_cli_path)
    args = parser.parse_args()
    if args.target == "browser":
        browser(args.media, args.output)
    else:
        run(**vars(args))
