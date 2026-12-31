"""A delivery, its inventory and its evidence must belong to one selected release."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_institution_lineage as builder
    from scripts import institution_evidence_pins as pins
    from scripts import institution_evidence_view as view
finally:
    sys.path.pop(0)


def _review(path, monkeypatch, version, report):
    body = json.dumps(report).encode()
    manifest = (builder.digest(body) + "  report.json\n").encode()
    (path / "report.json").write_bytes(body)
    (path / "SHA256SUMS").write_bytes(manifest)
    monkeypatch.setitem(pins.MANIFESTS, version, builder.digest(manifest))
    monkeypatch.setitem(pins.REPORTS, version, builder.digest(body))


def test_independent_input_pins():
    for get in (pins.manifest_pin, pins.report_pin):
        assert len(set(map(get, pins.RELEASES))) == len(pins.RELEASES)
        for bad in ("R10.49.15", "../R10.49.17", "R10.49.17rc", ""):
            with pytest.raises(ValueError):
                get(bad)
    with pytest.raises(ValueError):
        view.page([], {}, release="<script>")


@pytest.mark.parametrize("release,other", [(pins.DEFAULT, pins.GUIDED), (pins.GUIDED, pins.DEFAULT)])
def test_release_must_match_each_independent_source(tmp_path, monkeypatch, release, other):
    report = dict(release=release, sha256sums=builder.delivery.manifest_pin(release))
    _review(tmp_path, monkeypatch, release, report)
    assert builder.read_base(tmp_path, release=release)[0] == report
    if release == pins.DEFAULT:
        assert builder.read_base(tmp_path)[0] == report
    else:
        with pytest.raises(ValueError, match="SHA256SUMS"):
            builder.read_base(tmp_path)
    with pytest.raises(ValueError, match="SHA256SUMS"):
        builder.read_base(tmp_path, release=other)
    with pytest.raises(ValueError, match="검수한"):
        monkeypatch.setitem(pins.REPORTS, release, pins.report_pin(other))
        builder.read_base(tmp_path, release=release)
    for bad in (dict(report, release=other), dict(report, sha256sums=builder.delivery.manifest_pin(other))):
        _review(tmp_path, monkeypatch, release, bad)
        with pytest.raises(ValueError, match="전달본"):
            builder.read_base(tmp_path, release=release)


@pytest.mark.parametrize("collector", [builder.node, builder.wheels, builder.crypto, builder.small, builder.markers])
@pytest.mark.parametrize("release,other", [(pins.DEFAULT, pins.GUIDED), (pins.GUIDED, pins.DEFAULT)])
def test_collectors_reject_other_inventory_before_reading_inputs(tmp_path, collector, release, other, monkeypatch):
    _review(tmp_path, monkeypatch, other, dict(release=other))
    with pytest.raises(ValueError):
        collector.collect(tmp_path, tmp_path / "missing", tmp_path / "missing", release=release)
