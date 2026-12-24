"""Load the reviewed R10.13 server wheel in a fresh, disposable VS Code trial."""
from __future__ import annotations

import hashlib
import importlib
import io
from pathlib import Path
import stat
import sys
import tarfile
import zipfile


KIT_SHA256 = "c21febcc5dbbd87cbb91e1ecd18b6566cec6d2510090c4429114eec64d792493"
WHEEL_SHA256 = "3999d5739bd5c1ce5a87fbb3ef8ef2ed92f20da5b75da7c36c9cdc2448640205"
_RELEASE = "Autograde-Institution-Python/source/release/"
_WHEEL = _RELEASE + "school_autograde-0.1.0-py3-none-any.whl"


def _modules():
    return {name: module for name, module in sys.modules.copy().items()
            if name == "autograde" or name.startswith("autograde.")}


def _verified_wheel(kit: Path) -> bytes:
    if kit.is_symlink() or not kit.is_file():
        raise ValueError("Expected a regular R10.13 archive")
    with kit.open("rb") as stream:
        data = stream.read((16 << 20) + 1)
    if hashlib.sha256(data).hexdigest() != KIT_SHA256:
        raise ValueError("R10.13 archive digest mismatch")
    # Parse exactly the bytes we authenticated. Never unpack the deployment scripts.
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        wheels = [m for m in archive if m.name.startswith(_RELEASE) and m.name.endswith(".whl")]
        if len(wheels) != 1 or wheels[0].name != _WHEEL or not wheels[0].isfile():
            raise ValueError("Expected one R10.13 server wheel")
        with archive.extractfile(wheels[0]) as stream:
            wheel = stream.read()
    if hashlib.sha256(wheel).hexdigest() != WHEEL_SHA256:
        raise ValueError("R10.13 wheel digest mismatch")
    return wheel


def install(root: Path, kit: Path) -> Path:
    """Install before importing the demo or receipt helpers, once per interpreter."""
    if _modules():
        raise ValueError("Start a fresh interpreter before loading the R10.13 server")
    if root.is_symlink() or not root.is_dir() or any(root.iterdir()):
        raise ValueError("Expected an empty temporary directory")
    wheel = _verified_wheel(kit)
    package_root = root.resolve(strict=True) / "site-packages"
    package_root.mkdir(mode=0o700)
    # The pinned pure-Python wheel also contains non-Python classroom resources.
    with zipfile.ZipFile(io.BytesIO(wheel)) as package:
        for member in package.infolist():
            path = Path(member.filename)
            if (not stat.S_ISREG(member.external_attr >> 16) or path.is_absolute()
                    or ".." in path.parts or path.as_posix() != member.filename
                    or path.parts[0] not in {"autograde", "school_autograde-0.1.0.dist-info"}):
                raise ValueError("Unexpected R10.13 wheel entry")
            target = package_root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(package.read(member))
    sys.path.insert(0, str(package_root))
    importlib.import_module("autograde")
    require_installed(package_root)
    return package_root


def require_installed(package_root: Path) -> int:
    """Verify all loaded server modules after the trial, before removing the temp tree."""
    modules = _modules()
    if "autograde" not in modules:
        raise ValueError("R10.13 server not loaded")
    base = package_root.resolve(strict=True) / "autograde"
    for name, module in modules.items():
        filename = getattr(module, "__file__", None)
        origin = getattr(getattr(module, "__spec__", None), "origin", None)
        if not filename or origin != filename or not Path(filename).resolve(strict=True).is_relative_to(base):
            raise ValueError(f"Server module outside the R10.13 wheel: {name}")
    return len(modules)
