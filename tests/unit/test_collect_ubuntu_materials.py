"""Offline Ubuntu collector exercises using real, synthetic wheel and npm archives."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

from test_portal_notices_npm import fixture as npm_fixture
from test_portal_notices_python import kit_bytes, wheel

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import collect_ubuntu_materials as collector
finally:
    sys.path[:] = saved

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution inspection requires POSIX")


def digest(raw):
    return sha256(raw).hexdigest()


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    lock, report, cache, blob = npm_fixture(root / "cache", [
        ("package/LICENSE", b"web notice"), ("package/pkg/LICENSE", b"nested notice")
    ])
    report.update(release="R10.35")
    report["components"].pop(0)
    wheels = root / "wheels"
    wheels.mkdir()
    pins = []
    for i in range(12):
        _, observed, pin = wheel(wheels, f"library{i}")
        pins.append(f"library{i}==1.0 --hash=sha256:{pin}\n")
        report["components"].append(observed)
    _, pip, pip_pin = wheel(wheels, "pip")
    report["components"].append(pip)
    locks = {"web/package-lock.json": lock, "release/server-requirements.txt": "".join(pins).encode()}
    kit = root / "kit.tar.gz"
    kit.write_bytes(kit_bytes(locks))
    inventory = root / "inventory.json"
    inventory.write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setattr(collector, "KIT_SHA256", digest(kit.read_bytes()))
    hashes = {k: digest(v) for k, v in locks.items()}
    monkeypatch.setattr(collector.faculty, "_material", lambda raw, inv: (hashes, []))
    monkeypatch.setattr(collector, "_architecture", lambda rows: "aarch64")
    return dict(kit=kit, inventory=inventory, wheels=wheels, npm_cache=cache,
                pip_sha256=pip_pin, output=root / "new"), blob, hashes


def test_offline_index_binds_all_text_and_inventory_bytes(sample):
    args, _, _ = sample
    result = collector.collect(**args)
    out = args["output"]
    raw = (out / "index.json").read_bytes()
    assert result == dict(components=14, files=15, index_sha256=digest(raw))
    index = json.loads(raw)
    assert set(index) == {"schema", "inventory_sha256", "components", "files"}
    assert index["schema"] == "autograde.ubuntu-materials.v1"
    assert index["inventory_sha256"] == digest(args["inventory"].read_bytes())
    assert index["files"] == {p.relative_to(out).as_posix(): digest(p.read_bytes())
                              for p in out.rglob("*.txt")}
    rows = index["components"]
    assert [r["group"] for r in rows] == ["기관 서버"] * 12 + ["설치 도구", "웹 포털"]
    assert rows[-2]["sha256"] == args["pip_sha256"]
    assert (out / rows[-2]["notices"][0]).read_bytes() == b"Original\r\npip"
    assert (out / rows[-1]["nested"][0]).read_bytes() == b"nested notice"
    assert result == collector.collect(**dict(args, output=out.with_name("second")))
    with pytest.raises(ValueError, match="new output"):
        collector.collect(**args)
    assert (out / "index.json").read_bytes() == raw


@pytest.mark.parametrize("fault", ["pin", "kit", "lock", "inventory", "npm", "link", "foreign", "missing", "role"])
def test_no_output_when_input_mismatches(sample, fault):
    args, blob, hashes = sample
    archive = next(args["wheels"].glob("library1-*.whl"))
    if fault == "pin":
        args["pip_sha256"] = "e" * 64
    elif fault == "kit":
        args["kit"].write_bytes(b"changed")
    elif fault == "lock":
        hashes["web/package-lock.json"] = "b" * 64
    elif fault == "npm":
        blob.write_bytes(b"changed")
    elif fault == "link":
        other = archive.rename(archive.with_suffix(".copy"))
        archive.symlink_to(other)
    elif fault == "foreign":
        archive.rename(archive.with_name(archive.name.replace("any", "manylinux_2_28_x86_64")))
    elif fault == "missing":
        archive.unlink()
    else:
        report = json.loads(args["inventory"].read_bytes())
        if fault == "inventory":
            report["passed"] = False
        else:
            report["components"][-1]["status"] = "present"
        args["inventory"].write_text(json.dumps(report))
    with pytest.raises((ValueError, OSError)):
        collector.collect(**args)
    assert not args["output"].exists()


@pytest.mark.parametrize(("cpu", "arch"), [("arm64", "aarch64"), ("x64", "x86_64")])
def test_platform_uses_installed_linux_packages(cpu, arch):
    rows = [dict(name=n) for n in (f"@next/swc-linux-{cpu}-gnu",
                                    f"@img/sharp-linux-{cpu}", f"@img/sharp-libvips-linux-{cpu}")]
    assert collector._architecture(rows) == arch
    with pytest.raises(ValueError):
        collector._architecture(rows[:-1])
    with pytest.raises(ValueError):
        collector._architecture(rows + [dict(name="@img/sharp-darwin-arm64")])


@pytest.mark.parametrize(("tag", "ok"), [
    ("py2.py3-none-any", True),
    ("cp312-cp312-manylinux2014_aarch64.manylinux_2_17_aarch64", True),
    ("cp311-abi3-manylinux_2_34_aarch64", True),
    ("cp313-abi3-manylinux_2_34_aarch64", False),
    ("cp311-cp311-manylinux_2_17_aarch64", False),
    ("cp312-cp312-manylinux_2_17_x86_64", False),
    ("cp312-cp312-macosx_11_0_arm64", False),
])
def test_matches_cpython_wheel(tag, ok):
    assert collector._matches_runtime(Path(f"package-1.0-{tag}.whl"), "aarch64") == ok


def test_never_write_outside_output(tmp_path):
    out = tmp_path.resolve() / "new"
    path = "notices/npm/../../outside.txt"
    with pytest.raises(ValueError):
        collector._write(out, [{"notices": [path]}], {path: b"abc"}, "a" * 64)
    assert not out.exists()
