"""Build or reproduce the complete R10.49.20 Ubuntu offline classroom handoff."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_feedback_check, build_python_acceptance as code
from scripts import package_ubuntu_lab_4919 as transport
from scripts import ubuntu_lab_4920 as lab

ORIGINALS = {
    lab.SETUP: lab.SETUP_PIN,
    **{name: pin for name, pin in transport.ready.PINS.items() if name.startswith("offline/")},
}
PAGE = "scripts/faculty_tryout/ubuntu-lab-4920.html"
GUIDE = "docs/operations/python-ubuntu-lab-handoff-20.md"
# Keep the historical CLI and archive unmodified. Only release metadata in
# the exact reviewed copies of the shared preflight and setup code varies.
TEMPLATES = {
    "ubuntu_readiness_4919.py": "4a72e752b7c7d01a0080447ad447d620590822d0dbde7528145435c542638481",
    "ubuntu_lab_4919.py": "295ba814095871a7de6d0dbe0036a98d467e962c1e5e7ac0be27048da77e8757",
    "prepare_offline_classroom.py": "25df2c36f9527e42fb07b4ed4dd8a74e7ebcbc65c9e2255260ec6d86283fbd09",
}


def library(name, root):
    data = code._source(root, "scripts/" + name)
    if sha256(data).hexdigest() != TEMPLATES[name]:
        raise ValueError(f"{name} 배포용 소스를 확인하세요.")
    if name.startswith("ubuntu_"):
        data = data.replace(b"R10.49.19", lab.RELEASE.encode())
    if name == "ubuntu_readiness_4919.py":
        old = transport.ready.PINS[transport.ready.SETUP]
        for old_value, new_value in zip(old, lab.SETUP_PIN, strict=True):
            needle = str(old_value).encode()
            if data.count(needle) != 1:
                raise ValueError("Ubuntu 점검기의 설치 원본 지문을 확인하세요.")
            data = data.replace(needle, str(new_value).encode())
        # Preflight and extraction must agree on whether an input is regular.
        data = data.replace(b"and info.st_size == size:", b"and info.st_nlink == 1 and info.st_size == size:")
    compile(data, name, "exec")
    return data


def helper(root=ROOT):
    files = {name: library(name, root) for name in TEMPLATES}
    files["__main__.py"] = code._source(root, "scripts/ubuntu_lab_4920.py")
    files["ubuntu_trial_guard_4920.py"] = code._source(root, "scripts/ubuntu_trial_guard_4920.py")
    files["ubuntu_grader_probe_4920.py"] = code._source(root, "scripts/ubuntu_grader_probe_4920.py")
    with TemporaryDirectory() as work:
        file = Path(work).resolve() / lab.FEEDBACK
        build_feedback_check.build(file, release=lab.RELEASE, install_checks=True)
        data = file.read_bytes()
    if sha256(data).hexdigest() != lab.FEEDBACK_PIN:
        raise ValueError("검증한 피드백 점검기와 다릅니다.")
    files["maintenance/" + lab.FEEDBACK] = data
    return code._archive(files)


def resources():
    archive = helper()
    with transport.regular(ROOT / PAGE) as page:
        html = page.read().decode()
    for marker, pin in (("@@LAB_SHA@@", sha256(archive).hexdigest()), ("@@SETUP_SHA@@", lab.SETUP_PIN[1])):
        if marker not in html:
            raise ValueError("장비 안내에 배포 파일 지문이 없습니다.")
        html = html.replace(marker, pin)
    if re.search("@@[A-Z0-9_]+@@", html):
        raise ValueError("장비 안내에 남은 변수를 확인하세요.")
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", html, flags=re.DOTALL)
        digest = b64encode(sha256(block.encode()).digest()).decode()
        if f"{tag}-src 'sha256-{digest}'" not in html:
            raise ValueError(f"오프라인 안내 화면의 {tag} 무결성 설정을 확인하세요.")
    with transport.regular(ROOT / GUIDE) as source:
        guide = source.read()
    if lab.RELEASE.encode() not in guide or lab.RELEASE not in html:
        raise ValueError("교안과 안내 화면의 배포 버전을 확인하세요.")
    return {"START.html": html.encode(), "GUIDE.md": guide, "operations/Ubuntu-Lab.pyz": archive}


def assemble(operations, staged):
    transport.pack(operations, staged, resources=resources(), originals=ORIGINALS)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--operations", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    target = args.output or args.check
    try:
        print(transport.build(args.operations, target, check=args.check is not None, assemble=assemble), target.name)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    main()
