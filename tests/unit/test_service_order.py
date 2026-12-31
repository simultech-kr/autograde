"""Direct evaluation intakes must not change earlier tools or substitute another edition."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Institution receivers require POSIX descriptors.", allow_module_level=True)

from scripts import build_service_order as order, build_deadlines_order as old
from scripts.portal_update import attachment_release
from test_portal_inspect_media import _snapshot_install, PRIVATE
from test_gradebook_site import _snapshot, _replace


@pytest.fixture(scope="module")
def media():
    location = os.getenv("AUTOGRADE_SOURCE_TEST_KITS") or os.getenv("AUTOGRADE_ASSISTED_MEDIA")
    folder = (Path(location) if location else order.ROOT.parent / "output").resolve()
    if not location and not (folder / order.original.FOLDER).is_dir():
        pytest.skip("Supply the two reviewed installers and portal intake.")
    return folder


@pytest.fixture(scope="module")
def receiver(media):
    tools = order.handout(media)
    assert order.digest(tools[order.TOOL]) == "97ee20c875076308a5444a001829745c3dc54be82fb9bcb20f94d1407c545656"
    with TemporaryDirectory(prefix="ag-order-tools-") as tmp:
        tool = Path(tmp).resolve() / order.TOOL
        tool.write_bytes(tools[order.TOOL])
        yield tool


def test_two_manifests_bind_new_release_only(media, receiver):
    assert order.intake is order.offline.intake is order.original.intake
    assert order.intake.RELEASE == "81c570880dc0" and old.intake.RELEASE == "3d1ca87cd4ba"
    assert order.intake.COUNTS == {"standard": 505, "google": 506} and old.intake.COUNTS["standard"] == 503
    with ZipFile(receiver) as app:
        assert len(set(app.namelist())) == len(app.namelist())
        assert not any(k.endswith((".sig", ".pub", ".key", ".zip", ".whl", ".tgz")) for k in app.namelist())
        assert old.intake.RELEASE.encode() not in app.read("_policy.py")
    base = (media / order.original.FOLDER / "delivery.json").read_bytes()
    for func, raw in ((old.catalog, base), (order.catalog, base + b" ")):
        with pytest.raises(ValueError):
            func(raw)
    catalog = order.catalog(base)
    assert order.digest(catalog) == order.CATALOG
    rows = {r["name"]: r for r in json.loads(catalog)["artifacts"]}
    assert len(rows) == 13 and rows["delivery.json"]["sha256"] == order.original.CATALOG
    for row in order.profiles().values():
        args = row["edition"], row["target"]
        package, page = order.offline.names(*args)
        assert (rows[package]["sha256"], rows[package]["size"]) == (row["sha256"], row["bytes"])
        assert order.digest(order.guide(*args)) == rows[page]["sha256"]


@pytest.mark.parametrize("edition", ["google", "standard"])
@pytest.mark.parametrize("target", order.offline.TARGETS)
def test_one_kit_visible_per_machine(edition, target):
    page = order.guide(edition, target).decode()
    assert old.intake.RELEASE not in page and order.prior.intake.RELEASE not in page
    assert page.count("<select ") == page.count(" disabled><option ") == 2
    assert f"--release 81c570880dc0 --expect {edition}</pre>" in page
    body, = re.findall(r"<script>(.*?)</script>", page, re.S)
    assert "script-src 'sha256-" + b64encode(sha256(body.encode()).digest()).decode() + "'" in page
    record, = re.findall(r"^const records = (.+);$", body, re.M)
    key = edition + "-" + target
    expected = order.profiles()[key]
    assert json.loads(record) == {key: [expected["sha256"], expected["bytes"]]}


@pytest.mark.parametrize("edition", ["google", "standard"])
def test_new_install_diagnostics_cannot_modify_or_resume(receiver, edition):
    with TemporaryDirectory(prefix="ag-", dir=Path("/tmp").resolve()) as folder:
        home = Path(folder)
        source, room, profile, record = _snapshot_install(home, attachment_release, edition)

        def inspect(code, selection=edition, version=order.intake.RELEASE):
            before = _snapshot(home)
            args = [sys.executable, "-ISB", receiver, "inspect", "--source", source,
                    "--profile", profile, "--release", version, "--expect", selection, "--json"]
            result = subprocess.run(args, capture_output=True, cwd=home, timeout=15)
            assert before == _snapshot(home)
            assert all(x not in result.stdout + result.stderr for x in (PRIVATE, os.fsencode(home)))
            if code is None:
                assert result.returncode == 2 and not result.stdout
                return
            data = json.loads(result.stdout)
            assert data["code"] == code and data["release"] == version and data["edition"] == selection
            assert result.returncode == int(code != "check_prerequisites") and not result.stderr
            assert not any(data[k] for k in ("modified", "started", "production_approved"))

        inspect("check_prerequisites")
        inspect(None, version=old.intake.RELEASE)
        inspect("record_mismatch", selection="standard" if edition == "google" else "google")
        for tree, reason in ((source, "source"), (room / "source", "snapshot")):
            with _replace(tree / "src/autograde/student_deadlines.py", PRIVATE):
                inspect(reason)
        for status, expected in (("restore-pending", "restore"), ("installed", "installed")):
            with _replace(room / "installation.json", json.dumps(dict(record, status=status)).encode()):
                inspect(expected)
        (room / "data/gradebook").write_bytes(PRIVATE)
        inspect("data")
        (room / "run/upgrade.json").write_text("{}")
        inspect("upgrade")


@pytest.mark.parametrize("flag", ["DEPLOY", "INSPECTOR"])
def test_changed_inspector_inputs_are_refused(monkeypatch, flag):
    monkeypatch.setattr(order, flag, "0" * 64)
    with pytest.raises(ValueError):
        order._with_inspection({"__main__.py": b""})
