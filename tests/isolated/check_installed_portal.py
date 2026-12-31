"""Compare the two stopped .50 Mac QA installs and test faults in a disposable copy."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.installed_portal import scan

SENTINEL = "internal-qa-must-not-appear"
BASE = ROOT / "build/installed50/mac"


def exercise(tool, folder, edition, output, code):
    command = [sys.executable, "-ISB", tool, "--installation", folder, "--edition", edition, "--output", output]
    run = subprocess.run(command, capture_output=True, timeout=90)
    assert run.returncode == code, (code, run.returncode, run.stderr[:200])
    assert SENTINEL.encode() not in run.stdout + run.stderr
    if code == 2:
        return
    assert {f.name for f in output.iterdir()} == {"report.json", "index.html"}
    assert output.stat().st_mode & 0o777 == 0o700
    for file in output.iterdir():
        assert file.stat().st_mode & 0o777 == 0o600
        text = file.read_text()
        assert not any(x in text for x in (SENTINEL, str(folder), str(ROOT), "/Users/"))
    data = json.loads((output / "report.json").read_bytes())
    assert data["edition"] == edition and data["target"] == "macos-arm64"
    assert data["passed"] == (code == 0) and data["production_approved"] is False and data["signed"] is False
    assert len(data["review"]) == 50 and data["redistribution_approved"] is False
    return data


def faults(tool, output):
    with ZipFile(tool) as archive:
        raw = archive.read("reference.json")
        assert sha256(raw).hexdigest() == scan.REFERENCE
    data = json.loads(raw)
    with TemporaryDirectory(dir=output) as temp:
        folder = Path(temp) / "copy"
        # Copy only the expected, already compared QA files, never config, accounts or data.
        for key in data["profiles"]["standard/macos-arm64"]:
            item = data["components"][key]
            if item.get("fallback"):
                continue
            for filename, (size, _) in item["files"].items():
                src, dest = BASE / "s" / filename, folder / filename
                assert src.resolve(strict=True) == src and src.stat().st_size == size and src.is_file()
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
        site, npm = folder / scan.SITE, folder / scan.NPM
        semver = npm / "next/dist/compiled/semver"
        for file in [semver / "index.js", next(site.glob("_cffi_backend*.so"))]:
            with file.open("r+b") as f:
                byte = f.read(1)
                f.seek(0)
                f.write(bytes([byte[0] ^ 1]))
        (semver / "LICENSE").unlink()
        (site / "autograde/__main__.py").write_text(SENTINEL)
        external = Path(temp) / SENTINEL
        external.write_text(SENTINEL)
        linked = npm / "client-only/index.js"
        linked.unlink()
        linked.symlink_to(external)
        (npm / SENTINEL).mkdir()
        (npm / SENTINEL / "private.txt").write_text(SENTINEL)
        (site / (SENTINEL + ".pth")).write_text("import sys;sys.exit(88)")
        (folder / "data").mkdir()
        (folder / "data" / SENTINEL).write_text(SENTINEL)
        bad = exercise(tool, folder, "standard", output / "fault", 1)
        differences = {c["name"]: [i["reason"] for i in c["issues"]] for c in bad["components"] if c["failed"]}
        assert differences == {"Next.js 내장 semver": ["missing", "content"], "cffi": ["content"],
                               "school-autograde": ["size"], "client-only": ["unsafe"]}, differences
        assert bad["unexpected"] == dict(source=0, python=1, npm=1)
        assert {c["id"] for c in bad["review"] if c["status"] == "difference"} == {
            "component-0043", "component-0198", "component-0261",
            next(c["id"] for c in bad["review"] if c["title"] == "cffi" and c["status"] == "difference")}
        assert external.read_text() == SENTINEL
        assert not (folder / "results").exists()
        exercise(tool, folder, "standard", folder / "results", 2)
        assert not (folder / "results").exists()
    return differences


def main():
    parser = ArgumentParser()
    parser.add_argument("--tool", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert sys.version_info[:2] == (3, 12) and __debug__ and scan.host() == "macos-arm64" and os.getuid()
    os.umask(0o077)
    tool, output = args.tool.absolute(), args.output.absolute()
    assert tool.is_file() and tool.resolve(strict=True) == tool and output.parent.resolve(strict=True) == output.parent
    assert not output.is_relative_to(BASE)
    output.mkdir(mode=0o700)
    results = {}
    for edition, count in [("standard", 13808), ("google", 14176)]:
        dest = output / edition
        data = exercise(tool, BASE / edition[0], edition, dest, 0)
        assert sum(c["files"] for c in data["components"]) == count
        assert set(data["absent_optional"]) == {"@emnapi/runtime", "@img/sharp-wasm32"}
        results[edition] = dict(files=count, components=len(data["components"]),
                                review=Counter(c["status"] for c in data["review"]),
                                report_sha256=sha256((dest / "report.json").read_bytes()).hexdigest())
    wrong = exercise(tool, BASE / "s", "google", output / "wrong", 1)
    assert any(c["failed"] for c in wrong["components"] if c["group"] == "python")
    before = (output / "standard/report.json").read_bytes()
    exercise(tool, BASE / "s", "standard", output / "standard", 2)
    assert before == (output / "standard/report.json").read_bytes()
    summary = dict(editions=results, checker_sha256=sha256(tool.read_bytes()).hexdigest(),
                   expected_differences=faults(tool, output), wrong_edition_rejected=True,
                   existing_preserved=True, internal_output_rejected=True,
                   python=sys.version.split()[0], production_approved=False)
    (output / "mac.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(results))


if __name__ == "__main__":
    main()
