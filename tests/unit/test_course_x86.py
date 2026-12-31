"""Exercise the x86-64 course verifier without starting a guest or building a ZIP."""
import ast
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys

import pytest

pytest.importorskip("pwd")
previous = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_publication_lesson as arm
    import check_course_x86 as x86
finally:
    sys.path[:] = previous


@pytest.fixture
def rows():
    result = {}
    for edition in ("standard", "google"):
        name = f"Autograde-Classroom-{x86.COURSE}-{edition}-amd64.zip"
        result[edition] = dict(name=name, sha256=sha256(name.encode()).hexdigest(), size=123)
    return result


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_only_selected_edition_installs_with_its_own_grader(rows, edition):
    assert x86.lesson.base is not arm.base
    source = x86.guest(edition).decode()
    # Parse the nested HTTPS program without running any of its requests on this host.
    programs = [n.value for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.Constant) and type(n.value) is str and "class Client:" in n.value]
    client, = programs
    image, = [n for n in ast.parse(client).body if isinstance(n, ast.Assign)
              and any(getattr(t, "id", None) == "IMAGE" for t in n.targets)]
    assert ast.literal_eval(image.value) == x86.image("amd64")
    assert 'os.uname().machine == "x86_64"' in client
    assert "aarch64" not in source and "arm64" not in source
    assert f'results = {{"{edition}": check("{edition}")}}' in source
    assert f'if edition == "{edition}":\n        launcher("preflight", reject=True)' in source
    assert 'launcher("register-grader")' in source
    proof = x86.expected(rows, edition)
    assert proof["arch"] == "amd64" and proof["operator_zip"] == edition
    assert list(proof["editions"]) == [edition]
    row = proof["editions"][edition]
    assert row["grader_registered"] is True and row["image"] == x86.image("amd64")
    assert row["handout_sha256"] == rows[edition]["sha256"]
    assert arm.base.ARCH == "arm64"
    assert sha256(arm.guest(release=x86.COURSE)).hexdigest() == x86.SOURCE


def test_guest_refuses_unselected_or_changed_inputs(monkeypatch):
    with pytest.raises(ValueError):
        x86.guest("both")
    monkeypatch.setattr(x86.lesson, "guest", lambda **kwargs: b"invalid")
    with pytest.raises(ValueError):
        x86.guest("standard")


@pytest.fixture
def receipt(monkeypatch, tmp_path, rows):
    """Keep simulated raw disks in memory, never place them in the evidence directory."""
    row = rows["standard"]
    proof = x86.expected(rows, "standard")
    files = {"offline_install_guest.py": b"guest", "ubuntu_course_preflight.py": b"probe"}
    raw = x86.canonical(proof)
    disk = b"1798302231\n".ljust(1 << 20, b"\0") + raw.ljust(3 << 20, b"\0")
    lines = ["QEMU emulator version 8", "Linux 6.8.0-generic x86_64", "v24.18.0", "linux/amd64"]
    lines.extend(f"{name}: OK" for name in (row["name"], *files))
    lines += ["AG-START", "AG-READINESS ready", "AG-SETUP standard", "AG-PREFLIGHT standard",
              "AG-INSTALLED standard", "AG-GRADER standard", "AG-ADMIN standard", "AG-LESSON standard",
              "AG-REHEARSAL standard", "AG-VERIFIED standard", "AG-REPORT " + sha256(raw).hexdigest(),
              "FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine",
              "[ 150.0] reboot: Power down"]
    inputs = {"report.raw": disk, "guest.log": ("\n".join(lines) + "\n").encode()}
    monkeypatch.setattr(x86, "_read", lambda path, limit: inputs[path.name])
    return (tmp_path, "standard", row, files, proof), inputs


def test_matching_disk_and_clean_shutdown(receipt):
    args, inputs = receipt
    assert x86.collect(*args) == sha256(inputs["guest.log"]).hexdigest()


