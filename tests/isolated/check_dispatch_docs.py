"""Rehearse the two documented supplier commands and the separately delivered receiver."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_classroom55_receipt_cli import launch
from check_school_dispatch import ORG, NUMBER
from scripts.school_dispatch import package, receipt
from scripts.qa_files import _read, _cli_path

kit, SSH = package.kit, "/usr/bin/ssh-keygen"
DOC = ROOT / "docs/operations/school-dispatch.md"


def run(media):
    kit.order.intake.environment()
    assert media == (ROOT.parent / "output").resolve()
    expected = package.package(media, media / (kit.FOLDER + ".zip"), check=True)
    body = _read(DOC, 64 << 10)
    assert all(expected[k].encode() in body for k in ("tool_sha256", "zip_sha256"))
    blocks = re.findall(r'\x60{3}bash\n([^\x60]+?)\n\x60{3}', body.decode())
    assert len(blocks) == 3
    for block in blocks:
        subprocess.run(["/bin/bash", "-n"], input=block.encode(), check=True)
    original = (ROOT / "docs/operations/offline-order.md").read_text()
    issue, = [b for b in re.findall(r'\x60{3}bash\n([^\x60]+?)\n\x60{3}', original)
              if "scripts/build_offline_order.py issue" in b]
    setup, command = blocks[1].split("python3.12 -ISB scripts/build_school_dispatch.py draft", 1)
    assert command.startswith(" --media")
    with TemporaryDirectory(prefix="school-docs-") as tmp:
        site = Path(tmp).resolve()
        shipment = site / "전달 자료"
        shipment.mkdir(mode=0o700)
        scope = kit.order.io.NAMESPACE
        with TemporaryDirectory(prefix="school-signer-") as private:
            signer = Path(private).resolve()
            launch(signer, SSH, "-q", "-t", "ed25519", "-N", "", "-f", "publisher", "-C", "qa-only")
            pin = launch(signer, SSH, "-lf", "publisher.pub", "-E", "sha256").decode().split()[1]
            common = "\n".join((str(shipment), ORG, NUMBER, "standard", "ubuntu-arm64", pin, ""))

            def invoke(script, *, fail=False):
                proc = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", script],
                                      cwd=ROOT, input=common.encode(), capture_output=True, timeout=260,
                                      env={"PATH": str(Path(sys.executable).parent) + ":/usr/bin:/bin",
                                           "HOME": str(site), "proof": str(signer), "out": str(shipment / "order"),
                                           "media": str(media), "desk": str(media / kit.order.FOLDER), "publisher": pin})
                assert proc.returncode == int(fail) and not proc.stderr, proc.returncode
                assert not any(v.encode() in proc.stdout for v in (ORG, NUMBER, str(shipment), str(signer)))
                data = json.loads(proc.stdout)
                assert data["ok"] is not fail and not data["production_approved"]
                return data

            def signature(file, namespace):
                return launch(signer, SSH, "-Y", "sign", "-f", "publisher", "-n", namespace, data=file.read_bytes())

            for name, folder in (("delivery.json", kit.order.original.FOLDER), ("offline.json", kit.order.FOLDER)):
                (signer / (name + ".sig")).write_bytes(signature(media / folder / name, scope))
            assert invoke(issue)["orders_created"] == 1
            draft = invoke(blocks[1])
            assert draft["verified_signatures"] == 2 and draft["signing_required"]
            assert invoke(setup + blocks[2], fail=True)["stage"] == "support"
            text = shipment / "support/dispatch.json"
            assert sha256(text.read_bytes()).hexdigest() == draft["dispatch_sha256"]
            text.with_suffix(".json.sig").write_bytes(signature(text, receipt.NAMESPACE))
        assert not signer.exists()
        report = invoke(setup + blocks[2])
        assert report["verified_signatures"] == 3 and report["recipient_matched"]
        assert report["dispatch_sha256"] == draft["dispatch_sha256"] and report["verified_files"] == 11
        assert invoke(blocks[1], fail=True)["stage"] == "shipment"
        assert report == invoke(setup + blocks[2])
    assert not site.exists()
    return dict(passed=True, doc_sha256=sha256(body).hexdigest(), tool_sha256=expected["tool_sha256"],
                temporary_removed=True, synthetic=True, signature_required=True, overwrite_refused=True,
                target="ubuntu-arm64", edition="standard", institution_orders=0, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(run(args.media), sort_keys=True, indent=2))
