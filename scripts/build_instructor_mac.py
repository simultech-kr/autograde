"""Build a pinned Mac instructor trial with its semester catalog and isolated classroom."""
from __future__ import annotations
import argparse
from hashlib import sha256, file_digest
import json
import io
import os
from pathlib import Path
import plistlib
import platform
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "ide/instructor-mac"
BRIDGE = runpy.run_path(str(SOURCE / "Classroom.py"))
APP_NAME = "Autograde Class.app"
ARCHIVE = "Autograde-Class-Mac-arm64.zip"
LAB = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
SEMESTER = "81455d46adc91bc499dbf80dab31f91f17cc1c9f15df6bb6192c5d85384594a6"
ARCHIVED_LIBRARY = "2cbbb2156c7a65e42d78209c0532de4544fdd523631174d97c009ef3cba31196"
SCHEDULE_LIBRARY = "927ed27e31b1e68df3dfb548a6cdb30e83a17c240b4df942179e1d09bbea3914"
REVISION_LIBRARY = "99a59cbae994e1a02d77ca8be951e4226fb874a28154be843e03e0b3aba09640"
LATEST = "R10.23"
STUDENT = {
    "01-studio": "437b02ab212d197f202e51aae428bab14061e0fd4ab35be83095339437cea9c0",
    "02-signal": "ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e",
    "03-route": "80976cef81749936ca6a33de1ebd07a80fba4a49b5ff8c79f693823ca5512446",
    "04-votes": "b649ae14424d6c99c582e550503dd381f44afc879b3dbc77e1c7e244f3f52b65",
}
SWIFT_FILES = ["Preflight.swift", "Session.swift", "Instructor.swift", "Window.swift"]
RELEASES = {
    "R10.18": {key: BRIDGE[key] for key in ("TEACHER", "IDE", "CDHASH")},
    "R10.19": {
        "TEACHER": "9eb9c0ba477cb9d3dc24fe162b3fe8b138d3db4aaf86431d9bb0fdda02cc53f6",
        "IDE": "8b78a91cad94e66306e0d20e08d3149f80a28619cbd78747e71206deb46d289b",
        "CDHASH": "3a6dfd72af1e325d7cbffc60a620609e3b3e460352d8f6687f9308e1061eeb99",
    },
    "R10.20": {
        "TEACHER": "b583bde251c4b29d941e1abce30ea7a6ae06c2b5990112b41ea583a6535c51d1",
        "IDE": "3d64528ba9e554093b299aa1f8bc0ce93071e28767bae046ab530206d7aaff07",
        "CDHASH": "7c563c7791f77695d08f9cb1df2be14ce54d92f1a8609a0e00f4a3285acfc5fa",
    },
    "R10.21": {
        "TEACHER": "94769647cc9eee13eca8f5b8aae80f6844ce077d94dbc24df720b4ab4c806e1a",
        "IDE": "3d64528ba9e554093b299aa1f8bc0ce93071e28767bae046ab530206d7aaff07",
        "CDHASH": "7c563c7791f77695d08f9cb1df2be14ce54d92f1a8609a0e00f4a3285acfc5fa",
    },
    "R10.22": {
        "TEACHER": "23d66ecc59e51f8dc4e06b054ddd9ddb28bb381a8117f8b1a49c01f57f9e1f03",
        "IDE": "3d64528ba9e554093b299aa1f8bc0ce93071e28767bae046ab530206d7aaff07",
        "CDHASH": "7c563c7791f77695d08f9cb1df2be14ce54d92f1a8609a0e00f4a3285acfc5fa",
    },
    "R10.23": {
        "TEACHER": "5c2bd80cff51e23578d93063ae015392d9889c2e6031a913b1984afebb883425",
        "IDE": "3d64528ba9e554093b299aa1f8bc0ce93071e28767bae046ab530206d7aaff07",
        "CDHASH": "7c563c7791f77695d08f9cb1df2be14ce54d92f1a8609a0e00f4a3285acfc5fa",
    },
}


def require(valid, detail):
    if not valid:
        raise ValueError(detail)


