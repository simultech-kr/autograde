"""Assemble an instructor-only Mac pilot without modifying either reviewed release."""
import argparse
import base64
import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WORKSHOP = ROOT / "examples/python-workshop"
COMMAND = ROOT / "scripts/ide/Start-Python-Class-Mac.command"
PREFIX = "Autograde-Python-Mac"
SCREENS = {
    "review": "61b06eea732255a7fa038a0026bc4bdc6bc8c043ead18b25308f05469957e2a9",
    "feedback": "271fca6249a7d15d6a7521acc1e0a9e7defd419c8a4d358a21395262053cfd9e",
    "result": "2f1bcc32b1a17b48227caa638c31413fe0724728016bcb819675ec62739f3ad3",
    "scores": "08f60bf489164795829f5a585f69da00452068f90e6779f58720da6d8255111b",
}


def guide():
    page = (WORKSHOP / "mac-showcase.html").read_text(encoding="utf-8")
    for tag, digest in SCREENS.items():
        data = (WORKSHOP / "mac-screens" / (tag + ".png")).read_bytes()
        field = "{{" + tag + "}}"
        if page.count(field) != 1 or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("모의 학생 화면과 승인한 자료가 일치하지 않습니다.")
        page = page.replace(field, base64.b64encode(data).decode("ascii"))
    if "{{" in page or "AK1-" in page:
        raise ValueError("시연 안내 파일을 확인하세요.")
    return page.encode("utf-8")


def entry(name, mode=0o600):
    info = zipfile.ZipInfo(PREFIX + "/" + name, date_time=(2026, 12, 16, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | mode) << 16
    return info


def archive_part(archive, file, name, digest):
    if file.is_symlink() or not file.is_file() or not 0 < file.stat().st_size < 700 << 20:
        raise ValueError("정상적인 로컬 ZIP을 지정하세요.")
    actual = hashlib.sha256()
    with file.open("rb") as source, archive.open(entry(name), "w") as target:
        while chunk := source.read(1 << 20):
            actual.update(chunk)
            target.write(chunk)
    if actual.hexdigest() != digest:
        raise ValueError(name + " 파일이 검증한 배포본과 다릅니다.")


def build(teacher, ide, destination):
    if os.path.lexists(destination):
        raise ValueError("출력 폴더는 새 경로로 지정하세요.")
    launcher = COMMAND.read_bytes()
    pins = dict(re.findall(r'^(CLASS|IDE) = "([a-f0-9]{64})"$', launcher.decode(), flags=re.M))
    if pins.keys() != {"CLASS", "IDE"}:
        raise ValueError("시작 파일의 검증값을 확인하세요.")
    html = guide()
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp) / "release"
        folder.mkdir(mode=0o700)
        result = folder / (PREFIX + ".zip")
        with zipfile.ZipFile(result, "x") as archive:
            archive.writestr(entry("START.html"), html)
            archive.writestr(entry(COMMAND.name, 0o700), launcher)
            archive_part(archive, teacher, "Autograde-Python-Class.zip", pins["CLASS"])
            archive_part(archive, ide, "Autograde IDE.app.zip", pins["IDE"])
        start = folder / "START.html"
        start.write_bytes(html)
        with (folder / "SHA256SUMS").open("x", encoding="ascii") as checks:
            for artifact in (result, start):
                with artifact.open("rb") as source:
                    checks.write(f"{hashlib.file_digest(source, 'sha256').hexdigest()}  {artifact.name}\n")
        folder.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("teacher", "ide", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        build(args.teacher, args.ide, args.output)
    except (ValueError, OSError) as error:
        parser.exit(1, f"패키지 생성 중단 · {error}\n")
