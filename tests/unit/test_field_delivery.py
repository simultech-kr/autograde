"""The current field test must remain separate from the older release and its saved receipts."""
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX file identity tests", allow_module_level=True)

from test_field_report import fixture
from scripts import build_field_check as build
from scripts.portal_update import login_release

saved = sys.path[:]
try:
    qa = Path(__file__).resolve().parents[1] / "isolated"
    sys.path[:0] = [str(qa / "classroom_vm"), str(qa)]
    import operator_arm64
    import check_field_trial as field
    import check_field_amd64 as x86
finally:
    sys.path[:] = saved


def test_checker_uses_the_current_installers_and_leaves_earlier_checks_alone():
    old = operator_arm64.CHECKER_PIN, operator_arm64.PINS.copy(), operator_arm64.rehearsal_report
    client = field.protocol()
    assert client.guest is not operator_arm64
    assert old == (operator_arm64.CHECKER_PIN, operator_arm64.PINS, operator_arm64.rehearsal_report)
    assert client.guest.CHECKER_PIN == build.PINS["arm64"] != old[0]
    assert client.guest.PINS == {ed: login_release.INSTALLERS[ed, 2] for ed in ("standard", "google")}
    assert set(build.sources()) >= set(build.app.trial.DRIVER)
    assert len(set(build.PINS.values())) == 2
    files = build.metadata()
    assert len(files["SHA256SUMS"].splitlines()) == 3
    assert f'{sha256(files["START.html"]).hexdigest()}  START.html'.encode() in files["SHA256SUMS"]
    for arch, pin in build.PINS.items():
        assert f"{pin}  {build.app.PACKAGE.format(arch)}".encode() in files["SHA256SUMS"]


@pytest.mark.parametrize("change", ("kit", "alias", "report", "verified", "name", "scope", "data"))
def test_host_requires_two_distinct_reports_and_paired_records(tmp_path, monkeypatch, change):
    client = field.protocol()
    root = tmp_path.resolve()
    inputs = client.guest.arm.run.sums(client.guest._pins(build.PINS["arm64"]))
    monkeypatch.setattr(client.guest, "manifest", lambda *args: inputs)
    hashes = {}
    for ed in ("standard", "google"):
        result = fixture(ed)
        result["kit_sha256"] = build.PINS["arm64"]
        parts = client.guest.files(result)
        folder = root / ed
        folder.mkdir()
        for name, raw in parts.items():
            (folder / name).write_bytes(raw)
        hashes[ed] = {k: sha256(v).hexdigest() for k, v in parts.items()}
    host = client._receipt(inputs, hashes)
    (root / "host.json").write_bytes(client._encode(host))
    assert client.verify(root, root, root) == host
    if change == "kit":
        monkeypatch.setattr(client.guest, "manifest", lambda *args: build.PINS["amd64"].encode() + inputs[64:])
    elif change == "alias":
        (folder / "verified.json").unlink()
        (folder / "verified.json").symlink_to(root / "standard/verified.json")
    elif change == "report":
        (folder / "RESULT.html").write_text("unreviewed")
    elif change == "verified":
        (folder / "verified.json").write_bytes((root / "standard/verified.json").read_bytes())
    elif change == "name":
        (folder / "summary.json").write_bytes((root / "standard/summary.json").read_bytes())
    elif change == "scope":
        (root / "host.json").write_bytes(client._encode(dict(host, production_approved=True)))
    else:
        (folder / "summary.json").write_bytes(client._encode(dict(result, extra="unreviewed")))
    with pytest.raises(ValueError):
        client.verify(root, root, root)


@pytest.mark.parametrize("mode", ("partial", "changed", "unexpected", "production", "repeated", "alias", "physical"))
def test_amd64_build_result_must_not_be_presented_as_live_grading(tmp_path, mode):
    path = tmp_path.resolve() / "amd64.json"
    rows = {}
    for ed in build.app.PINS:
        rows[ed] = dict(edition=ed, arch="amd64", ubuntu="24.04", machine="x86_64", python="3.12.3",
                        node="v26.15.1", npm_packages=66, native_imports=True, pip_check=True, qa_packages=0,
                        routes=dict(next=True, instructor_portal=True, student_portal=True), docker_socket_denied=True,
                        google_dependencies=ed == "google", actual_google_signin=False, web_runtime_sha256="1" * 64,
                        wheel_sha256=fixture(ed)["trial"]["wheel_sha256"], checker_sha256=build.PINS["amd64"],
                        archive_sha256=build.app.PINS[ed])
    result = dict(editions=rows, input_tar_bytes={ed: 204800000 for ed in rows}, ubuntu_image=x86.BASE,
                  apt_network=True, install_network=False, node_sha256=x86.NODE["amd64"],
                  production_approved=False, real_workstations=False, grading_tested=False,
                  temporary_resources_removed=True)
    path.write_bytes(x86.encode(result))
    x86.verify(path)
    if mode == "partial":
        del rows["standard"]
    elif mode == "changed":
        rows["google"]["routes"]["next"] = 1
    elif mode == "unexpected":
        rows["standard"]["raw"] = "unreviewed"
    elif mode == "production":
        result["grading_tested"] = True
    elif mode == "physical":
        result["real_workstations"] = True
    elif mode == "alias":
        rows["standard"]["checker_sha256"] = build.PINS["arm64"]
    raw = x86.encode(result)
    if mode == "repeated":
        raw = b'{"grading_tested":false,' + raw[1:]
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        x86.verify(path)
