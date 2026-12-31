"""Rehearse the exact .63 verifier in a network-denied Mac process or an isolated Ubuntu container."""
from argparse import ArgumentParser
from hashlib import sha256
from inspect import getsource
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
import check_admin_verifier as host
import check_lookup_cli
from scripts import build_lookup_verifier as build
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read, _require


def guest():
    import platform
    import sys
    from hashlib import file_digest
    from pathlib import Path

    backend, release = sys.argv[1:]
    assert __debug__ and release == "R10.49.63" and os.getuid() == os.geteuid() != 0
    assert sys.version_info[:2] == (3, 12)
    root = Path.cwd()
    kits, tool, work = (root / k for k in ("kits", "tool", "work"))
    for folder in (kits, tool, work):
        folder.mkdir(mode=0o700)
    for file in root.glob("*.zip"):
        if file.name.startswith("Autograde-Compact-"):
            file.rename(work / file.name)
        else:
            name = ("Autograde-Classroom-R10.49.62" if file.name.startswith("Autograde-Classroom-") else file.stem)
            (kits / name).mkdir(mode=0o700)
            file.rename(kits / name / file.name)
    for name in ("trial.pub", "delivery.json.sig", "other.sig"):
        (root / name).rename(work / name)
    app = (root / "Autograde-Receive.pyz").rename(tool / "Autograde-Receive.pyz")
    result = exercise(kits, tool, work, (root / "test.pin").read_text("ascii"))
    with app.open("rb") as stream:
        result.update(tool_sha256=file_digest(stream, "sha256").hexdigest())
    result.update(release=release, cpu=platform.machine(), system=platform.system(), python=platform.python_version(),
                  backend=backend, network_blocked=True, publisher_verified=False)
    print(json.dumps(result, sort_keys=True))


def payload(media, tool):
    manifest = build.manifest()
    with TemporaryDirectory() as temp:
        work = Path(temp).resolve()
        pin, _ = host.sign(work, {"delivery.json": manifest, "other": build.base.manifest()})
        data = {k: _read(work / k, 4096) for k in ("trial.pub", "delivery.json.sig", "other.sig")}
    _require(not work.exists(), "Temporary signer cleanup failed")
    source = getsource(check_lookup_cli) + "\n" + getsource(guest) + "\nguest()\n"
    data.update({"trial.py": source.encode(), "test.pin": pin.encode("ascii"), build.CLI: _read(tool / build.CLI, 1 << 20)})
    for name in build.ARCHIVES:
        data[name] = _read(media / Path(name).stem / name, 24 << 20)
    prior = build.classroom.filename("ubuntu-amd64", "standard")
    data[prior] = _read(media / build.classroom.BASENAME / prior, 200 << 20)
    compact = "Autograde-Compact-google-macos-arm64.zip"
    data[compact] = build.classroom.server_files(media, "macos-arm64", "google")[compact]
    rows = {item["name"]: item["sha256"] for item in build.recipient.catalog(manifest)}
    for name in (*build.ARCHIVES, prior, compact):
        _require(sha256(data[name]).hexdigest() == rows[name], "Original ZIP changed")
    _require(data[build.CLI] == build.terminal(manifest), "CLI changed")
    return data


def run(media, tool, output, platform):
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
             and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0,
             "Use python3.12 -ISB and a regular account.")
    _require(not output.is_relative_to(media) and not output.is_relative_to(tool)
             and output.parent.resolve(strict=True) == output.parent and not os.path.lexists(output),
             "Use a new report path outside the inputs.")
    issued = build.build(media, tool, check=True)
    data = payload(media, tool)
    if platform == "macos":
        report = host.mac(data, version=build.recipient.VERSION)
        _require(report["system"] == "Darwin", "Mac process required")
    else:
        report = host.ubuntu(data, platform, version=build.recipient.VERSION)
        _require(report["system"] == "Linux" and report["prep_image_removed"], "Ubuntu trial required")
    _require(report["passed"] and report["inputs_unchanged"] and report["synthetic_signer"]
             and report["outcomes"]["verified"] == 5 and report["outcomes"]["signature"] == 4
             and report["tool_sha256"] == issued["sha256"][build.CLI]
             and report["release"] == issued["release"] and not report["production_approved"]
             and build.build(media, tool, check=True) == issued, "Recheck the CLI and trial data.")
    report.update(payload_bytes=sum(map(len, data.values())), manifest_sha256=build.recipient.PIN)
    receive._write(output, (json.dumps(report, indent=2, sort_keys=True) + "\n").encode())
    print(platform, report["tests"], report["cpu"])


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    for label in ("media", "tool", "output"):
        parser.add_argument("--" + label, type=_cli_path, required=True)
    parser.add_argument("--platform", choices=("macos", "arm64", "amd64"), required=True)
    os.umask(0o077)
    run(**vars(parser.parse_args()))
