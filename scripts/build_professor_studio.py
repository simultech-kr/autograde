"""Prepare the instructor-only offline studio from the reviewed R10.49.2 standard kit.

No server startup, package installation, course data, or network access is required.
The complete archive is authenticated before reading metadata or running its wheel.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile


KIT = "c5f02bc35ee7c8d79312b127b12347625e136fd631354ea8d1feb293c82afc81"
WHEEL = "5d6220f4dac74a40ff0ab3436ed9dac9300b4677725baed65edfe97853bf6ea9"
LAB = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
STUDIO = "8d2a232ba82f9ae7cb22b853133e5698d4fb96e14262e38e7d80c1b8f13281dc"
NAME = "MAKE-LESSON.html"
MODULE = "autograde/python_faculty_studio.py"

# Use the portal's real renderer. -ISB keeps the development checkout, site
# packages, startup hooks and existing autograde imports out of the process.
_RENDER = """
from pathlib import Path
import sys
from types import SimpleNamespace
sys.path.insert(0, str(Path('server.whl').resolve()))
from autograde import python_faculty_studio as studio, python_lab_browser as lab
home = Path.cwd()
page = lab.read_template(home / lab.PACKAGE, packaged=True)
(home / 'python-lab').mkdir()
(home / 'python-lab' / lab.PAGE).write_bytes(page)
admin = SimpleNamespace(paths=SimpleNamespace(root=home))
Path('MAKE-LESSON.html').write_bytes(studio.render(admin))
"""


def _inputs(path: Path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != 9_597_805:
        raise ValueError("R10.49.2 표준판 원본 파일을 확인하세요.")
    with path.open("rb") as stream:
        raw = stream.read(9_597_806)
    if sha256(raw).hexdigest() != KIT:
        raise ValueError("R10.49.2 표준판 검사값이 다릅니다.")
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        def read(name):
            member = archive.getmember("Autograde-Institution-Python/" + name)
            if not member.isfile():
                raise ValueError(name)
            return archive.extractfile(member).read()

        release = json.loads(read("RELEASE.json"))
        manifest = read("source/.autograde-source-manifest.json")
        if release["manifest_sha256"] != sha256(manifest).hexdigest() or release["wheel_sha256"] != WHEEL:
            raise ValueError("기관판의 파일 목록과 서버 패키지 검사값을 확인하세요.")
        pins = json.loads(manifest)

        def source(name, expected):
            data = read("source/" + name)
            if pins[name] != expected or sha256(data).hexdigest() != expected:
                raise ValueError(name)
            return data

        wheel = source("release/school_autograde-0.1.0-py3-none-any.whl", WHEEL)
        lab = source("release/Autograde-Python-Lab.zip", LAB)
        with ZipFile(BytesIO(wheel)) as package:
            module = package.read(MODULE)
        digest = sha256(module).hexdigest()
        if module != source("src/" + MODULE, digest):
            raise ValueError("서버 패키지와 편집기 원본이 다릅니다.")
        return wheel, lab, digest


def build(kit: Path, output: Path) -> dict:
    output = output.absolute()
    if output.name != NAME or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("교수자 전용 폴더에서 MAKE-LESSON.html을 지정하세요.")
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    wheel, lab, module = _inputs(kit)
    with TemporaryDirectory(dir=output.parent) as directory:
        stage = Path(directory)
        (stage / "server.whl").write_bytes(wheel)
        (stage / "Autograde-Python-Lab.zip").write_bytes(lab)
        subprocess.run([sys.executable, "-ISB", "-c", _RENDER], cwd=stage, check=True, timeout=60)
        page = stage / NAME
        data = page.read_bytes()
        if len(data) != 18_462_985 or sha256(data).hexdigest() != STUDIO:
            raise ValueError("검토한 교수자용 편집기와 결과가 다릅니다.")
        page.chmod(0o600)
        os.link(page, output)  # Publish only a complete, verified file. Never overwrite.
    return dict(release="R10.49.2", edition="standard", name=NAME, bytes=len(data), sha256=STUDIO,
                kit_sha256=KIT, wheel_sha256=WHEEL, module_sha256=module, lab_sha256=LAB,
                instructor_only=True, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.kit, args.output), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
