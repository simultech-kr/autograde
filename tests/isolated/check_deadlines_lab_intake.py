"""Run the full signed handover from all six files of the lab ZIP, without an installation."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_deadlines_school as matrix
from scripts import build_deadlines_lab as lab
from scripts.qa_files import _read, _cli_path


def inputs(media, archive, *, check):
    assert check
    info = lab.build(media, archive, check=True)
    data = _read(archive, 1 << 20)
    assert sha256(data).hexdigest() == info["zip_sha256"]
    with ZipFile(BytesIO(data)) as z:
        guide = sha256(z.read("tool/START.html")).hexdigest()
    return dict(info, guide_sha256=guide, tool_sha256=info["intake_sha256"])


def trial_bytes():
    """Run the same restart matrix with the actual lab subfolder present throughout."""
    source = matrix.trial_bytes()
    assert sha256(source).hexdigest() == "3e9e9aea7a32799081db12a82bddb4dd3a67f501812f77e1a892fa0c51c75c55"
    text = matrix.replace_once(source.decode(), '        assert sorted(z.namelist()) == sorted(names)', '''
        names.extend(["tool/lab/Lab.pyz", "tool/lab/Seat.pyz", "tool/lab/START.html"])
        assert sorted(z.namelist()) == sorted(names)''')
    text = matrix.replace_once(text, "        for n in names:", '''        (root / "tool/lab").mkdir(mode=0o700)
        for n in names:''')
    text = matrix.replace_once(text, '    first = "python3.12 -ISB tool/School-Intake.pyz"', '''
    assert 'href="lab/START.html"' in page
    lab = inventory(root / "tool")
    assert lab["lab/Lab.pyz"] == pins["lab_sha256"] and lab["lab/Seat.pyz"] == pins["seat_sha256"]
    assert (root / "tool/SHA256SUMS").read_text() == "".join(
        lab[k] + "  " + k + "\\n" for k in sorted(lab) if k != "SHA256SUMS")
    first = "python3.12 -ISB tool/School-Intake.pyz"''')
    text = matrix.replace_once(text, "    return dict(passed=True, edition=edition,",
                              '''    assert inventory(root / "tool") == lab
    return dict(passed=True, lab_preserved=True, edition=edition,''')
    compile(text, "trial.py", "exec")
    return text.encode()


def run(media, target, output):
    matrix.package.order.intake.environment()
    supplier = matrix._private(matrix.ledger_supplier, "b2cbc63b730327bfb0f19d147e3b6aa816ef688c6eb38dbe69aab2a35611ef8e")
    supplier.kit, supplier.order = lab.intake.kit, lab.intake.order
    supplier.receipt, supplier.main = lab.intake.receipt, matrix.registry
    driver = matrix._private(matrix.prior, "283eaa79ec9abeed82e1238374a1b43df79d0b2d66235b2e5bf177e474dbe302")
    driver.package = SimpleNamespace(build=inputs, RELEASE=lab.RELEASE, digest=lab.intake.digest)
    driver.issue, driver.order, driver.receipt = supplier.issue, supplier.order, supplier.receipt
    driver._read = lambda path, limit: trial_bytes() if path == HERE / "ledger_intake_guest.py" else _read(path, limit)
    driver.run(media, media / lab.ZIP, target, output)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--target", choices=lab.intake.order.offline.TARGETS, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    os.umask(0o077)
    run(**vars(cli.parse_args()))
