"""Bind the Ubuntu ARM64 field tool to its own offline packages and native grader."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import os
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import classroom_web_policy as policy, ubuntu_prepare_4927 as prep

TARGET = "ubuntu-arm64"
SPEC = ("linux", "arm64", "glibc", "linux-arm64-gnu", "linux-arm64",
        "manylinux2014_aarch64.manylinux_2_17_aarch64", "manylinux_2_34_aarch64")
BUNDLES = {
    "standard": "051c5b48d37edc87b8baa68b67bbf137c53efbf9a39075808a5eb3bdb43d202e",
    "google": "d3926703de45ab0e382860670c1a458552e03525db3c9f5a1e9e0dad6faf1114",
}
MANIFESTS = {
    "R10.49.18-standard": "6753acb6f319f8c0ad5f357fc71bd47344d652931b46462386c546a31a2a7c03",
    "R10.49.18-google": "036c5ce5f451d3054ab90ee70e77573c110bd138f18cb5363ce2baed22e58988",
}


def _replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Ubuntu ARM64 준비 도구의 기준 코드를 확인하세요.")
    return source.replace(old, new)


def sources(main: bytes, offline: bytes):
    """Specialize only the private entry point and platform map inside the ARM archive."""
    app = main.decode()
    for edition, pin in prep.BUNDLES.items():
        app = _replace(app, pin, BUNDLES[edition])
    app = _replace(app, 'grader.GRADERS["amd64"]', 'grader.GRADERS["arm64"]')
    app = _replace(app, 'grader.prepare(stage, "amd64"', 'grader.prepare(stage, "arm64"')
    app = app.replace("ubuntu-amd64", TARGET).replace("x86-64", "ARM64")
    text = offline.decode()
    declarations = f"TARGETS = {{{TARGET!r}: {SPEC!r}}}\n"
    for origin, pin in MANIFESTS.items():
        declarations += f"MANIFEST_PINS_4918[{origin!r}][{TARGET!r}] = {pin!r}\n"
    text = _replace(text, 'MANIFEST = "dependencies.json"', declarations + 'MANIFEST = "dependencies.json"')
    text = _replace(text, 'if sys.platform == "linux" and machine == "x86_64":',
                    'if sys.platform == "linux" and machine == "aarch64":')
    text = _replace(text, 'return "ubuntu-amd64"', 'return "ubuntu-arm64"')
    text = _replace(text, '    if sys.platform == "darwin" and machine == "arm64":\n        return "macos-arm64"\n', '')
    text = _replace(text, "Ubuntu 24.04 x86-64 또는 Apple Silicon Mac", "Ubuntu 24.04 ARM64")
    for name, src in (("__main__.py", app), ("prepare_offline_classroom.py", text)):
        compile(src, name, "exec")
    return app.encode(), text.encode()


def packages(files):
    # An isolated module copy avoids modifying the target set used to
    # reproduce the Mac and Ubuntu x86-64 transfers in this process.
    offline = SimpleNamespace(**runpy.run_path(prep.offline.__file__))
    offline.TARGETS[TARGET] = SPEC
    try:
        ordered, _ = offline.dependencies(files, TARGET)
        origin = offline.baseline(files)
        raw = offline.manifest(TARGET, ordered, origin=origin)
    except offline.Stop as exc:
        raise prep.offline.Stop(str(exc)) from exc
    prep.offline.check(sha256(raw).hexdigest() == MANIFESTS.get(origin), "Ubuntu ARM64 패키지 목록을 확인하세요.")
    return raw, [prep.offline.Package(p.member, p.url, p.digest, p.algorithm) for p in ordered]


def build(server, runner, previous, output, *, edition, native=None, download=False):
    """Reuse common packages from the exact AMD64 bundle. Check every member against its lock."""
    offline = prep.offline
    destination = offline._new(prep.location(output))
    kit = prep.pinned(server / f"{edition}.tar.gz", policy.PRACTICE[edition], 10 << 20)
    files = prep.locks(kit, prep.pinned(runner, prep.RUNNER, 2 << 20), edition)
    manifest, ordered = packages(files)
    old = prep.pinned(previous, prep.BUNDLES[edition], offline.MAX_BUNDLE)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "ubuntu-arm64.zip"
        with ZipFile(BytesIO(old)) as common, ZipFile(stage, "x") as out:
            offline.write_member(out, offline.MANIFEST, manifest)
            for package in ordered:
                if package.member in common.namelist():
                    data = common.read(package.member)
                elif native is not None:
                    data = offline.local(prep.location(native / Path(package.member).name), offline.MAX_FILE)
                elif download:
                    data = offline.fetch(package)
                else:
                    raise ValueError("ARM64 전용 원본 5개를 --native 폴더에 준비하거나 --download를 지정하세요.")
                package.verify(data)
                offline.write_member(out, package.member, data)
        prep.pinned(stage, BUNDLES[edition], offline.MAX_BUNDLE)
        stage.chmod(0o600)
        os.link(stage, destination)
    return BUNDLES[edition]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("server", "runner", "previous", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--edition", choices=tuple(BUNDLES), required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--native", type=Path)
    source.add_argument("--download", action="store_true", help="Fetch only ARM packages from locked upstream URLs")
    try:
        print(build(**vars(parser.parse_args())))
    except (OSError, ValueError, prep.offline.Stop) as exc:
        parser.exit(1, f"생성 중단 · {exc}\n")
