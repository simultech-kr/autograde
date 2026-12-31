"""Check the @next/env supplemental evidence without running the compiler or network."""
from base64 import b64encode
from hashlib import sha256, sha512
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import shutil
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Offline verification uses POSIX files", allow_module_level=True)

from scripts.school_evidence import env


ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("check_school_env", ROOT / "tests/isolated/check_school_env.py")
trial = module_from_spec(SPEC)
SPEC.loader.exec_module(trial)


@pytest.fixture(scope="module")
def actual():
    custom = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(custom or ROOT.parent / "output").resolve()
    catalog = root / env.review.base.FOLDER / "inventory.json"
    if not custom and not catalog.exists():
        pytest.skip("Supply the reviewed school media")
    return root, json.loads(catalog.read_bytes())


def test_original_archive_and_supplemental_notices(actual, monkeypatch):
    monkeypatch.setattr(trial, "_compile", lambda *_: pytest.fail("offline checks must not build"))
    monkeypatch.setattr(trial, "_get", lambda *_: pytest.fail("offline checks must not fetch"))
    record, texts = env.collect(*actual)
    assert record["path"] == "package/dist/index.js" and record["bytes"] == 10025
    assert len(record["profiles"]) == 6 and record["exact_rebuild"] and record["transpile_only"]
    assert record["driver_sha256"] == sha256(trial.DRIVER.encode()).hexdigest()
    assert not record["direct_notice"] and len(texts) == 2
    assert all(record[k] is False for k in ("license_review_complete", "redistribution_approved", "production_approved"))
    for item in record["libraries"]:
        assert item["declaration"] == "BSD-2-Clause"
        src, = item["sources"]
        notice, = src["notices"]
        filename = item["name"] + "-" + item["version"] + ".tgz"
        assert src["url"] == "https://registry.npmjs.org/" + item["name"] + "/-/" + filename
        assert src["sha256"] == trial.PINS[filename]
        assert notice["path"] == "package/LICENSE"
        year = b"2015" if item["name"] == "dotenv" else b"2016"
        assert texts[notice["sha256"]].startswith(b"Copyright (c) " + year + b", Scott Motte")


def test_wrong_inventory_refused_before_reading_media(tmp_path):
    with pytest.raises(ValueError, match=env.ERROR):
        env.collect(tmp_path, {"release": "prior"})


def test_one_changed_archive_prevents_verification(actual, monkeypatch):
    monkeypatch.setattr(env.review.vips_inventory, "_tarball", lambda *_: b"changed")
    with pytest.raises(ValueError, match=env.ERROR):
        env.collect(*actual)


@pytest.mark.parametrize("name", ["dotenv-16.3.1-LICENSE.txt", "dotenv-expand-10.0.0-LICENSE.txt", "rebuild.json"])
def test_changed_source_or_receipt_rejected_without_live_trial(name, tmp_path, monkeypatch):
    stored = tmp_path.resolve() / "env"
    shutil.copytree(env.PROOF, stored)
    path = stored / name
    path.write_bytes(b" " + path.read_bytes()[1:])
    monkeypatch.setattr(env, "PROOF", stored)
    monkeypatch.setattr(env, "_bundle", lambda *_: (bytes(10025), {}))
    report = json.loads((stored / "rebuild.json").read_text()) if name.endswith(".txt") else {}
    with pytest.raises(ValueError, match=env.ERROR):
        env.collect(tmp_path, {"profiles": report.get("profiles", [])})


def test_wrong_importer_version_or_sri_rejected():
    body = b"fixture"
    sri = "sha512-" + b64encode(sha512(body).digest()).decode()
    lock = ("\n  packages/next-env:\n    devDependencies:\n      dotenv:\n"
            "        specifier: 16.3.1\n        version: 16.3.1\n\n"
            f"  dotenv@16.3.1:\n    resolution: {{integrity: {sri}}}\n")
    assert trial._integrity(lock, "dotenv", "16.3.1", body) == sri
    for invalid in (lock.replace("version: 16.3.1", "version: 16.4.0"), lock + lock, lock.replace(sri, sri + "a"),
                    lock.replace("packages/next-env:", "packages/not-next-env:")):
        with pytest.raises(ValueError):
            trial._integrity(invalid, "dotenv", "16.3.1", body)


def test_offline_input_reader_rejects_wrong_pin_and_links(tmp_path):
    src = tmp_path.resolve() / "index.ts"
    src.write_bytes(b"fixture")
    pin = sha256(src.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match=trial.ERROR):
        trial._get(src.parent, "https://example.org", src.name, "f" * 64)
    alias = src.with_name("alias.ts")
    alias.symlink_to(src)
    with pytest.raises(ValueError):
        trial._get(src.parent, "https://example.org", alias.name, pin)
