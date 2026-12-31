"""Version and input binding for the .49 portal inventory and receiving tools."""
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from scripts import assemble_lab_delivery as assembly, build_portal_inventory as inventory
from scripts import build_portal_receiving as receiving

TARGET = "R10.49.49"
FOLDER = receiving.ROOT.parent / "output"


def test_release_selection_does_not_change_the_48_defaults():
    lab = receiving.manifest(TARGET)
    assert sha256(lab).hexdigest() == "16ee215b54d90725fc713f7cbdc3543793df36599971eecea0a2860dcbe24ed2"
    assert json.loads(lab)["artifacts"] == [dict(
        audience="institution", name="Autograde-Portal-R10.49.49-Operator.zip", release=TARGET,
        size=41511072, sha256="8a0b977d621b7892dbb901e658583bc4d20576985e8bf2e40a5e865efd085449")]
    assert receiving.manifest() == receiving.manifest("R10.49.48")
    assert sha256(receiving.manifest()).hexdigest() == "40099803c286498301bd5b13aeb180b75948f5b9be6320c73aa7467d392ca1c3"
    with pytest.raises(ValueError):
        receiving.manifest("R10.49.47")


def test_lab_release_rejects_old_zip_and_duplicate_selectors(tmp_path):
    folder = tmp_path.resolve()
    out = folder / "out"
    (folder / receiving.OPERATOR).write_bytes(b"old")
    with pytest.raises(ValueError):
        receiving.prepare(folder, out, target=TARGET)
    with pytest.raises(SystemExit) as error:
        receiving.main(["prepare", "--target", TARGET, "--target", receiving.RELEASE,
                        "--folder", str(folder), "--output", str(out)])
    assert error.value.code == 2 and not out.exists()


@pytest.mark.parametrize("fault", ["missing", "extra", "duplicate", "proxy", "index", "sums"])
def test_lab_zip_must_match_the_nine_reviewed_paths_and_contents(monkeypatch, fault):
    files = {name: name.encode() for name in assembly.PINS}
    monkeypatch.setattr(assembly, "PINS", {name: sha256(data).hexdigest() for name, data in files.items()})
    files["index.html"] = assembly.landing()
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode()

    def snapshot():
        buf = BytesIO()
        with ZipFile(buf, "w") as archive:
            for name, data in files.items():
                archive.writestr(assembly.FOLDER + "/" + name, data)
            if fault == "duplicate" and len(files) == 8:
                with pytest.warns(UserWarning, match="Duplicate name"):
                    archive.writestr(assembly.FOLDER + "/index.html", files["index.html"])
        return buf.getvalue()

    assert len(receiving.check_lab_operator(snapshot())) == 9
    if fault in ("missing", "duplicate"):
        del files[assembly.PROXY]
    elif fault == "extra":
        files["other.txt"] = b"extra"
    else:
        files[{"proxy": assembly.PROXY, "index": "index.html", "sums": "SHA256SUMS"}[fault]] = b"changed"
    with pytest.raises(ValueError):
        receiving.check_lab_operator(snapshot())


@pytest.mark.parametrize("target,verify_pin,inventory_pin", [
    ("R10.49.48", "061957b192d7df2a686025e9cada1fd800ace60841b7025dabd78e871842d297",
     "53eab8da113b03fa8743430e05634306aebcb4b3d8d1a7d3672c85504f6eb64a"),
    (TARGET, "e0cef9eeee2d10b5b4f76d19cda5e166cf71fa2827d69997c6b785221f5bc40e",
     "4f155ee837406999ae2a1b3027092b190e8c94b7c52323ef23d0b9cd4e546232"),
])
def test_rebuild_published_tools_for_each_target(tmp_path, target, verify_pin, inventory_pin):
    operator, = receiving.catalog(target)
    if not all((FOLDER / name).is_file() for name in (operator, inventory.REFERENCE)):
        pytest.skip("Requires the institution operator ZIP and the .32 reference on the packaging host")
    verify = tmp_path.resolve() / "verify"
    review = tmp_path.resolve() / "inventory"
    pins = receiving.prepare(FOLDER, verify, target=target)
    assert pins[f"Autograde-Portal-Verify-{target}.zip"] == verify_pin
    assert receiving.prepare(FOLDER, verify, target=target, check=True) == pins
    assert (verify / "delivery.json").read_bytes() == receiving.manifest(target)
    assert operator in (verify / "VERIFY.html").read_text()
    result = inventory.build(FOLDER, review, target=target)
    assert result["archive_sha256"] == inventory_pin
    assert inventory.build(FOLDER, review, target=target, check=True) == result
    report, locks, sbom = (json.loads((review / name).read_bytes())
                           for name in ("report.json", "locks.json", "software.cdx.json"))
    assert target == result["release"] == report["release"] == locks["release"]
    assert sbom["metadata"]["component"]["version"] == target
    assert report["inputs"][operator] == receiving.catalog(target)[operator][3]
    assert target in (review / "START.html").read_text()
    assert all(report[flag] is False for flag in inventory.FLAGS)
    if target == TARGET:
        files = report["operator_files"]
        assert len(files) == 9 and files["SHA256SUMS"] == report["sha256sums"]
        assert files[assembly.PROXY] == assembly.PINS[assembly.PROXY]
        assert files[assembly.UPDATE] == report["update_sha256"] == assembly.PINS[assembly.UPDATE]
        for path in (review, verify):
            assert "--target " + target in (path / "README.md").read_text()
