"""Miniature paired media. No server, package installation or extracted files."""
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import check_ide_supply_delta as tool


def archive(members):
    raw = BytesIO()
    with ZipFile(raw, "w") as bundle:
        for key, data in members.items():
            bundle.writestr(key, data)
    return raw.getvalue()


def profile(root, spec, edition, cpu, program, *, dependency=b"external", wrong=False):
    bundle = {"npm/test.tgz": dependency, "wheels/test.whl": b"wheel"}
    packages = archive(bundle)
    manifest = dict(release=spec.VERSION, edition=edition, target=cpu, production_approved=False,
                    wheel_sha256=spec.WHEEL, files={"packages.zip": {"size": len(packages),
                                                                  "sha256": tool.digest(packages)}},
                    packages=[dict(member=key, size=len(value), sha256=tool.digest(value),
                                   kind="wheel" if key.startswith("wheels/") else "npm")
                              for key, value in bundle.items()])
    inner = archive({"manifest.json": json.dumps(manifest), "packages.zip": packages,
                     "server.tar.gz": b"other" if wrong else program})
    compact = f"Autograde-Compact-{edition}-{cpu}.zip"
    outer = archive({compact: inner, "Autograde-Setup.pyz": b"setup", "Autograde-Operate.pyz": b"operate"})
    folder = "Autograde-Server-" + spec.VERSION
    name = f"{folder}-{edition}-{cpu}.zip"
    (root / folder).mkdir(exist_ok=True)
    (root / folder / name).write_bytes(outer)
    spec.DELIVERIES[name] = tool.digest(outer)
    return compact, tool.digest(inner)


def make(root, assets, number, *, change=False, wrong=False):
    version = f"R10.49.{number}"
    update = f"Autograde-Portal-Update-{version}.zip"
    programs = {edition: f"{version}-{edition}".encode() for edition in tool.EDITIONS}
    payload = archive({f"server/{ed}.tar.gz": data for ed, data in programs.items()})
    (root / Path(update).stem).mkdir()
    (root / Path(update).stem / update).write_bytes(payload)
    spec = SimpleNamespace(VERSION=version, UPDATE=update, DELIVERIES={update: tool.digest(payload)},
                           ARCHIVES={ed: tool.digest(data) for ed, data in programs.items()},
                           SETUP_PIN=tool.digest(b"setup"), OPERATIONS_PIN=tool.digest(b"operate"),
                           WHEEL=tool.digest(version.encode()))
    pins = {"START.html": tool.digest(b"index")}
    for edition, program in programs.items():
        for target in tool.TARGETS:
            selected = edition == "standard" and target == "ubuntu-arm64"
            item, pin = profile(root, spec, edition, target, program, wrong=wrong and selected,
                                dependency=b"new" if change and selected else b"external")
            pins[item] = pin
    listing = tool.own.sums(pins)
    (assets / f"compact{number}").mkdir()
    (assets / f"compact{number}" / "SHA256SUMS").write_bytes(listing)
    spec.SUMS_PIN = tool.digest(listing)
    return spec


@pytest.fixture
def media(tmp_path, monkeypatch):
    base = tmp_path.resolve() / "do-not-print-this-location"
    root, assets = base / "media", base / "assets"
    root.mkdir(parents=True)
    intake = "dependencies60/handoff/intake.csv"
    (assets / intake).parent.mkdir(parents=True)
    (assets / intake).write_bytes((tool.ASSETS / intake).read_bytes())
    monkeypatch.setattr(tool, "ASSETS", assets)

    def wheel(program, spec, edition):
        # Only the program parser is stubbed. Both media matrices, ZIPs,
        # content pins, profile comparisons and the intake are real.
        assert program == f"{spec.VERSION}-{edition}".encode()
        members = {"autograde/active.py": spec.WHEEL, tool.own.INFO + "RECORD": spec.WHEEL}
        if spec.VERSION.endswith(".61"):
            members["autograde/new.py"] = "digest"
        return members, {"locks": "same"}, {"web.ts": spec.WHEEL}

    monkeypatch.setattr(tool, "_program", wheel)

    def stage(**options):
        previous = make(root, assets, 60)
        current = make(root, assets, 61, **options)
        current.previous = previous
        monkeypatch.setattr(tool, "current", current)
        return root

    return stage


