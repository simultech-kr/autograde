"""Verify all six classroom ZIPs on an Apple Silicon Mac, without Docker.

Run with Python 3.12 -ISB. The reviewed source media must include the previous
operator tool for the mixed-release rejection. Only private test copies change.
"""

import json
import os
import platform
import subprocess
import sys
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_classroom55 as kit
from scripts.delivery_signature.verify import _digest, _regular, _require, _unique
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read

TEMPLATE = "d6989e4e390307d5381083f737c9e2dd549a8cc10172abbcd724724bcb58e0c8"
TARGETS = ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")
EDITIONS = ("standard", "google")
OPERATOR = "Autograde-Operate.pyz"


def previous_tool(media, current):
    previous = current.previous
    source = (
        media
        / f"Autograde-Intake-{previous.VERSION}"
        / f"Autograde-Server-Operations-{previous.VERSION}.zip"
    )
    files = kit.members(
        source,
        previous.OPERATOR_ZIP_PIN,
        {OPERATOR, "OPERATE.html", "README.md", "SHA256SUMS"},
        128 << 10,
    )
    _require(
        kit.digest(files[OPERATOR])
        == previous.OPERATIONS_PIN
        != current.OPERATIONS_PIN,
        "operator",
    )
    return files[OPERATOR]


def unpack(path, row, root, template, current):
    """Recheck the same open descriptor we extract. Never use archive paths as destinations."""
    target, edition = row["target"], row["edition"]
    cpu = target.split("-")[1]
    compact = f"server/Autograde-Compact-{edition}-{target}.zip"
    grader = f"grader/Autograde-Python-Grader-linux-{cpu}.pyz"
    names = sorted(
        {
            "START.html",
            "SHA256SUMS",
            "check.py",
            "classroom/START.html",
            grader,
            compact,
            "server/Autograde-Setup.pyz",
            "server/" + OPERATOR,
            "server/START.html",
            "server/NOTICES.txt",
            "server/README.md",
            "server/OPERATE.md",
            "server/OPERATE.html",
            "server/review.json",
            "server/SHA256SUMS",
            "seats/SHA256SUMS",
            "seats/START.html",
            f"seats/Autograde-Seats-{current.VERSION}.pyz",
        }
    )
    root.mkdir(mode=0o700)
    inventory = {}
    with _regular(path) as (stream, size):
        _require(
            0 < size == row["bytes"] <= 200 << 20
            and file_digest(stream, "sha256").hexdigest() == row["sha256"],
            "zip",
        )
        stream.seek(0)
        with ZipFile(stream) as archive:
            _require(archive.namelist() == names and not archive.comment, "inventory")
            for name, entry in zip(names, archive.infolist(), strict=True):
                limit = 150 if name == compact else 64 if name == grader else 2
                _require(
                    entry.orig_filename == name
                    and entry.external_attr == 0o100600 << 16
                    and entry.compress_type == ZIP_STORED
                    and not entry.flag_bits & 1
                    and 0 < entry.file_size == entry.compress_size <= limit << 20,
                    "format",
                )
                dest = root / name
                dest.parent.mkdir(mode=0o700, exist_ok=True)
                digest = sha256()
                with archive.open(entry) as source, receive._file(dest) as out:
                    while chunk := source.read(1 << 20):
                        digest.update(chunk)
                        out.write(chunk)
                    _require(out.tell() == entry.file_size, "size")
                inventory[name] = [entry.file_size, digest.hexdigest()]
    for prefix in ("server/", "seats/", ""):
        sums = "".join(
            f"{pin}  {name.removeprefix(prefix)}\n"
            for name, (_, pin) in inventory.items()
            if name.startswith(prefix) and name != prefix + "SHA256SUMS"
        )
        _require(_read(root / prefix / "SHA256SUMS", 4096) == sums.encode(), "sums")
    _require(
        inventory[grader][1] == kit.GRADERS[cpu]
        and inventory["server/" + OPERATOR][1] == current.OPERATIONS_PIN,
        "components",
    )
    image = f"docker.io/library/autograde-kit-python-312-{kit.IMAGES[cpu][:16]}@sha256:{kit.IMAGES[cpu]}"
    spec = {
        "target": target,
        "edition": edition,
        "release": current.VERSION,
        "grader": grader,
        "runner_image": image,
        "files": {
            k: v for k, v in inventory.items() if k not in ("SHA256SUMS", "check.py")
        },
    }
    checker = kit.pages.once(template, "SPEC = None", "SPEC = " + repr(spec)).encode()
    _require(_read(root / "check.py", 64 << 10) == checker, "template")
    return spec, checker


