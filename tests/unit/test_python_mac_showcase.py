"""R10.14 presenter files, isolated from local release media and user accounts."""
import hashlib
import importlib.util
from pathlib import Path
import stat
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("showcase", ROOT / "scripts/build_python_mac_showcase.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


@pytest.fixture
def releases(tmp_path, monkeypatch):
    teacher = tmp_path / "teacher.zip"
    ide = tmp_path / "ide.zip"
    teacher.write_bytes(b"instructor-only")
    ide.write_bytes(b"managed-ide")
    command = tmp_path / module.COMMAND.name
    command.write_text("".join(f'{key} = "{hashlib.sha256(value.read_bytes()).hexdigest()}"\n'
                               for key, value in (("CLASS", teacher), ("IDE", ide))))
    monkeypatch.setattr(module, "COMMAND", command)
    return teacher, ide, tmp_path / "presentation"


def test_offline_guide_contains_reviewed_synthetic_screens_only():
    page = module.guide().decode()
    assert "default-src 'none'" in page
    assert page.count("data:image/png;base64,") == 4
    assert all(word in page for word in (module.COMMAND.name, "60점", "100점", "공용 실습 종료", "클립보드"))
    assert not any(word in page for word in ("{{", "<script", "http://", "https://", "AK1-", "990003"))


def test_showcase_is_reproducible_and_preserves_executable_only_for_launcher(releases):
    teacher, ide, dest = releases
    module.build(teacher, ide, dest)
    with zipfile.ZipFile(dest / (module.PREFIX + ".zip")) as archive:
        assert len(archive.namelist()) == 4
        for name, data in [("Autograde-Python-Class.zip", teacher.read_bytes()),
                           ("Autograde IDE.app.zip", ide.read_bytes()), ("START.html", module.guide()),
                           (module.COMMAND.name, module.COMMAND.read_bytes())]:
            info = archive.getinfo(module.PREFIX + "/" + name)
            assert stat.S_IMODE(info.external_attr >> 16) == (0o700 if name == module.COMMAND.name else 0o600)
            assert archive.read(info) == data
    other = dest.with_name("duplicate")
    module.build(teacher, ide, other)
    assert (other / "SHA256SUMS").read_bytes() == (dest / "SHA256SUMS").read_bytes()
    with pytest.raises(ValueError):
        module.build(teacher, ide, dest)


@pytest.mark.parametrize("which", (0, 1))
def test_modified_release_is_rejected_without_partial_delivery(releases, which):
    releases[which].write_bytes(b"changed")
    with pytest.raises(ValueError):
        module.build(*releases)
    assert not releases[2].exists()


def test_script_stops_before_launching_a_different_app_or_unverified_class():
    text = module.COMMAND.read_text()
    adapter = (ROOT / "tests/isolated/verify_mac_python_import.py").read_text()
    for source, variable in (("CODE", "APP_CODE"), ("IDE", "APP_ARCHIVE")):
        pin = text.split(f'\n{source} = "', 1)[1].split('"', 1)[0]
        assert len(pin) == 64 and f'{variable} = "{pin}"' in adapter
    assert text.index('extract(directory, "Autograde-Python-Class.zip"') < text.index('verify(app)\n        lesson')
    assert 'if not os.path.lexists(app)' in text
    assert '"--mac-ide-app", app' in text and '"--lab", "signal"' in text
    assert "--allow-network" not in text
    assert 'os.system(' not in text and "shell=True" not in text
