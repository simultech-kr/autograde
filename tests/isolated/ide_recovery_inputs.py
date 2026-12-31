"""Produce .61 replacement inputs exactly as an institution retaining only its .60 installer can."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

from scripts.portal_update import ide_release as current
from scripts.qa_files import _read


def read(path, limit, pin):
    data = _read(path, limit)
    if sha256(data).hexdigest() != pin:
        raise ValueError('Input did not match the independent release digest.')
    return data


def tools(path, output):
    archive = read(path, 12 << 20, current.INTAKE_ZIP_PIN)
    output.mkdir(mode=0o700)
    with ZipFile(BytesIO(archive)) as z:
        helper = z.read("Autograde-Rebuild.pyz")
        assert sha256(helper).hexdigest() == current.REBUILD_PIN
        (output / "Autograde-Rebuild.pyz").write_bytes(helper)
        for kind, pkg, command, pin in (
            ("Setup", current.SETUP_ZIP_PIN, "Autograde-Setup.pyz", current.SETUP_PIN),
            ("Operations", current.OPERATOR_ZIP_PIN, "Autograde-Operate.pyz", current.OPERATIONS_PIN),
        ):
            data = z.read(f"Autograde-Server-{kind}-{current.VERSION}.zip")
            assert sha256(data).hexdigest() == pkg
            with ZipFile(BytesIO(data)) as tool:
                program = tool.read(command)
                assert sha256(program).hexdigest() == pin
                with (output / command).open("xb") as file:
                    file.write(program)


def reconstruct(previous, update, binary, destination):
    assert __debug__ and destination.parent.resolve(strict=True) == destination.parent
    assert not destination.exists() and not destination.is_symlink()
    read(binary, 8 << 20, current.REBUILD_PIN)
    run = subprocess.run([sys.executable, '-ISB', binary, '--previous', previous,
                          '--update', update, '--output', destination],
                         cwd=destination.parent, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
    if run.returncode:
        raise RuntimeError("Could not rebuild the inner ZIP from the original kit and the update.")
    receipt = json.loads(run.stdout)
    assert set(destination.iterdir()) == {destination / previous.name}
    inventory = Path(__file__).resolve().parents[2] / 'docs/testing/assets/compact61/SHA256SUMS'
    sums = read(inventory, 4096, current.SUMS_PIN)
    expected, = [s.split('  ')[0] for s in sums.decode().splitlines() if s.endswith('  ' + previous.name)]
    assert receipt == dict(ok=True, file=previous.name, installation_changed=False,
                           production_approved=False, release=current.VERSION, sha256=expected)
    read(destination / previous.name, 160 << 20, expected)
    return receipt


def from_intake(media, receiver, work, old, target):
    # Never open any .61 full server ZIP on this path.
    directory = work / 'received'
    tools(receiver, directory)
    update = media / Path(current.UPDATE).stem / current.UPDATE
    old_zip = old.kits / f'Autograde-Compact-{old.edition}-{target}.zip'
    kits = work / 'rebuilt'
    reconstruct(old_zip, update, directory / 'Autograde-Rebuild.pyz', kits)
    return SimpleNamespace(release=61, edition=old.edition, kits=kits,
                           tool=directory / 'Autograde-Setup.pyz', sha256=current.SETUP_PIN,
                           operations=directory / 'Autograde-Operate.pyz', operations_sha256=current.OPERATIONS_PIN)
