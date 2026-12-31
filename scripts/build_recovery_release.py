"""Assemble the internal R10.11 evaluation ZIP. Never enumerate an operator's handover folder."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import stat
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "recovery_trial"
PINS = {
    "Autograde-Institution-Python.tar.gz": "b0a1243eb175ec4c4946b9949a3a802105a6cb2c436f7fd1e1cd742325b8fea1",
    "Autograde-Check.pyz": "fbece6d3aa8530a14fd74dec6d450d000a4fdb45a35ec1e0bc15f5be8031b9cb",
    "Autograde-Inspect.pyz": "b2f8e40654510203ea6f394ce7e62b445198c091117b3a7d370df3b1ec63fda9",
    "Autograde-Python-Grader-linux-arm64.pyz": "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c",
    "Autograde-Python-Grader-linux-amd64.pyz": "f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60",
}
TRIAL = "Autograde-Recovery.pyz"
LAUNCHER_SHA = "2ee929ee8131681f08a05d712e0645d3d6beb2f22ae185feeae3d8a9ab82844d"
REVIEWED = {
    "START.html": "399287e6cc1d3f9947891d34be3b487f638c110ee3bcbbb6698c12595d6b5a39",
    "recovery-latest.json": "ec3685b5e482e8e49b53cf82fffd976d82505f4865f928355b44b221e6886600",
    "recovery-ledger.json": "8473a5eb2eae86cc03b579cf525c4e3af04723293b502c7a73e2dc95e3d571c0",
}


def _read(path, limit, pin=None):
    item = path.lstat()
    if (not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or not 0 < item.st_size <= limit
            or path.resolve() != path):
        raise ValueError("Expected an original release file: " + path.name)
    data = path.read_bytes()
    if pin and hashlib.sha256(data).hexdigest() != pin:
        raise ValueError("Changed release file: " + path.name)
    return data


def _reports():
    render = runpy.run_path(str(HERE / "render_recovery_trial.py"))["render"]
    files = {"START.html": _read(EVIDENCE / "START.html", 128 << 10, REVIEWED["START.html"])}
    for mode in ("latest", "ledger"):
        name = "recovery-" + mode
        report = json.loads(_read(EVIDENCE / (name + ".json"), 4096, REVIEWED[name + ".json"]))
        if (report["mode"] != mode or report["kit_sha256"] != PINS["Autograde-Institution-Python.tar.gz"]
                or f'href="{name}.html"'.encode() not in files["START.html"]):
            raise ValueError("Mismatched report")
        files[name + ".html"] = render(report).encode("utf-8")
        files[name + ".json"] = (json.dumps(report, indent=2) + "\n").encode()
    return files


def build(source, output):
    source, output = source.absolute(), output.absolute()
    if output.suffix != ".zip" or output.parent.resolve() != output.parent or os.path.lexists(output):
        raise ValueError("Specify a new ZIP in a regular directory")
    files = _reports()
    # R10.11 embedded the same checker in both launchers. Read its source as
    # data only, after validating the exact PYZ already required by this kit.
    checker = "Autograde-Check.pyz"
    files[checker] = _read(source / checker, 64 << 20, PINS[checker])
    with zipfile.ZipFile(io.BytesIO(files[checker])) as archive:
        entry = archive.getinfo("__main__.py")
        if not 0 < entry.file_size <= 1 << 20:
            raise ValueError("Invalid recovery checker source")
        original = archive.read(entry)
    builder = runpy.run_path(str(HERE / "build_recovery_trial.py"))["build"]
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staging = Path(tmp)
        if builder(staging / TRIAL, r1011_checker=original) != LAUNCHER_SHA:
            raise ValueError("Rehearse and review the updated launcher before packaging")
        files[TRIAL] = _read(staging / TRIAL, 1 << 20, LAUNCHER_SHA)
        for name, pin in PINS.items():
            if name != checker:
                files[name] = _read(source / name, 64 << 20, pin)
        files["SHA256SUMS"] = "".join(
            f"{hashlib.sha256(raw).hexdigest()}  {name}\n" for name, raw in sorted(files.items())
        ).encode()
        package = staging / "review.zip"
        with zipfile.ZipFile(package, "x", compression=zipfile.ZIP_STORED) as archive:
            for name, raw in sorted(files.items()):
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o600) << 16
                archive.writestr(info, raw)
        with zipfile.ZipFile(package) as verify:
            if verify.namelist() != sorted(files) or any(verify.read(k) != v for k, v in files.items()):
                raise ValueError("Incomplete evaluation package")
        package.chmod(0o600)
        with package.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        os.link(package, output)
    return digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--files", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(build(args.files, args.output))
    except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"Recovery ZIP preparation failed: {exc}\n")
