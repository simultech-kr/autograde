"""Check the .50 institution-only verifier and inventory without shipping any signature."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from runpy import run_path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import assemble_ux_delivery as recipe
from scripts import build_portal_inventory as inventory
from scripts import build_portal_receiving as receiving


TARGET = "R10.49.50"
OUT = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", receiving.ROOT.parent / "output")).resolve()
VERIFY = "Autograde-Portal-Verify-R10.49.50"
REVIEW = "Autograde-Portal-Inventory-R10.49.50"
OPERATOR = "Autograde-Portal-R10.49.50-Operator.zip"
OPERATOR_DIGEST = "2c5eb71ea88b62a63ad5d04d3d1acc092c3e4af8c46e207aacb3b582f1ac17f7"
VERIFY_DIGEST = "bb078e39150e7f7d25255ac53b82782a499df195d6f506c858c32f539f942add"
REVIEW_DIGEST = "325ba129839590d9f848d2b027b6825ebce2699b79ef4f8e11c91d4d002f0495"
SIZES = {
    "Autograde-Portal-Check.zip": 63753,
    "Autograde-Portal-Update-R10.49.50.zip": 20825143,
    "Autograde-Portal-google.zip": 10319762,
    "Autograde-Portal-standard.zip": 10305816,
    "SHA256SUMS": 620,
    "START.html": 6861,
    "index.html": 8890,
    "release.json": 1018,
}


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture(scope="module")
def issued():
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (OUT / VERIFY).exists():
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the portal delivery directory")
    for file in (OPERATOR, inventory.REFERENCE, VERIFY + "/VERIFY.html", REVIEW + "/report.json"):
        assert (OUT / file).is_file()
    return OUT


def test_manifest_excludes_other_versions_and_roles():
    data = receiving.manifest(TARGET)
    assert digest(data) == "fff53ba83ded692eca3f282624952bf9b0f887f9156ed2bead9ba88b6336337b"
    assert data != receiving.manifest() and data != receiving.manifest(receiving.LAB_RELEASE)
    assert json.loads(data) == {
        "schema": "autograde.delivery.v1",
        "production_approved": False,
        "artifacts": [dict(name=OPERATOR, audience="institution", release=TARGET,
                           size=41533247, sha256=OPERATOR_DIGEST)],
    }
    for role in ("student", "instructor"):
        with pytest.raises(ValueError):
            receiving.kit.verifier._select(data, OPERATOR, role)


@pytest.fixture
def sample(monkeypatch):
    # Small replacement members let us check the internal allowlist even if the
    # outer release digest has already stopped an incorrect ZIP at the CLI.
    files = {name: name.encode() for name in recipe.PINS}
    monkeypatch.setattr(recipe, "PINS", {name: digest(data) for name, data in files.items()})
    files["index.html"] = recipe.landing()
    files["SHA256SUMS"] = "".join(f"{digest(b)}  {n}\n" for n, b in sorted(files.items())).encode()
    assert files.keys() == SIZES.keys()
    return files


def encode(files, prefix=recipe.FOLDER):
    archive = BytesIO()
    with ZipFile(archive, "w") as bundle:
        for name, data in files:
            bundle.writestr(prefix + "/" + name, data)
    return archive.getvalue()


@pytest.mark.parametrize("member", sorted(SIZES))
def test_missing_and_corrupt_individual_members_are_rejected(sample, member):
    expected = {n: digest(b) for n, b in sample.items()}
    assert receiving.check_ux_operator(encode(sample.items())) == expected
    body = sample.pop(member)
    with pytest.raises(ValueError, match="8개"):
        receiving.check_ux_operator(encode(sample.items()))
    sample[member] = bytes([body[0] ^ 1]) + body[1:]
    with pytest.raises(ValueError, match="파일을 확인"):
        receiving.check_ux_operator(encode(sample.items()))


def test_extra_names_previous_prefix_duplicates_and_previous_proxy_are_rejected(sample):
    for name in (receiving.LAB_PROXY, "extra.txt", "../other.txt"):
        with pytest.raises(ValueError, match="8개"):
            receiving.check_ux_operator(encode([*sample.items(), (name, b"other")]))
    with pytest.raises(ValueError, match="8개"):
        receiving.check_ux_operator(encode(sample.items(), prefix="Autograde-Portal-R10.49.49"))
    del sample["release.json"]
    with pytest.warns(UserWarning, match="Duplicate name"):
        duplicate = encode([*sample.items(), ("START.html", sample["START.html"])])
    with pytest.raises(ValueError, match="8개"):
        receiving.check_ux_operator(duplicate)


def test_issued_eight_file_payload_and_report_match_exact_bytes(issued):
    raw = (issued / OPERATOR).read_bytes()
    assert len(raw) == 41533247 and digest(raw) == OPERATOR_DIGEST
    pins = receiving.check_ux_operator(raw)
    with pytest.raises(ValueError):
        receiving.check_lab_operator(raw)
    report = json.loads((issued / REVIEW / "report.json").read_bytes())
    assert pins == report["operator_files"]
    assert pins["SHA256SUMS"] == report["sha256sums"] and pins[recipe.UPDATE] == report["update_sha256"]
    with ZipFile(BytesIO(raw)) as archive:
        names = sorted(recipe.FOLDER + "/" + name for name in SIZES)
        assert sorted(archive.namelist()) == names
        for name, size in SIZES.items():
            data = archive.read(recipe.FOLDER + "/" + name)
            assert len(data) == size and digest(data) == pins[name]
    assert report["release"] == TARGET and report["inputs"][OPERATOR] == OPERATOR_DIGEST
    assert not any(report[flag] for flag in inventory.FLAGS)
    assert report["counts"]["rows"] == 254 and report["counts"]["issues"] == 38
    sbom = json.loads((issued / REVIEW / "software.cdx.json").read_bytes())
    assert sbom["metadata"]["component"]["version"] == TARGET
    assert sbom["compositions"] == [{"aggregate": "incomplete"}]
    notices = {n for row in report["components"] for n in row["notices"]}
    assert len(notices) == report["counts"]["originals"] == 189
    for path in notices:
        assert path == f"notices/{digest((issued / REVIEW / path).read_bytes())}.txt"


@pytest.mark.parametrize("directory,builder,expected", [
    (VERIFY, receiving, VERIFY_DIGEST), (REVIEW, inventory, REVIEW_DIGEST),
])
def test_cli_checks_prepared_archives_without_publishing_anything(issued, directory, builder, expected):
    folder = issued / directory
    name = directory + ".zip"
    assert digest((folder / name).read_bytes()) == expected
    args = [sys.executable, "-ISB", builder.__file__]
    if builder is receiving:
        args.append("prepare")
    args += ["--check", "--target", TARGET, "--folder", str(issued), "--output", str(folder)]
    result = subprocess.run(args, capture_output=True, timeout=60, check=True)
    record = json.loads(result.stdout)
    assert record["release"] == TARGET and record["signed"] is record["production_approved"] is False
    assert (record["verifiers"][name] if builder is receiving else record["archive_sha256"]) == expected
    with ZipFile(folder / name) as archive:
        assert OPERATOR not in archive.namelist()
        assert not any(path.endswith((".pub", ".sig")) for path in archive.namelist())
        assert "--target " + TARGET in archive.read("README.md").decode()


@pytest.mark.parametrize("builder", [receiving, inventory])
@pytest.mark.parametrize("option", ["--target", "--folder", "--output"])
def test_cli_refuses_repeated_release_and_directory_selection(tmp_path, builder, option):
    work = tmp_path.resolve()
    args = [sys.executable, "-ISB", builder.__file__]
    if builder is receiving:
        args.append("prepare")
    args += ["--target", receiving.LAB_RELEASE, "--folder", str(work), "--output", str(work / "new"),
             option, TARGET if option == "--target" else str(work / "other")]
    result = subprocess.run(args, capture_output=True, timeout=15)
    assert result.returncode == 2 and not result.stdout
    assert "각 항목을 한 번만 입력하세요." in result.stderr.decode()
    assert not list(work.iterdir())


def test_cli_manifest_authentication_and_operator_content_with_ephemeral_key(issued):
    if not Path("/usr/bin/ssh-keygen").is_file():
        pytest.skip("Requires local OpenSSH on a packaging host")
    check = run_path(str(receiving.ROOT / "tests/isolated/check_portal_ux_receiving.py"))
    with check["cases"](issued) as (temp, key, samples):
        assert len(samples) == 10 and not (temp / "test").exists()
        check["terminal"](issued, temp, key, samples)
    assert not temp.exists()