def exercise(root, spec, checker, old, opposite):
    from scripts.classroom55.check import failure

    home = root.parent
    empty = home / "empty"
    empty.mkdir(mode=0o700)
    # Only the absolute Python executable is needed. No real Docker context,
    # socket, daemon, proxy, PATH entries or user configuration are inherited.
    env = {
        "HOME": str(home),
        "TMPDIR": str(home),
        "PATH": str(empty),
        "LANG": "en_US.UTF-8",
        "DOCKER_HOST": "disabled",
    }
    target, edition = spec["target"], spec["edition"]
    results = {}

    def test(case, code, mode="--verify-only"):
        _require(
            mode == "--verify-only"
            or mode == "--check"
            and target.startswith("ubuntu-"),
            "mode",
        )
        _require(_read(root / "check.py", 64 << 10) == checker, "checker")
        child = subprocess.run(
            [sys.executable, "-ISB", root / "check.py", mode, "--json"],
            cwd=root,
            env=env,
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
        )
        expected = (
            {
                "ok": True,
                "code": code,
                "production_approved": False,
                "release": spec["release"],
                "edition": edition,
                "target": target,
                "runner_image": spec["runner_image"],
            }
            if code == "verified"
            else failure(code)
        )
        _require(
            child.returncode == int(code != "verified")
            and not child.stderr
            and len(child.stdout) <= 4096
            and json.loads(child.stdout, object_pairs_hook=_unique) == expected
            and child.stdout == (json.dumps(expected) + "\n").encode(),
            "response",
        )
        results[case] = code

    test("original", "verified")
    if target.startswith("ubuntu-"):
        test("wrong_host", "target", "--check")
    setup = root / "server/Autograde-Setup.pyz"
    blob = _read(setup, 128 << 10)
    setup.write_bytes(blob[:-1] + bytes([blob[-1] ^ 1]))
    test("same_size_damage", "files")
    setup.write_bytes(blob)
    # Preserve the original on the same filesystem. Only the scratch kit is mutated.
    saved = home / "saved"
    for case, member, replacement in (
        ("missing", "classroom/START.html", None),
        ("previous_operator", "server/" + OPERATOR, old),
        ("other_cpu_grader", spec["grader"], opposite),
    ):
        file = root / member
        file.rename(saved)
        if replacement is not None:
            receive._write(file, replacement)
        test(case, "files")
        file.unlink(missing_ok=True)
        saved.rename(file)
    for case, path in (("symbolic_link", setup), ("linked_directory", root / "seats")):
        path.rename(saved)
        path.symlink_to(saved)
        test(case, "files")
        path.unlink()
        saved.rename(path)
    os.link(setup, saved)
    test("hard_link", "files")
    saved.unlink()
    receive._write(root / "server/classroom.json", b"{}\n")
    test("restored_with_local_profile", "verified")
    return results


def run(kits, pin, media, output, number=55):
    current = kit.selected(number).release
    _require(
        sys.platform == "darwin"
        and platform.machine() == "arm64"
        and os.getuid() == os.geteuid() != 0
        and sys.version_info[:2] == (3, 12)
        and sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and __debug__,
        "runtime",
    )
    _require(
        kits.is_absolute()
        and kits.resolve(strict=True) == kits
        and output.is_absolute()
        and media.resolve(strict=True) == media
        and not output.is_relative_to(media)
        and _digest(pin),
        "paths",
    )
    kit.checked(kit.HERE / "check.py", TEMPLATE, 64 << 10)
    template = kit.checker_template(number)
    kit.checked(kits / "SHA256SUMS", pin, 4096)
    names = {
        f"Autograde-Classroom-{current.VERSION}-{edition}-{target}.zip"
        for target in TARGETS
        for edition in EDITIONS
    }
    listing = receive._directory(
        kits,
        names
        | {
            "SHA256SUMS",
            "manifest.json",
            "START.html",
            f"Autograde-Intake-{current.VERSION}.zip",
            current.UPDATE,
        },
    )
    records = {}
    with receive.destination(output, kits) as dest:
        # Read-only mode runs assemble + review_zip for each real package,
        # including all pinned upstream sources and the serialized ZIP metadata.
        checked = kit.build(media, kits, with_update=True, check=True, number=number)
        _require(checked["checked"] and checked["sums_sha256"] == pin, "release")
        old = previous_tool(media, current)
        for name in sorted(names):
            row = checked["files"][name]
            cpu = row["target"].split("-")[1]
            other = "arm64" if cpu == "amd64" else "amd64"
            with TemporaryDirectory(dir=dest, prefix="media-") as scratch:
                root = Path(scratch) / "수업 키트"
                spec, checker = unpack(kits / name, row, root, template, current)
                tests = exercise(root, spec, checker, old, kit.grader(media, other))
                records[name] = dict(
                    **row,
                    members=len(spec["files"]) + 2,
                    checker_sha256=kit.digest(checker),
                    other_grader_sha256=kit.GRADERS[other],
                    tests=tests,
                )
        _require(listing == receive._directory(kits, set(listing[1])), "changed")
        report = {
            "schema": f"autograde.classroom{number}.media.v1",
            "release": current.VERSION,
            "host": "macos-arm64",
            "python": "3.12",
            "sums_sha256": pin,
            "checker_template_sha256": kit.digest(template.encode()),
            "previous_operator_sha256": current.previous.OPERATIONS_PIN,
            "kits": records,
            "checks": sum(len(r["tests"]) for r in records.values()),
            "passed": True,
            "docker": False,
            "grading_executed": False,
            "server_started": False,
            "production_approved": False,
        }
        receive._write(
            dest / "media.json",
            (json.dumps(report, indent=2, sort_keys=True) + "\n").encode(),
        )
    return report["checks"]


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "점검 도구의 인수와 경로 형식을 확인하세요.\n")


if __name__ == "__main__":
    os.umask(0o077)
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--kits", type=Path, required=True)
    parser.add_argument("--release", type=int, choices=(55, 56, 57, 58, 59), default=55)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--media", type=_cli_path, default=ROOT.parent / "output")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        count = run(args.kits, args.sha256, args.media, args.output, args.release)
    except (Exception, KeyboardInterrupt):  # noqa: BLE001 - never emit contents of unchecked media
        parser.exit(
            1, "키트 검증 중단 · 원본, 지문, 실행 환경과 새 출력 폴더를 확인하세요.\n"
        )
    print(json.dumps({"passed": True, "checks": count, "production_approved": False}))
