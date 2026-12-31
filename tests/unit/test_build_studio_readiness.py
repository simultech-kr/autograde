"""The .25 classroom kit must reproduce from source or the exact issued .24 archive."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_classroom_readiness as old, build_studio_readiness as kit
    from scripts.prepare_python_readiness_update import BULK_MANIFESTS, COHORT_MANIFESTS
finally:
    sys.path.pop(0)


def test_same_archive_from_both_inputs_and_same_rehearsal_engine(tmp_path):
    previous = tmp_path.resolve() / old.NAME
    folder = previous.parent / "studio"
    assert old.build(previous) == kit.BASE_PIN
    assert kit.build(folder) == kit.build(folder, base=previous, check=True) == kit.KIT_PIN
    with ZipFile(previous) as prior, ZipFile(folder / kit.NAME) as current:
        assert sorted(current.namelist()) == sorted(prior.namelist())
        assert current.read(kit.ENGINE) == prior.read(kit.ENGINE)
        for line in current.read("SHA256SUMS").decode().splitlines():
            pin, name = line.split("  ")
            assert sha256(current.read(name)).hexdigest() == pin
            assert (folder / name).read_bytes() == current.read(name)
    assert old.build(previous, check=True) == kit.BASE_PIN


def test_cli_and_offline_report_are_bound_to_both_studio_editions_only(tmp_path, capsys):
    folder = tmp_path.resolve() / "studio"
    kit.build(folder)
    cli = runpy.run_path(str(folder / kit.PROBE))
    assert cli["MANIFESTS"] == set(BULK_MANIFESTS)
    assert cli["MANIFESTS"].isdisjoint(COHORT_MANIFESTS)
    with pytest.raises(SystemExit) as exc:
        cli["main"](["--help"])
    assert exc.value.code == 0 and "R10.49.25" in capsys.readouterr().out
    for name in (kit.PROBE, "START.html", "README.md"):
        text = (folder / name).read_text(encoding="utf-8")
        assert "R10.49.25" in text and "R10.49.24" not in text
    html = (folder / "START.html").read_text(encoding="utf-8")
    source, = re.findall(r"^const cfg=(.*);$", html, re.M)
    cfg = json.loads(source)
    assert cfg["schema"] == cfg["preview"]["schema"] == cli["SCHEMA"] == kit.SCHEMA.decode()
    assert cfg["schema"] != "autograde.classroom-readiness.v1"
    assert not cfg["preview"]["ok"] and len(cfg["preview"]["checks"]) == 22
    for tag in ("script", "style"):
        payload, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        key = b64encode(sha256(payload.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{key}'" in html


def test_unknown_input_rejected_before_parsing_or_writing(tmp_path, monkeypatch):
    previous = tmp_path.resolve() / old.NAME
    previous.write_bytes(b"unknown release")
    folder = previous.parent / "studio"
    monkeypatch.setattr(kit, "ZipFile", lambda *_: pytest.fail("unreviewed archive opened"))
    with pytest.raises(ValueError, match="R10.49.24"):
        kit.build(folder, base=previous)
    assert not folder.exists()


@pytest.mark.parametrize("target", [kit.ENGINE, "README.md"])
def test_drift_prevents_any_publication(target, tmp_path, monkeypatch):
    templates = kit._templates(None)
    templates[target] += b"changed"
    monkeypatch.setattr(kit, "_templates", lambda _: templates)
    folder = tmp_path.resolve() / "studio"
    with pytest.raises(ValueError, match="Autograde-Rehearse|R10.49.25"):
        kit.build(folder)
    assert not folder.exists()


def test_check_rejects_foreign_or_changed_files_without_overwriting(tmp_path):
    folder = tmp_path.resolve() / "studio"
    kit.build(folder)
    extra = folder / "report.json"
    extra.write_bytes(b"{}")
    with pytest.raises(ValueError, match="파일 구성"):
        kit.build(folder, check=True)
    extra.unlink()
    probe = folder / kit.PROBE
    probe.write_bytes(b"modified")
    with pytest.raises(FileExistsError):
        kit.build(folder)
    with pytest.raises(ValueError, match=kit.PROBE):
        kit.build(folder, check=True)
    assert probe.read_bytes() == b"modified"