def release_pins(release):
    """Refuse incomplete profiles before staging or generating an executable helper."""
    require(release in RELEASES, "Unsupported release")
    pins = RELEASES[release]
    require(set(pins) == {"TEACHER", "IDE", "CDHASH"} and
            all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                for value in pins.values()), "Incomplete release profile")
    return pins


def digest(file):
    with file.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def copy_media(file, dest, pin):
    require(file.is_file() and not file.is_symlink() and file.resolve() == file.absolute()
            and 0 < file.stat().st_size < 700 << 20, file.name)
    with file.open("rb") as source, dest.open("xb") as output:
        shutil.copyfileobj(source, output)
    require(digest(dest) == pin, file.name + " digest mismatch")


def read_lab(archive):
    with zipfile.ZipFile(archive) as z:
        member, = z.infolist()
        require(member.filename == "Autograde-Python-Lab.html" and member.file_size < 24 << 20, "student ZIP")
        return z.read(member)


def catalog(resources, semester):
    # Authenticate the immutable course pack before opening it. Extract only the
    # catalog and its per-role downloads. No data-driven extraction paths.
    require(not semester.is_symlink() and semester.is_file() and 0 < semester.stat().st_size <= 80 << 20,
            "semester archive")
    with semester.open("rb") as source:
        payload = source.read((80 << 20) + 1)
    require(sha256(payload).hexdigest() == SEMESTER, "semester digest mismatch")
    slugs = [*STUDENT, "05-labels", "06-attendance", "07-ranking", "08-grid", "09-undo", "10-summary"]
    names = ["instructor/START.html", *[f"instructor/{slug}-all.zip" for slug in slugs],
             *[f"student/Autograde-Python-{slug}.zip" for slug in slugs]]
    with zipfile.ZipFile(io.BytesIO(payload)) as bundle:
        require(sorted(bundle.namelist()) == sorted([*names, "README.md", "SHA256SUMS"]), "semester files")
        for name in names:
            path = resources / "Semester" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(bundle.read(name))
            if name.startswith("student/"):
                read_lab(path)


def classroom_source(release):
    """Embed immutable release IDs in the helper before hashing it for the native launcher."""
    raw = (SOURCE / "Classroom.py").read_bytes()
    for key, digest in release_pins(release).items():
        old = f'{key} = "{BRIDGE[key]}"'.encode()
        require(raw.count(old) == 1, "Unexpected classroom media constants")
        raw = raw.replace(old, f'{key} = "{digest}"'.encode())
    return raw


def library_source(release, legacy_library=None):
    """Keep the archived, pre-scheduling builds byte-identical. Never import supplied code."""
    release_pins(release)
    expected = {"R10.21": SCHEDULE_LIBRARY, "R10.22": REVISION_LIBRARY,
                "R10.23": REVISION_LIBRARY}.get(release, ARCHIVED_LIBRARY)
    archived = expected != REVISION_LIBRARY
    require(legacy_library is None or archived, "Only archived releases accept --legacy-library")
    require(not archived or legacy_library is not None,
            "Supply --legacy-library from the original app's Contents/Resources/Library.py")
    path = legacy_library if archived else SOURCE / "Library.py"
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 65536,
            "Expected a regular Library.py file")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected,
            "Library.py does not match the reviewed release")
    return raw


def materials(resources, student, semester, *, release, library):
    catalog(resources, semester)
    # Check the four labs used by the quick-start controls against the review
    # of their standalone exports as well. Ship one copy per student ZIP.
    for slug, pin in STUDENT.items():
        name = f"Autograde-Python-{slug}.zip"
        require(digest(resources / "Semester/student" / name) == pin, name)
        page = ('<!doctype html><html lang="ko"><meta charset="utf-8">'
                '<meta http-equiv="Content-Security-Policy" content="default-src \'none\';base-uri \'none\';form-action \'none\'">'
                f'<meta http-equiv="refresh" content="0;url=Lab.html#{slug}">'
                f'<title>Python 실습</title><a href="Lab.html#{slug}">연습 화면 열기</a></html>')
        (resources / (slug + ".html")).write_text(page, encoding="utf-8")
    name = "Autograde-Python-Lab.zip"
    copy_media(student / name, resources / name, LAB)
    (resources / "Lab.html").write_bytes(read_lab(resources / name))
    (resources / name).unlink()
    showcase = runpy.run_path(str(ROOT / "scripts/build_python_mac_showcase.py"))
    guide = runpy.run_path(str(SOURCE / "guide.py"))["adapt"](showcase["guide"](), release=release)
    (resources / "START.html").write_bytes(guide)
    (resources / "Classroom.py").write_bytes(classroom_source(release))
    (resources / "Library.py").write_bytes(library)
    return {file.relative_to(resources).as_posix(): digest(file)
            for file in sorted(resources.rglob("*")) if file.is_file()}


