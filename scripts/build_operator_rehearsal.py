"""Assemble the offline Ubuntu field rehearsal, independently of the school installer."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.build_classroom61 import common
from scripts.portal_installer import arm_cache, rehearsal as exam
from scripts.qa_files import _read, _cli_path


def artifacts(media):
    # No source tree traversal. Test only the server supplied in the operator ZIP.
    sources = {n: n for n in exam.DRIVER}
    sources.update({
        "__main__.py": "scripts/portal_installer/rehearsal.py",
        "institution_guard.py": "tests/isolated/institution_guard.py",
        **{n: n for n in ("scripts/classroom_trial.py", "scripts/portal_installer/arm_cache.py",
                         "scripts/portal_installer/rehearsal_report.py")},
    })
    files = {n: _read(ROOT / src, 1 << 20) for n, src in sources.items()}
    for name, raw in list(files.items()):
        compile(raw, name, "exec")
        for parent in Path(name).parents:
            if parent != Path("."):
                files[str(parent / "__init__.py")] = b""
    files.update(arm_cache.payload(media))
    files[exam.GRADER] = common.grader(media, "arm64")
    return files


def build(media):
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        for name, raw in sorted(artifacts(media).items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            z.writestr(info, raw, compress_type=ZIP_DEFLATED if name.endswith(".py") else ZIP_STORED)
    raw = buf.getvalue()
    exam.payload(raw)
    return raw


CHECKER = "Autograde-Check.pyz"
PIN = "b35a27437c020aea67b4b52bfc78b26e93a1664482ea16201f55323ef224849f"
OPERATORS = "Autograde-Portal-Python-58b007f9d7f6"


def guide():
    text = _read(ROOT / "scripts/portal_installer/ubuntu.html", 1 << 16).decode()
    parts = {"VERIFY": "--verify-only", "CHECK": "--check", "RUN": "--run --output result-",
             "REPORT": "--verify-report result-"}
    for key, mode in parts.items():
        lines = []
        for ed in exam.PINS:
            start = f"python3.12 -ISB {CHECKER} --archive Autograde-Portal-{ed}.zip "
            command = start + mode + (ed if mode.endswith("-") else "")
            if key == "RUN":
                lines.extend([f'<code class="{ed} reuse">{command}</code>',
                              f'<code class="{ed} register">{command} --install-grader</code>'])
            else:
                lines.append(f'<code class="{ed}">{command}</code>')
        text = text.replace(f"@{key}@", "\n".join(lines))
    return text.replace("@KIT@", PIN).encode()


def _metadata():
    page = guide()
    return {"START.html": page,
            "SHA256SUMS": f"{PIN}  {CHECKER}\n{sha256(page).hexdigest()}  START.html\n".encode()}


def publish(directory, raw):
    if (sha256(raw).hexdigest() != PIN or directory.parent.resolve(strict=True) != directory.parent
            or os.path.lexists(directory)):
        raise ValueError("Use the tested checker and a new destination")
    directory.mkdir(mode=0o700)
    for name, data in {CHECKER: raw, **_metadata()}.items():
        with (directory / name).open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())


def verify(directory, operators):
    checker = directory / CHECKER
    if (sha256(_read(checker, 180 << 20)).hexdigest() != PIN
            or any(_read(directory / name, 1 << 16) != data for name, data in _metadata().items())):
        raise ValueError("Check the original checker and operator guide")
    for ed, expected in exam.PINS.items():
        archive = operators / f"Autograde-Portal-{ed}.zip"
        if sha256(_read(archive, 34 << 20)).hexdigest() != expected:
            raise ValueError("Wrong edition")
        subprocess.run([sys.executable, "-ISB", checker, "--archive", archive, "--verify-only"], check=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path, help="New directory for the checker and guide")
    mode.add_argument("--verify", type=_cli_path, help="Verify existing kit and both ZIPs, without rebuilding")
    args = parser.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site):
        parser.error("Use python3.12 -ISB")
    os.umask(0o077)
    if args.output:
        publish(args.output, build(args.media))
    verify(args.output or args.verify, args.media / OPERATORS)
    print(PIN, " ", CHECKER, sep="")


if __name__ == "__main__":
    main()
