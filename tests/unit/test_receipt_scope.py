"""Offline scope checks. Set AUTOGRADE_SOURCE_TEST_KITS for the actual production-shaped archives."""
import json
import os
from pathlib import Path

import pytest

from scripts import check_receipt_scope as check


ASSETS = check.ROOT / "docs/testing/assets/scope77"


def _report():
    return json.loads((ASSETS / "summary.json").read_bytes())


def test_recorded_evidence_distinguishes_issued_media_and_derived_compacts():
    report = _report()
    assert report["issued"] == {**check.release.DELIVERIES, check.HELPER + ".zip": check.release.REPLACEMENT_ZIP_PIN}
    assert report["baseline"]["server_media"] == check.OLD.DELIVERIES
    assert report["baseline"]["index"] == check.INDEX_PIN
    tool = report["replacement"]
    assert tool["members"]["Autograde-Replacement.pyz"] == check.release.REPLACEMENT_PIN
    assert tool["separate_review_required"] is True
    assert {n: tool["program"][n] for n in tool["tools"]} == check.TOOLS
    pins = check.delta._index(check.release, {})
    profiles = report["reconstructed"]
    assert len(profiles) == 6
    assert {r["file"]: r["sha256"] for r in profiles.values()} == {k: v for k, v in pins.items() if k.endswith(".zip")}
    assert report["unique_packages"] == 96
    for profile, row in profiles.items():
        ed = profile.split("/")[0]
        assert row["members"]["server.tar.gz"] == check.release.ARCHIVES[ed]
        assert row["members"]["packages.zip"] == row["packages"]["sha256"]
        assert row["packages"]["counts"] == {"npm": 66, "wheel": 12 if ed == "standard" else 20}
        assert row["cases"] == sorted(k for k, v in report["cases"].items() if profile in v["targets"])
    assert all(not report[k] for k in ("signed", "production_approved", "redistribution_approved",
                                       "license_review_complete", "full_sbom", "review_decisions_inherited"))
    check._write(ASSETS, check.files(report), check=True)


def test_case_scope_and_hash_boundaries():
    report = _report()
    cases = report["cases"]
    assert len(cases) == 43
    assert report["scopes"] == dict(container=18, package=17, server=8)
    assert report["topics"] == dict(source=24, version=8, missing=6, extra=5)
    assert report["update"]["cases"] == sorted(k for k, v in cases.items() if v["archive_scope"] == "server")
    assert [k for k, v in cases.items() if v["basis"]["sha256"] != v["previous_sha256"]] == [check.ev.SERVER]
    assert cases[check.ev.SERVER]["basis"]["sha256"] == check.release.WHEEL
    assert cases[check.ev.SERVER]["previous_sha256"] == check.OLD.WHEEL
    for ed, changes in report["update"]["server_changes"].items():
        assert report["update"]["members"]["server/" + ed + ".tar.gz"] == check.release.ARCHIVES[ed]
        assert changes["wheel"]["changed"] == sorted(check.changes.SERVER | {check.delta.own.INFO + "RECORD"})
        assert set(changes["other"]["changed"]) == {"source/" + f for f in check.changes.WEB} | {
            "source/docs/operations/asgi-portal.md"}


@pytest.mark.parametrize("mutation", ["omit", "extra", "repeat", "replace", "carry", "scope", "previous"])
def test_review_cannot_inherit_a_decision_or_miss_a_row(mutation):
    key = "standard/ubuntu-amd64"
    cases = _report()["cases"]
    rows = [dict(id=k, sha256=v["previous_sha256"]) for k, v in cases.items() if key in v["targets"]]
    old = dict(profile=key, release=check.OLD.VERSION, rows=rows)
    current = dict(old, release=check.release.VERSION,
                   rows=[dict(r, sha256=cases[r["id"]]["basis"]["sha256"]) for r in rows])
    assert check._review(old, current, cases, key).keys() == {r["id"] for r in rows}
    if mutation == "omit":
        current["rows"].pop()
    if mutation == "extra":
        current["rows"].append(dict(id="unexpected"))
    if mutation == "repeat":
        current["rows"].append(current["rows"][0])
    if mutation == "replace":
        current["rows"][0]["sha256"] = "f" * 64
    if mutation == "carry":
        current["approved"] = True
    if mutation == "scope":
        current["profile"] = "google/ubuntu-amd64"
    if mutation == "previous":
        old["rows"][0]["sha256"] = "a" * 64
    with pytest.raises(ValueError):
        check._review(old, current, cases, key)


def test_refuse_unverified_input_and_preserve_existing_result(tmp_path):
    folder = tmp_path / "media"
    (folder / check.SOURCES).mkdir(parents=True)
    (folder / check.SOURCES / (check.SOURCES + ".zip")).write_bytes(b"untrusted")
    directory = tmp_path / "result"
    with pytest.raises(SystemExit) as error:
        check.main(["--media", str(folder), "--output", str(directory)])
    assert error.value.code == 1
    assert not directory.exists()
    files = check.files(_report())
    check._write(directory, files)
    (directory / "review.md").write_bytes(b"edited")
    with pytest.raises(ValueError):
        check._write(directory, files, check=True)
    with pytest.raises(FileExistsError):
        check._write(directory, files)
    assert (directory / "review.md").read_bytes() == b"edited"


def test_actual_media():
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the original product media")
    check.main(["--media", str(Path(media).resolve(strict=True)), "--output", str(ASSETS), "--check"])
