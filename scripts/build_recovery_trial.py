"""Build a standalone recovery rehearsal launcher from a fixed set of Python sources."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import stat
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "scripts/restore_classroom_trial.py",
    "scripts/render_recovery_trial.py",
    "scripts/prepare_python_install_cache.py",
    "scripts/classroom_trial.py",
    "scripts/check_python_institution.py",
    "tests/isolated/semester_recovery.py",
    "tests/isolated/recovery_session.py",
)
ENTRY = b"import restore_classroom_trial\nraise SystemExit(restore_classroom_trial.main())\n"


def _source(name):
    path = ROOT / name
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"Missing or linked recovery source: {name}")
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError(f"Expected a private regular file: {name}")
    with path.open("rb") as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise ValueError(f"Recovery source replaced: {name}")
        data = stream.read()
        after = os.fstat(stream.fileno())
    if (not data.strip() or before.st_size != len(data) or before.st_mtime_ns != after.st_mtime_ns
            or before.st_ctime_ns != after.st_ctime_ns or not os.path.samestat(after, path.lstat())):
        raise ValueError(f"Empty or changed recovery source: {name}")
    return data


def build(output: Path) -> str:
    output = output.absolute()
    if (output.suffix != ".pyz" or os.path.lexists(output)
            or output.parent.resolve() != output.parent or not output.parent.is_dir()):
        raise ValueError("Choose a new .pyz file in an existing directory without links")
    files = {"__main__.py": ENTRY}
    for name in SOURCES:
        files[name.removeprefix("scripts/")] = _source(name)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted(files.items()):
            compile(data, name, "exec", dont_inherit=True)
            item = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(item, data)
    content = buffer.getvalue()
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        staged = Path(folder) / "recovery.pyz"
        staged.write_bytes(content)
        staged.chmod(0o600)
        os.link(staged, output)  # Cannot overwrite a concurrent creator.
    return hashlib.sha256(content).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=Path)
    try:
        print(build(parser.parse_args().output))
    except (OSError, ValueError, SyntaxError) as exc:
        parser.exit(1, f"Recovery launcher build failed: {exc}\n")
