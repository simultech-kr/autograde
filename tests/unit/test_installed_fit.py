"""Release decisions for the disposable installed-menu trial. Never run shipped code."""
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def _path():
    prior = sys.path[:]
    try:
        sys.path.insert(0, str(ROOT / "tests/isolated"))
        yield
    finally:
        sys.path[:] = prior


@pytest.fixture(scope="module")
def trial():
    if sys.platform not in {"darwin", "linux"}:
        pytest.skip("Apple Silicon and Ubuntu installation trials only")
    with _path():
        return SimpleNamespace(upgrade=import_module("check_fast_classroom_upgrade"),
                               install=import_module("check_setup_first_class"),
                               switch=import_module("check_operations_switch"))


@pytest.mark.parametrize("target", (52, 53, 54))
def test_install_and_transition_share_pinned_release(trial, target):
    before, after = trial.upgrade.reviewed_pair(target)
    assert before.VERSION == f"R10.49.{target-1}"
    assert after is trial.install.release_for(SimpleNamespace(release=target))
    assert (before.WHEEL == after.WHEEL) == (target == 53)
    for edition in ("standard", "google"):
        assert before.ARCHIVES[edition] != after.ARCHIVES[edition]


@pytest.mark.parametrize("number", (0, 50, 55, "54", None))
def test_unknown_compact_input_does_not_fall_back_to_a_prior_version(trial, number):
    with pytest.raises(ValueError):
        trial.install.release_for(SimpleNamespace(release=number))


@pytest.mark.parametrize("target,field", [(53, "WHEEL"), (54, "WHEEL"), (54, "TRANSITION"), (54, "REVERSE"),
                                           (54, "VERSION")])
def test_release_identity_must_match_the_requested_step(trial, monkeypatch, target, field):
    prior, current = trial.upgrade.reviewed_pair(target)
    monkeypatch.setattr(current, field, "not-the-wheel" if target == 53 else getattr(prior, field))
    with pytest.raises(AssertionError):
        trial.upgrade.reviewed_pair(target)


@pytest.mark.parametrize("target,cache", [(53, 51), (53, 54), (54, 52), (54, 55)])
def test_cache_rejects_unrelated_release_before_opening_any_file(trial, target, cache):
    with pytest.raises(AssertionError):
        trial.switch.compact_inputs(SimpleNamespace(release=target, cache_release=cache), None, None)


@pytest.mark.parametrize("field", ["sha256", "operations_sha256", "page", "operations"])
def test_mac_requires_installer_screen_and_both_correct_tools(trial, monkeypatch, field):
    selected = trial.upgrade.compact_release(54)
    args = SimpleNamespace(release=54, sha256=selected.SETUP_PIN, operations_sha256=selected.OPERATIONS_PIN,
                           page="START.html", operations="op.pyz")
    monkeypatch.setattr(trial.install, "host", lambda: "macos-arm64")
    setattr(args, field, None)
    with pytest.raises(AssertionError):
        trial.install.run_trial(None, args)


@pytest.mark.parametrize("target", [53, 54])
def test_other_update_pin_is_rejected_before_zip_is_opened(trial, target):
    other = trial.upgrade.compact_release(54 if target == 53 else 53)
    with pytest.raises(AssertionError):
        trial.switch.run(SimpleNamespace(release=target, sha256=other.DELIVERIES[other.UPDATE]), None)


@pytest.mark.parametrize("fault", [None, "visible", "tall", "doc", "overflow"])
def test_active_item_must_fit_without_page_scroll_or_reduced_target(monkeypatch, fault):
    pytest.importorskip("playwright.sync_api")
    with _path():
        menu = import_module("check_installed_menu")
    observed = dict(visible=True, tall=True, scroll=73, doc=0, overflow=0)
    if fault:
        observed[fault] = False if fault in ("visible", "tall") else 2
    monkeypatch.setattr(menu, "expect", lambda _: SimpleNamespace(to_have_attribute=lambda *args: None))
    page = SimpleNamespace(evaluate=lambda _: None, locator=lambda _: SimpleNamespace(evaluate=lambda _: observed))
    if fault:
        with pytest.raises(AssertionError):
            menu._visible_selection(page, "settings")
    else:
        assert menu._visible_selection(page, "settings") == observed["scroll"]
