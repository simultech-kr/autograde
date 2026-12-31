"""Check the supplier, independent intake binary and host version policy."""
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("POSIX handout", allow_module_level=True)

from scripts import build_prebuilt_intake as publisher
from test_prebuilt_intake import STANDARD, GOOGLE, issue as fake_order


@pytest.fixture(scope="module")
def media():
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Requires the original operator, prebuilt and audit kits")
    return Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)


@pytest.mark.parametrize("name", ["START.html", "Autograde-Web.pyz", "extra", "symlink", "hardlink"])
def test_local_web_relabelling_does_not_change_accepted_pins(tmp_path, name):
    home = tmp_path.resolve() / "review"
    home.mkdir()
    files = {"START.html": b"guide", "Autograde-Web.pyz": b"app"}
    sums = publisher.classroom.shared._sums({k: publisher.digest(data) for k, data in files.items()})
    files["SHA256SUMS"] = sums
    for key, data in files.items():
        (home / key).write_bytes(data)
    args = home, files.keys(), publisher.digest(sums)
    assert publisher.read_group(*args) == files
    if name in ("symlink", "hardlink"):
        path = home / "START.html"
        external = path.rename(home.parent / "source")
        (path.symlink_to if name == "symlink" else path.hardlink_to)(external)
    else:
        (home / name).write_bytes(b"replaced")
        (home / "SHA256SUMS").write_bytes(publisher.classroom.shared._sums({
            key: publisher.digest((home / key).read_bytes()) for key in files if key != "SHA256SUMS"}))
    with pytest.raises(ValueError):
        publisher.read_group(*args)


@pytest.mark.parametrize("defect", ["wrong_signer", "one_zip", "output_exists", "media", "changed_desk", "damaged"])
def test_issuer_protects_existing_and_incomplete_work(tmp_path, monkeypatch, defect):
    root = tmp_path.resolve()
    media, desk, out = root / "source", root / "tools", root / "order"
    media.mkdir()
    desk.mkdir()
    order = fake_order(root)
    files = {"delivery.json": order.raw}
    (desk / "delivery.json").write_bytes(order.raw)
    monkeypatch.setattr(publisher, "handout", lambda _: (files, order.profiles))
    key = order.fingerprint
    if defect == "wrong_signer":
        key = "SHA256:" + "a" * 43
    elif defect == "media":
        out = media / "order"
    elif defect == "output_exists":
        out.mkdir()
    elif defect == "changed_desk":
        (desk / "delivery.json").write_bytes(b"changed")
    baseline = set(root.rglob("*"))

    def first(media, edition, arch, stream, *, release):
        assert defect in ("one_zip", "damaged")
        entry = publisher.intake.rows(order.raw, STANDARD)[0]
        stream.write((order.delivery / entry["name"]).read_bytes())
        return entry

    def fail_web(*args):
        if defect == "one_zip":
            raise OSError("out of space")
        return publisher.intake.rows(order.raw, STANDARD)[1]

    monkeypatch.setattr(publisher.classroom, "assemble", first)
    monkeypatch.setattr(publisher, "payload", lambda *args: {})
    monkeypatch.setattr(publisher, "pack_tools", fail_web)
    with pytest.raises((OSError, ValueError)):
        publisher.issue(media, desk, STANDARD, signature=order.delivery / "delivery.json.sig",
                        public_key=order.delivery / "publisher.pub", fingerprint=key, output=out)
    assert set(root.rglob("*")) == baseline


def test_real_catalog_matches_previous_zip_rows_without_rebuilding_servers(media, monkeypatch):
    monkeypatch.setattr(publisher.classroom, "assemble", lambda *_: pytest.fail("allocated server ZIP"))
    files, profiles = publisher.handout(media)
    assert files == publisher.handout(media)[0]
    old = json.loads((media / publisher.initial.FOLDER / "delivery.json").read_bytes())
    assert len(files) == 5 and sum(map(len, files.values())) < 128 << 10
    for choice in (STANDARD, GOOGLE):
        original, tools = publisher.intake.rows(files["delivery.json"], choice)
        assert original in old["artifacts"] and tools not in old["artifacts"]
        assert len(profiles[choice]["members"]) == 6 and len(profiles[choice]["tools"]) == 7


@pytest.mark.parametrize("fault", ["node24", "other26", "npm", "arch", "lib", "cpu", None])
def test_preflight_matches_the_actual_web_target_versions(media, fault):
    source = (media / publisher.initial.FOLDER / publisher.initial.PROBE).read_bytes()
    module = {"__name__": "test_probe"}
    exec(compile(publisher.preflight(source), "probe", "exec"), module)
    versions = {"node24": "v24.18.0", "other26": "v26.15.2", "lib": "libatomic.so.1"}

    def probe(tools, command, arg, *rest):
        if command == "node":
            if arg == "-p":
                return "arm64" if fault == "arch" else "x64"
            return versions.get(fault, "v26.15.1")
        assert command == "npm"
        return "11.22.1" if fault == "npm" else "11.21.3"

    names = ("node", "npm", "git", "openssl", "nginx")
    module.update(platform=SimpleNamespace(machine=lambda: "aarch64" if fault == "cpu" else "x86_64"),
                  os=SimpleNamespace(getuid=lambda: 1000, geteuid=lambda: 1000, getenv=lambda *_: None),
                  _tools=lambda *_: dict.fromkeys(names), _probe=probe, _occupied=lambda: set(),
                  _space=lambda *_: "", _docker=lambda *_: "", _system_bus=lambda: "", _machine_id=lambda: "",
                  _ubuntu=lambda: True, _python=lambda: True)
    report = module["check"]()
    assert report["ok"] is (fault is None) and not report["production_approved"]
    blocked = {row["id"]: row["action"] for row in report["checks"] if row["status"] == "blocked"}
    if fault:
        which = {"arch": "node_cpu", "cpu": "cpu", "npm": "npm"}.get(fault, "node")
        what = {"lib": "libatomic1", "cpu": "AMD64", "arch": "x64", "npm": "11.21.3"}.get(fault, "26.15.1")
        assert what in blocked[which]


def test_delivered_cli_rejects_nested_output_bad_arguments_and_private_path_echo(media, tmp_path):
    folder = tmp_path.resolve() / "tools"
    publisher.publish(media, folder, verify=False)
    assert publisher.publish(media, folder, verify=True)["orders_created"] == 0
    with pytest.raises(ValueError):
        publisher.publish(media, folder, verify=False)
    private = str(folder / "personal-123")
    for args, status in ((["--delivery", private, "--expect", STANDARD, "--fingerprint", "x"], 1),
                         (["--delivery", private, "--expect", "personal-123", "--fingerprint", "x"], 2),
                         (["--delivery", private, "--expect", STANDARD, "--expect", GOOGLE, "--fingerprint", "x"], 2)):
        proc = subprocess.run([sys.executable, "-ISB", folder / publisher.NAME, "check", *args, "--json"],
                              capture_output=True, timeout=30)
        assert proc.returncode == status and b"personal-123" not in proc.stderr + proc.stdout
        if status == 1:
            assert json.loads(proc.stdout)["stage"] == "location"