def generate_swift(hashes, path, *, release="R10.18"):
    lines = ['enum Reviewed {', f'    static let code = "{release_pins(release)["CDHASH"]}"',
             "    static let hashes: [String:String] = ["]
    for name, value in sorted(hashes.items()):
        lines.append(f"        {json.dumps(name)}: {json.dumps(value)},")
    path.write_text("\n".join([*lines, "    ]", "}", ""]), encoding="utf-8")


def build(teacher, ide, student, semester, output, *, release=LATEST, legacy_library=None):
    pins = release_pins(release)
    library = library_source(release, legacy_library)
    version = release.removeprefix("R")
    require(sys.platform == "darwin" and platform.machine() == "arm64", "Apple Silicon Mac required")
    require(not os.path.lexists(output) and output.parent.is_dir(), "Use a new output directory")
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as staging:
        temp = Path(staging)
        final = temp / "release"
        final.mkdir(mode=0o700)
        app = temp / APP_NAME
        resources = app / "Contents/Resources"
        resources.mkdir(parents=True)
        mac = app / "Contents/MacOS"
        mac.mkdir()
        info = dict(CFBundleName="Autograde Class", CFBundleDisplayName="Autograde Class",
                    CFBundleIdentifier="info.cbchoi.autograde.class", CFBundleExecutable="AutogradeClass",
                    CFBundleShortVersionString=version + ".0", CFBundleVersion=version.replace(".", ""), CFBundlePackageType="APPL",
                    CFBundleIconFile="Class.icns", CFBundleDevelopmentRegion="ko", LSMinimumSystemVersion="13.0",
                    LSApplicationCategoryType="public.app-category.education", NSHighResolutionCapable=True,
                    NSHumanReadableCopyright="Autograde Class · 교수자용 내부 시험판")
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        hashes = materials(resources, student, semester, release=release, library=library)
        swift = temp / "Reviewed.swift"
        generate_swift(hashes, swift, release=release)
        icon = temp / "Class.iconset"
        subprocess.run(["xcrun", "swift", SOURCE / "Icon.swift", icon], check=True)
        subprocess.run(["/usr/bin/iconutil", "-c", "icns", icon, "-o", resources / "Class.icns"], check=True)
        subprocess.run(["xcrun", "swiftc", "-target", "arm64-apple-macosx13.0", "-swift-version", "5", "-O",
                        "-warnings-as-errors", "-parse-as-library",
                        "-file-prefix-map", f"{SOURCE}=.", "-file-prefix-map", f"{temp}=.",
                        *[SOURCE / name for name in [*SWIFT_FILES, "Main.swift"]], swift,
                        "-o", mac / info["CFBundleExecutable"]], check=True)
        copy_media(teacher, resources / "Teacher.zip", pins["TEACHER"])
        copy_media(ide, resources / "IDE.zip", pins["IDE"])
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", "--options", "runtime",
                        "--timestamp=none", app], check=True)
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app], check=True)
        subprocess.run(["/usr/bin/ditto", "-c", "-k", "--norsrc", "--keepParent", app, final / ARCHIVE], check=True)
        shutil.copyfile(resources / "START.html", final / "START.html")
        sums = "".join(f"{digest(item)}  {item.name}\n" for item in sorted(final.iterdir()))
        (final / "SHA256SUMS").write_text(sums, encoding="ascii")
        require(not os.path.lexists(output), "Output already exists")
        final.rename(output)
        print(sums, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=RELEASES, default=LATEST)
    parser.add_argument("--legacy-library", type=Path, help="Original Library.py for R10.18–21 only")
    for key in ("teacher", "ide", "student", "semester", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    try:
        build(**vars(args))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Build failed · {error}\n")