def test_all_pairs_are_verified_without_inheriting_prior_decisions(media):
    root = media()
    result = tool.collect(root)
    assert result["verified_artifacts"] == 14
    assert result["external_inputs_identical"]
    assert len(result["current"]["packages"]) == len(result["previous"]["packages"]) == 6
    assert result["wheel_payload"] == dict(changed=["autograde/active.py"], added=["autograde/new.py"], removed=[])
    assert result["wheel_metadata"]["changed"] == [tool.own.INFO + "RECORD"]
    assert result["non_wheel_source"]["standard"]["changed"] == ["web.ts"]
    assert result["current_review_required"] and result["current_review_count"] is None
    assert result["previous_initial_missing"] == 43 and result["review_decisions_inherited"] == 0
    assert not any(result[k] for k in ("production_approved", "license_review_complete", "signed",
                                       "redistribution_approved", "full_sbom"))
    assert "do-not-print-this-location" not in json.dumps(result)


@pytest.mark.parametrize("number", [60, 61])
@pytest.mark.parametrize("index", range(7))
def test_each_input_is_required_and_checked(media, number, index):
    root = media()
    files = sorted(root.glob(f"*R10.49.{number}/*.zip"))
    files[index].write_bytes(b"damaged")
    with pytest.raises(ValueError):
        tool.collect(root)


def test_installer_with_wrong_server_is_rejected_even_with_matching_zip_hash(media):
    with pytest.raises(ValueError, match="설치본과 갱신본"):
        tool.collect(media(wrong=True))


def test_single_profile_change_cannot_be_hidden_by_other_profiles(media):
    result = tool.collect(media(change=True))
    assert not result["external_inputs_identical"]
    assert result["changed_package_profiles"]["changed"] == ["standard/ubuntu-arm64"]


def test_index_and_historical_intake_are_independently_pinned(media):
    root = media()
    for asset in ("compact61/SHA256SUMS", "compact60/SHA256SUMS", "dependencies60/handoff/intake.csv"):
        path = tool.ASSETS / asset
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        with pytest.raises(ValueError):
            tool.collect(root)
        path.write_bytes(original)


def test_source_changed_while_other_inputs_are_inspected(media, monkeypatch):
    root = media()
    earlier = next(root.glob("*R10.49.60/*.zip"))
    pinned = tool._pinned

    def change(path, *args):
        value = pinned(path, *args)
        if path.suffix == ".csv":
            earlier.unlink()
            earlier.write_bytes(b"now changed")
        return value

    monkeypatch.setattr(tool, "_pinned", change)
    with pytest.raises(ValueError, match="검사 도중"):
        tool.collect(root)


def test_cli_keeps_originals_and_never_outputs_local_paths(media, capsys):
    root = media()
    original = {p: p.read_bytes() for p in root.glob("*/*.zip")}
    output = root.parent / "report.json"
    tool.main(["--media", str(root), "--output", str(output)])
    tool.main(["--media", str(root)])
    report = capsys.readouterr().out
    assert report == output.read_text() and "do-not-print-this-location" not in report
    alias = root.parent / "alias"
    alias.symlink_to(root, target_is_directory=True)
    for path in (output, root / "new.json", alias / "alias.json"):
        with pytest.raises(SystemExit) as failure:
            tool.main(["--media", str(root), "--output", str(path)])
        assert failure.value.code == 1
    assert output.read_text() == report and not list(root.glob("*.json"))
    assert original == {p: p.read_bytes() for p in root.glob("*/*.zip")}
    next(iter(original)).unlink()
    with pytest.raises(SystemExit):
        tool.main(["--media", str(root)])
    logged = capsys.readouterr()
    assert not logged.out and logged.err and "do-not-print-this-location" not in logged.err
