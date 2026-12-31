"""The trial build must not confuse .38 observations with .39 capacity."""
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
from zipfile import ZipFile

import pytest

from scripts import build_performance_room as candidate
from scripts import build_publication_room as issued
from scripts.classroom_performance_policy import PERFORMANCE


@pytest.mark.parametrize("direct", [True, False])
def test_release_specific_command_isolated_from_previous_kit(tmp_path, direct):
    script = tmp_path / "check.py"
    script.write_bytes(issued.command(direct=direct, release=candidate.RELEASE))
    args = runpy.run_path(str(script))
    assert args["VERSION"] == "R10.49.39"
    assert args["BUNDLES"] == issued.room.BUNDLES
    assert args["KITS"] == candidate.KITS
    assert set(candidate.KITS.values()).isdisjoint(issued.KITS.values())
    data = script.read_text(encoding="utf-8")
    assert "autograde-test-39-" in data and "autograde-test-38-" not in data
    assert issued.VERSION not in data and candidate.VERSION in data
    page = issued.operator_page(release=candidate.RELEASE, direct_hash="a" * 64 if direct else None)
    assert candidate.VERSION.encode() in page and issued.VERSION.encode() not in page
    assert ((candidate.NAME + ".zip").encode() in page) == direct
    assert issued.VERSION.encode() in issued.operator_page()


@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
def test_guide_and_embedded_checks_bind_the_same_version(cpu):
    guide = candidate.RELEASE.guide(cpu).decode()
    assert "field-39" in guide and candidate.VERSION in guide and issued.VERSION not in guide
    assert "autograde-test-39-" in guide
    assert all(guide.count(pin) == 1 for pin in PERFORMANCE.values())
    assert all(guide.count(pin) == 1 for pin in issued.room.BUNDLES[cpu].values())
    with ZipFile(BytesIO(issued.field.preparation(39, arch=cpu))) as tool:
        for name in ("classroom.py", "__main__.py"):
            data = tool.read(name)
            assert issued.field.pack._literal(data, "SERVERS") == PERFORMANCE
            assert issued.field.pack._literal(data, "RUNNER") == issued.RUNNER
            assert not any(pin.encode() in data for pin in issued.PUBLICATION.values())
        assert candidate.VERSION.encode() in tool.read("START.html")
        assert all(pin.encode() in tool.read("START.html") for pin in PERFORMANCE.values())


def _fixture(folder, workers=4, *, target=39):
    # Synthetic input only. It is never written to the release inputs.
    pins = []
    for row in issued.load_records():
        edition, _, count = issued.field_briefing.identity(row, target=38)
        if workers != count:
            continue
        if target == 39:
            row["kit_sha256"] = PERFORMANCE[edition]
        else:
            row["started_utc"] = (datetime.fromisoformat(row["started_utc"]) - timedelta(days=1)).isoformat()
        dst = folder / edition / "report.json"
        dst.parent.mkdir(parents=True)
        raw = json.dumps(row).encode()
        dst.write_bytes(raw)
        pins.append(sha256(raw).hexdigest())
    return tuple(pins)


def test_raw_report_pair_required_for_new_series(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    pair = _fixture(folder)
    before = candidate.measurement_page([]).decode()
    assert "이전 버전 R10.49.38의 참고 기록" in before
    monkeypatch.setattr(candidate, "MEASUREMENTS", {})
    with pytest.raises(ValueError, match="승인"):
        candidate.measurement_page([folder])
    monkeypatch.setattr(candidate, "MEASUREMENTS", {pair: 8})
    with pytest.raises(ValueError, match="작업자"):
        candidate.measurement_page([folder])
    monkeypatch.setattr(candidate, "MEASUREMENTS", {pair: 4})
    final = candidate.measurement_page([folder]).decode()
    assert final == candidate.measurement_page([folder / "standard/.."]).decode()
    assert "이전 버전 R10.49.38의 참고 기록" not in final
    assert '"standard-4":' in final and '"google-4":' in final
    assert '"standard-8":' not in final and '"google-8":' not in final
    assert all(pin in final for pin in PERFORMANCE.values())
    with pytest.raises(ValueError, match="승인"):
        candidate.load_measurements([folder, folder])
    with (folder / "google/report.json").open("ab") as out:
        out.write(b" ")
    with pytest.raises(ValueError, match="승인"):
        candidate.load_measurements([folder])


def test_additional_report_pair_and_crossed_reports(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    first, second = folder / "one", folder / "two"
    a, b = _fixture(first, 4), _fixture(second, 8)
    monkeypatch.setattr(candidate, "MEASUREMENTS", {a: 4, b: 8})
    assert len(candidate.load_measurements([first, second])) == 4
    assert candidate.measurement_page([first, second]) == candidate.measurement_page([second, first])
    (first / "google/report.json").write_bytes((second / "google/report.json").read_bytes())
    with pytest.raises(ValueError, match="승인"):
        candidate.load_measurements([first, second])


def test_additional_baselines_must_match_the_new_edition_and_worker_matrix(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    new, matched, other = folder / "new", folder / "prior", folder / "unmatched"
    monkeypatch.setattr(candidate, "MEASUREMENTS", {_fixture(new): 4})
    monkeypatch.setattr(candidate, "BASELINES", {_fixture(matched, target=38): 4, _fixture(other, 8, target=38): 8})
    assert len(candidate.baseline_records([matched])) == 6
    assert candidate.measurement_page([new], [matched]) != candidate.measurement_page([new])
    with pytest.raises(ValueError, match="작업자"):
        candidate.measurement_page([new], [other])
    with pytest.raises(ValueError, match="새 버전"):
        candidate.measurement_page([], [matched])
    with pytest.raises(ValueError, match="승인"):
        candidate.measurement_page([matched], [new])


def test_rejects_old_release_and_protects_existing_destination(tmp_path):
    folder = tmp_path.resolve()
    media = folder / "wrong.zip"
    media.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="R10.49.38"):
        candidate.handoff(media, folder, folder / "new")
    assert list(folder.iterdir()) == [media]
    with pytest.raises(ValueError, match="없는 배포"):
        candidate.handoff(media, folder, media)


def test_institutional_trial_archive_when_provided(tmp_path):
    root = Path(__file__).resolve().parents[3] / "output"
    server = Path(os.environ.get("AUTOGRADE_PERFORMANCE_SERVERS",
                                 root / "Autograde-Python-Institution-R10.49.39/server"))
    previous = root / issued.NAME / (issued.NAME + ".zip")
    if not previous.is_file() or not server.is_dir():
        pytest.skip("requires the approved .38 Ubuntu archive and .39 servers")
    dest = tmp_path.resolve() / "demo"
    digest = candidate.handoff(previous, server, dest)
    path = dest / (candidate.NAME + ".zip")
    assert digest in (dest / "START.html").read_text(encoding="utf-8")
    with ZipFile(path) as main:
        prefix = candidate.NAME + "/"
        assert main.read("__main__.py") == issued.command(direct=True, release=candidate.RELEASE)
        assert main.read(prefix + "RESULTS.html") == candidate.measurement_page([])
        for cpu, pin in candidate.KITS.items():
            data = main.read(f"{prefix}{cpu}/{candidate.NAME}-{cpu}.zip")
            assert sha256(data).hexdigest() == pin
            with ZipFile(BytesIO(data)) as kit:
                assert sha256(kit.read("QA3.pyz")).hexdigest() == issued.RUNNER
                for edition, expected in PERFORMANCE.items():
                    assert sha256(kit.read(f"server/{edition}.tar.gz")).hexdigest() == expected
