"""Integrity and scope of the two live installation-account preflight records."""
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Uses POSIX VM tooling", allow_module_level=True)

before = sys.path[:]
try:
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "tests/isolated/classroom_vm")]
    import check_first_class_bus as probe
finally:
    sys.path[:] = before


PIN = "d" * 64


def example(bus):
    names = ("os cpu account python system_bus machine_id git nginx openssl node npm docker "
             "port_18080 port_18081 port_18082 space temporary")
    rows = [dict(id=name, status="pass", action="") for name in names.split()]
    if not bus:
        rows[4].update(status="blocked", action="D-Bus")
    return dict(initial=["machine_id"] if bus else ["machine_id", "system_bus"],
                socket=bus, probe=PIN, code=int(not bus), report=dict(
        ok=bus, release=probe.kit.FIRST_CLASS, arch="amd64", edition=None, production_approved=False,
        archive_matched=False, publisher_verified=False, grading_verified=False, checks=rows))


@pytest.mark.parametrize("bus", [False, True])
def test_branch(bus):
    item = example(bus)
    item["report"]["checks"][-1].update(status="warning", action="disk")
    assert probe.validate(item, PIN, bus) == dict(
        system_bus=bus, status="pass" if bus else "blocked", account="pass",
        blocked_before_fix=item["initial"], machine_id="pass",
        exit=int(not bus), checks=17, warnings=["temporary"])


@pytest.mark.parametrize("bus", [False, True])
@pytest.mark.parametrize("change", [
    lambda x: x.update(socket=not x["socket"]),
    lambda x: x.update(initial=[]),
    lambda x: x["report"]["checks"][5].update(status="blocked"),
    lambda x: x.update(probe="x" * 64),
    lambda x: x.update(code=not x["socket"]),
    lambda x: x.update(code=int(x["socket"])),
    lambda x: x["report"].update(ok=not x["socket"]),
    lambda x: x["report"].update(arch="arm64"),
    lambda x: x["report"].update(edition="standard"),
    lambda x: x["report"].update(release="previous"),
    lambda x: x["report"].update(archive_matched=True),
    lambda x: x["report"].update(publisher_verified=True),
    lambda x: x["report"].update(grading_verified=True),
    lambda x: x["report"].update(production_approved=True),
    lambda x: x["report"]["checks"].pop(4),
    lambda x: x["report"]["checks"].append(x["report"]["checks"][4]),
    lambda x: x["report"]["checks"][4].update(status="warning"),
    lambda x: x["report"]["checks"][2].update(status="blocked"),
    lambda x: x["report"]["checks"][2].update(action="sudo"),
    lambda x: x["report"]["checks"][-1].update(status="blocked"),
])
def test_invalid_evidence_is_rejected(bus, change):
    item = example(bus)
    change(item)
    with pytest.raises(ValueError):
        probe.validate(item, PIN, bus)


@pytest.mark.parametrize("corrupt", ["summary", "verified", "swapped", "small", "extra", "kit", "pin", "none"])
def test_success_is_checked_before_reuse(tmp_path, corrupt):
    outputs = tmp_path.resolve()
    encode = probe.x86.move.encode
    cases = [probe.validate(example(bus), PIN, bus) for bus in (False, True)]
    if corrupt == "swapped":
        cases.reverse()
    data = dict(passed=True, production_approved=False, cases=cases, architecture="amd64", kit="a"*64,
                probe_sha256=PIN, temporary_file_bytes=1 if corrupt == "small" else 114760406)
    if corrupt == "extra":
        (outputs / "unrelated").touch()
    (outputs / "verified.json").write_bytes(encode({} if corrupt == "verified" else data))
    (outputs / "summary.json").write_bytes(encode(dict(data, scratch_removed=corrupt != "summary")))
    if corrupt == "none":
        probe.replay(outputs, PIN, "a"*64)
    else:
        with pytest.raises((ValueError, KeyError)):
            probe.replay(outputs, "b"*64 if corrupt == "pin" else PIN, "b"*64 if corrupt == "kit" else "a"*64)