@pytest.mark.parametrize("token,replacement", [
    ("linux/amd64", "linux/arm64"), ("v24.18.0", "v26.15.1"),
    ("ubuntu_course_preflight.py: OK", ""), ("AG-READINESS ready", "AG-READINESS docker"),
    ("AG-LESSON standard", "AG-LESSON google"), ("AG-REHEARSAL standard", ""),
    ("AG-ADMIN standard", "AG-ADMIN standard\nAG-ADMIN standard"),
    ("AG-REPORT ", "AG-REPORT 0"), ("FINISHED", ""),
    ("[VM] trial result 0", "[VM] trial result 1"),
    ("\n0\n[VM] complete", "\n1\n[VM] complete"), ("[VM] stopping engine", ""),
    ("reboot: Power down", "reboot: Restarting system"),
])
def test_incomplete_or_inconsistent_transcript_rejected(receipt, token, replacement):
    args, inputs = receipt
    assert inputs["guest.log"].count(token.encode()) == 1
    inputs["guest.log"] = inputs["guest.log"].replace(token.encode(), replacement.encode())
    with pytest.raises(ValueError):
        x86.collect(*args)


def test_rehashed_wrong_grade_rejected_even_with_matching_log(receipt):
    args, inputs = receipt
    proof = args[-1]
    forged = deepcopy(proof)
    forged["editions"]["standard"]["lesson"]["latest_csv"] = 100
    old, new = map(x86.canonical, (proof, forged))
    inputs["report.raw"] = inputs["report.raw"][:1 << 20] + new.ljust(3 << 20, b"\0")
    inputs["guest.log"] = inputs["guest.log"].replace(
        sha256(old).hexdigest().encode(), sha256(new).hexdigest().encode())
    with pytest.raises(ValueError):
        x86.collect(*args)


@pytest.mark.parametrize("offset", [0, 11, (4 << 20) - 1])
def test_disk_rejects_unexpected_bytes_outside_report(receipt, offset):
    args, inputs = receipt
    raw = inputs["report.raw"]
    inputs["report.raw"] = raw[:offset] + b"X" + raw[offset + 1:]
    with pytest.raises(ValueError):
        x86.collect(*args)


def test_offline_verification_requires_matching_cleanup_and_no_scratch(tmp_path, rows, monkeypatch):
    monkeypatch.setattr(x86, "catalog", lambda media: rows)
    monkeypatch.setattr(x86.runner.profile.engine, "system", lambda *args: pytest.fail("unexpected boot"))
    proof = x86.expected(rows, "standard")
    sources = {"offline_install_guest.py": x86.guest("standard"),
               "ubuntu_course_preflight.py": (x86.ROOT / "scripts/ubuntu_course_preflight.py").read_bytes(),
               "ag-init": x86.runner.profile.engine.init_script(), "assemble": x86.runner.profile.assemble(),
               "ag-trial": x86.TRIAL}
    result = dict(passed=True, synthetic=True, production_approved=False, physical_server=False, emulated=True,
                  release=x86.COURSE, edition="standard", cpu=x86.runner.profile.CPU, vcpus=2, node="24.18.0",
                  node_sha256=x86.runner.NODE_PIN, report=proof, report_sha256=sha256(x86.canonical(proof)).hexdigest(),
                  inputs={name: sha256(raw).hexdigest() for name, raw in sources.items()}, preflight="ready",
                  temporary_bytes=x86.runner.NODE_SIZE + 10000, transcript_sha256="a" * 64)
    (tmp_path / "verified.json").write_bytes(x86.canonical(result))
    summary = tmp_path / "summary.json"
    args = (tmp_path.parent, "standard", tmp_path.resolve())
    with pytest.raises(FileNotFoundError):
        x86.execute(*args, verify=True)
    summary.write_bytes(x86.canonical(dict(result, scratch_removed=False)))
    with pytest.raises(ValueError):
        x86.execute(*args, verify=True)
    summary.write_bytes(x86.canonical(dict(result, scratch_removed=True)))
    x86.execute(*args, verify=True)
    with pytest.raises(ValueError):
        x86.execute(tmp_path.parent, "google", tmp_path.resolve(), verify=True)
    (tmp_path / "work-test").mkdir()
    with pytest.raises(ValueError):
        x86.execute(*args, verify=True)
