"""The .61 receiver must be sufficient for a replacement without trusting the transfer directory."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import build_portal_intake as builder
from scripts.portal_intake import catalog
from scripts.portal_update import ide_release as version


def test_list_binds_seven_server_files_and_no_recovery_tools():
    raw = builder.manifest(61)
    assert sha256(raw).hexdigest() == version.INTAKE_MANIFEST_PIN
    files = json.loads(raw)['artifacts']
    assert len(files) == 7
    assert {entry['name']: entry['sha256'] for entry in files} == version.DELIVERIES
    assert set(catalog.expected(61)) == catalog.names(61)
    assert all(item['release'] == version.VERSION for item in files)
    for other, target in ((60, 61), (61, 60)):
        source = builder.manifest(other)
        with pytest.raises(ValueError):
            catalog.selected(source, catalog.update(target), target)


def test_setup_and_operator_have_their_own_pins():
    for data, package, command, pin in (
        (builder.replacement_zip(61), version.SETUP_ZIP_PIN, 'Autograde-Setup.pyz', version.SETUP_PIN),
        (builder.operator_zip(61), version.OPERATOR_ZIP_PIN, 'Autograde-Operate.pyz', version.OPERATIONS_PIN)
    ):
        assert sha256(data).hexdigest() == package
        with ZipFile(BytesIO(data)) as kit:
            assert sha256(kit.read(command)).hexdigest() == pin
            assert version.VERSION.encode() in kit.read('README.md')


def test_wrong_installation_tool_is_rejected(monkeypatch):
    monkeypatch.setattr(version, 'SETUP_ZIP_PIN', '0' * 64)
    with pytest.raises(ValueError, match="교체 설치"):
        builder.replacement_zip(61)


def test_recovery_guide_covers_both_vault_contracts_without_reissuing_old_kits():
    guide = builder.render('README.md', 61).decode()
    for pin in (version.OPERATOR_ZIP_PIN, version.SETUP_ZIP_PIN, version.REBUILD_PIN):
        assert guide.count(pin) == 1
    for required in ('backup_sha256', '--vault', '--destination', 'classroom.json', 'prepare', '.60으로 복귀'):
        assert required in guide
    assert 'R10.49.61' not in builder.render('README.md', 60).decode()
    assert builder.setup_name(61).encode() not in builder.manifest(61)
    assert '__SETUP_SHA256__' not in guide


def test_old_tool_cannot_be_opened_as_current_receiver(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'isolated'))
    from ide_recovery_inputs import tools

    original, target = tmp_path.resolve() / 'input.zip', tmp_path.resolve() / 'output'
    original.write_bytes(b'wrong-version')
    with pytest.raises(ValueError):
        tools(original, target)
    assert not target.exists()
    assert original.read_bytes() == b'wrong-version'
