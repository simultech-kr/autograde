"""Assemble the reviewed Python classroom delivery, or verify it on a recipient PC.

The seven inputs are read by fixed names from one staging directory. No scans of
courses, gradebooks or working directories. Reuse the trusted pinned teaching
runtime reader and copy only reviewed public material to student/.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts import inspect_teaching_runtime as review
finally:
    sys.path.pop(0)

RELEASE = review.CLASSROOM
DOCS = Path(__file__).resolve().parents[1] / "docs/operations"
CHECKER = "operations/Autograde-Ubuntu.pyz"
# The original R10.49.11 handoff must still verify after the shared host
# checker gained support for feedback reports. Both builds pin the same ZIP.
ORIGINAL_4911_CHECKER = (84866, "3037f331ef0f377c1c24ed79e7cd43ca21fa38557e6bd7b04007becf43105bfe")
SUPPORT = {
    "instructor-only/Autograde-Cafe-Transfer-Trial-Instructor-Only.zip":
        (533252, "0f685e7b566e224e018bb97f1d51dd308d0aa635920ca18023e9f5e01b4640f0"),
    CHECKER:
        (86828, "55d4d5160b731668a1b5396f70f8bc9f4fcbf7d96688cf30a77d08d84b0f4b82"),
    f"room/Autograde-Field-{RELEASE}.zip":
        (13792662, "99811055d6694dba3eb987bb2f571c0ba48e0700e330e7c62d51714a6040b35d"),
}
TEACHER_FILES = ("START.html", "practice.html", "scores.html", "MAKE-LESSON.html",
                 "Autograde-Instructor-Python.zip")
CAFE_ZIP = "student/Autograde-Student-Cafe.zip"
STUDENT_FILES = {"student/Autograde-Student-Decimal.zip", CAFE_ZIP}


def inputs(root, *, delivered=False):
    """Authenticate all inputs before reading any compressed member."""
    result = {}
    manifest = {name: (size, pin) for name, size, pin in review.APPROVED_EDITIONS[RELEASE].values()}
    for name, (size, pin) in (manifest | SUPPORT).items():
        accepted = {(size, pin)}
        if name == CHECKER and RELEASE == "R10.49.11":
            accepted.add(ORIGINAL_4911_CHECKER)
        data = review.portal.kit._read(root / (name if delivered else Path(name).name), max(accepted)[0])
        if (len(data), sha256(data).hexdigest()) not in accepted:
            raise ValueError(f"원본 파일의 크기 또는 SHA-256을 확인하세요. {name}")
        result[name] = data
    return result


def files_for(root, *, delivered=False):
    files = inputs(root, delivered=delivered)
    names = review.APPROVED_EDITIONS[RELEASE]
    # Chrome opens a local HTML file even when the anchor requests download.
    # Keep one preview and ship its exact bytes as a single-file student ZIP.
    cafe = names["cafe"][0]
    files[CAFE_ZIP] = review.portal.delivery._pack_preview({Path(cafe).name: files[cafe]})
    with ZipFile(BytesIO(files[names["teaching"][0]])) as archive:
        if sorted(archive.namelist()) != sorted(TEACHER_FILES):
            raise ValueError("교수자 시연 파일 구성을 확인하세요.")
        for name in TEACHER_FILES:
            files["instructor-only/" + name] = archive.read(name)
    with ZipFile(BytesIO(files[names["institution"][0]])) as server:
        files["operations-guide.md"] = server.read("README.md")
        for edition in ("standard", "google"):
            for ext in ("json", "html"):
                key = f"{edition}/classroom-20.{ext}"
                files["checks/" + key] = server.read(key)
    files["START.html"] = Path(__file__).with_name("python_handoff.html").read_bytes()
    files["outage.html"] = Path(__file__).with_name("python_outage.html").read_bytes()
    guide = (DOCS / "python-handoff-1049-11.md").read_bytes()
    files["README.md"] = guide.replace(b"](python-r1049-11.md)", b"](operations-guide.md)")
    if {p for p in files if p.startswith("student/")} != STUDENT_FILES:
        raise ValueError("학생용 두 파일 외의 자료가 포함되어 있습니다.")
    return files


def finish(root, files):
    inventory, texts = review.inspect(root, RELEASE)
    texts["START.html"] = review.render(inventory, texts)
    texts["SHA256SUMS"] = checksums(texts)
    files.update({"review/" + name: data for name, data in texts.items()})
    files["SHA256SUMS"] = checksums(files)


def checksums(files):
    return "".join(f"{sha256(data).hexdigest()}  {key}\n" for key, data in sorted(files.items())).encode()


def handoff(source=None, output=None, check=None):
    validate = review.portal.kit.regular_path
    delivery = review.portal.delivery
    if check is not None:
        if source is not None or output is not None:
            raise ValueError("검증할 전달 폴더 하나만 지정하세요.")
        root = validate(check)
        files = files_for(root, delivered=True)
        finish(root, files)
        delivery._check_tree(root, files)
    else:
        if source is None or output is None:
            raise ValueError("원본 폴더와 새 출력 폴더를 지정하세요.")
        source, output = validate(source), validate(output)
        if os.path.lexists(output) or output.is_relative_to(source):
            raise ValueError("원본과 분리된 새 출력 폴더를 지정하세요.")
        files = files_for(source)
        with TemporaryDirectory(dir=output.parent) as temp:
            root = Path(temp).resolve() / "delivery"
            delivery._publish_tree(root, files)
            finish(root, files)
            delivery._publish_tree(root / "review", {k.removeprefix("review/"): v for k, v in files.items()
                                                   if k.startswith("review/")})
            with (root / "SHA256SUMS").open("xb") as out:
                out.write(files["SHA256SUMS"])
            delivery._check_tree(root, files)
            if os.path.lexists(output):
                raise ValueError("새 출력 폴더를 지정하세요.")
            root.rename(output)
    return sha256(files["SHA256SUMS"]).hexdigest()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--source", type=Path)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--check", type=Path)
    try:
        print(RELEASE, "· SHA256SUMS", handoff(**vars(cli.parse_args())))
    except (ValueError, KeyError, BadZipFile, OSError) as exc:
        cli.error(str(exc))
