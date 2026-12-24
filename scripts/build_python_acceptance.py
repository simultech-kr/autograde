"""Build the self-contained Python installation acceptance runner without Git or network access."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = "scripts/check_python_institution.py"
QA_FILES = (
    "scripts/demo_python_class.py",
    "tests/isolated/conftest.py",
    "tests/isolated/test_python_institution_install.py",
    "tests/isolated/test_institution_semester_upgrade.py",
    "tests/isolated/python_web_classroom.py",
    "tests/isolated/classroom_https.py",
    "tests/isolated/recovered_python_class.py",
    "tests/isolated/test_python_https_classroom.py",
    "tests/isolated/python_class_load.py",
    "tests/isolated/institution_handover.py",
    "tests/isolated/institution_capacity.py",
    "tests/isolated/institution_web_capacity.py",
    "tests/isolated/institution_capacity_export.py",
)
QA_PACKAGES = ("iniconfig", "packaging", "pluggy", "pygments", "pytest")


def _source(root: Path, name: str) -> bytes:
    path = root / name
    if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"Expected a regular acceptance source without symbolic links: {name}")
    contents = path.read_bytes()
    if name.endswith(".py"):
        if not contents.strip():
            raise ValueError(f"Empty acceptance source: {name}")
        compile(contents, name, "exec", dont_inherit=True)
    return contents


def _requirements(lock: bytes) -> bytes:
    """Python 3.12 on Ubuntu/macOS needs only the five universal wheels."""
    entries = tomllib.loads(lock.decode("utf-8")).get("package", [])
    lines = []
    for name in QA_PACKAGES:
        candidates = [p for p in entries if p.get("name") == name]
        if len(candidates) != 1:
            raise ValueError(f"Expected one locked version of {name}")
        package = candidates[0]
        version = package.get("version", "")
        if (not re.fullmatch(r"\d+(?:\.\d+)+", version, re.ASCII)
                or (name == "pytest" and not version.startswith("8."))):
            raise ValueError(f"Unsupported version of {name} in uv.lock")
        wheels = [w for w in package.get("wheels", [])
                  if w.get("url", "").endswith(f"/{name}-{version}-py3-none-any.whl")]
        if len(wheels) != 1 or not re.fullmatch(r"sha256:[0-9a-f]{64}", wheels[0].get("hash", "")):
            raise ValueError(f"Expected one hash-pinned universal wheel for {name}")
        lines.append(f"{name}=={version} --hash={wheels[0]['hash']}\n")
    return "".join(lines).encode("ascii")


def _archive(files):
    # A fixed date, Unix mode, member order and no compression make the bytes
    # independent of file times, checkout location and host zlib version.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, contents in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(info, contents)
    return buffer.getvalue()


def build(output: Path, *, root: Path = ROOT, capacity_study=False) -> dict:
    output = output.absolute()
    if output.suffix != ".pyz" or os.path.lexists(output):
        raise ValueError("Specify a new .pyz file")
    if output.parent.resolve() != output.parent or root.resolve(strict=True) != root:
        raise ValueError("Use original source and output folders without symbolic links")
    files = {name: _source(root, name) for name in QA_FILES}
    files["__main__.py"] = _source(root, LAUNCHER)
    files["qa-requirements.txt"] = _requirements(_source(root, "uv.lock"))

    data = _archive(files)
    requirements = hashlib.sha256(files["qa-requirements.txt"]).hexdigest()
    details = {}
    if capacity_study:
        # Embed the unmodified single-run tool so all JSON records can also
        # be reproduced independently of the comparison UI.
        details["runner_sha256"] = hashlib.sha256(data).hexdigest()
        files = {"check-python-capacity.pyz": data,
                 "__main__.py": _source(root, "scripts/python_capacity_study.py"),
                 "python_capacity_review.py": _source(root, "scripts/python_capacity_review.py")}
        data = _archive(files)
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "runner.pyz"
        staged.write_bytes(data)
        staged.chmod(0o600)
        os.link(staged, output)  # Never replace a concurrent builder's output.
    return {
        "archive": str(output),
        "sha256": hashlib.sha256(data).hexdigest(),
        "files": len(files),
        "requirements_sha256": requirements, **details,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New .pyz file")
    parser.add_argument("--capacity-study", action="store_true",
                        help="Bundle paired classroom runs and the offline teaching-time report")
    args = parser.parse_args()
    try:
        result = build(args.output, capacity_study=args.capacity_study)
    except (OSError, ValueError, SyntaxError, RuntimeError, zipfile.LargeZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
