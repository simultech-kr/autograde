"""Guide admission and tab isolation before a professor chooses an archive."""
from pathlib import Path
from queue import SimpleQueue
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial import trial
finally:
    sys.path.pop(0)


def test_import_opens_in_fresh_teacher_tab_without_any_selected_assignment(monkeypatch):
    origin = "https://127.0.0.1:18080"
    base = origin + "/courses/py101-test/instructor"
    ui = trial.Portals.__new__(trial.Portals)
    ui.guide_url = origin + "/local-class-guide"
    ui.guide = Mock(url=ui.guide_url, main_frame=object())
    source = dict(page=ui.guide, frame=ui.guide.main_frame)
    ui.room = dict(origin=origin, base=base, cookies={}, samples={})
    ui.commands = SimpleQueue()
    ui.display = dict(stage="ready", grading=False)
    ui.guide.is_closed.return_value = False
    ui.last_check = trial.time.monotonic()
    ui.pages, ui.tabs = {}, {}
    teacher = Mock(pages=[])
    ui.profiles = dict(guide=Mock(pages=[ui.guide]), teacher=teacher)

    monkeypatch.setattr(trial, "COMBINED_PUBLICATION", False)
    with pytest.raises(ValueError):
        ui.action(source, "import-assignment")
    monkeypatch.setattr(trial, "COMBINED_PUBLICATION", True)
    with pytest.raises(ValueError):
        ui.action(source, "import-assignment", "/other")
    with pytest.raises(ValueError):
        ui.action(dict(source, frame=object()), "import-assignment")
    ui.display["stage"] = "closing"
    with pytest.raises(ValueError):
        ui.action(source, "import-assignment")
    assert ui.commands.empty()

    ui.display["stage"] = "ready"
    url = base + "/assignments/import"
    first, second = Mock(url=url), Mock(url=url)
    teacher.new_page.side_effect = [first, second]
    for page in first, second:
        page.is_closed.return_value = False
        page.locator.return_value.first.is_visible.return_value = False
        ui.action(source, "import-assignment")
        assert ui.step() and ui.pages["import-assignment"] is page
        page.goto.assert_called_once_with(url, wait_until="domcontentloaded")
    first.goto.assert_called_once()
    first.close.assert_not_called()
