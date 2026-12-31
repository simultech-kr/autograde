"""Host-side safeguards for the optional .61 x86 offline rehearsal. No Docker needed."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


if os.name != "posix":
    pytest.skip("Ubuntu installation checks require POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original_path = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated"))
try:
    import check_amd64_ide_release as trial
finally:
    sys.path[:] = original_path


def test_prior_delivery_and_result_do_not_count_as_ide_proof(tmp_path):
    prior = ROOT / "docs/testing/assets/ubuntu-field60/amd64-offline.json"
    with pytest.raises(ValueError, match="scope"):
        trial.verify(json.loads(prior.read_bytes()))
    (tmp_path / "SHA256SUMS").write_text("different delivery\n")
    with pytest.raises(ValueError, match="distribution"):
        trial.trial(SimpleNamespace(kits=tmp_path))


def test_amd64_harness_is_scoped_to_the_new_release_even_on_failure(tmp_path, monkeypatch):
    driver, spec = trial.compact, trial.release
    original = driver.INSTALL, driver.Engine, driver.RELEASES, driver.DELIVERIES, driver.VERSIONS
    assert spec.DELIVERY_PIN not in driver.RELEASES
    catalog = ROOT / "docs/testing/assets/compact61/delivery.sha256"

    def interrupt(options):
        assert driver.RELEASES == {spec.DELIVERY_PIN: spec.VERSION}
        assert driver.DELIVERIES == driver.VERSIONS == (spec,)
        assert driver.Engine is trial.MeasuredEngine
        assert driver.INSTALL.startswith(original[0])
        compile(driver.INSTALL, "amd64_install.py", "exec")
        raise InterruptedError()

    monkeypatch.setattr(driver, "rehearse", interrupt)
    (tmp_path / "SHA256SUMS").write_bytes(catalog.read_bytes())
    with pytest.raises(InterruptedError):
        trial.trial(SimpleNamespace(kits=tmp_path))
    assert original == (driver.INSTALL, driver.Engine, driver.RELEASES, driver.DELIVERIES, driver.VERSIONS)
