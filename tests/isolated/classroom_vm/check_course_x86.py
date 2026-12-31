"""Exercise exactly one reviewed offline Ubuntu handout on a disposable x86-64 server.

Run with python3.12 -ISB. Uses the private, previously verified TCG builder only.
The guest has loopback, its own Docker engine and a read-only input device.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_field_trial as field
import fresh_node24 as runner
from scripts import build_publication_handoff as kits
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run, verified_builds
from scripts.portal_installer.field_report import image
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import COURSE, resolve

lesson = field._private_module("check_publication_lesson")
lesson.base.ARCH = "amd64"
PROFILE = resolve(COURSE)
SOURCE = "98669d5bb27d672cfdfe63ac6ca998593862733b20cbd3edf9ef2ad2b0a9837b"
ERROR = "Check the Ubuntu x86-64 inputs, lesson report and clean shutdown."
TRIAL = b"""#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME"
test "$(id -u)" = 1000
test "$(uname -m)" = x86_64
test "$(dpkg --print-architecture)" = amd64
test "$(ls /sys/class/net)" = lo
grep -qx 'VERSION_ID="24.04"' /etc/os-release
grep -qx 0-1 /sys/devices/system/cpu/online
test "$(node -p 'process.arch')" = x64
node --version
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
tar -xf /dev/vdc --no-same-owner
sha256sum --strict -c SHA256SUMS
echo 'AG-START'
python3.12 -ISB ubuntu_course_preflight.py --archive Autograde-Classroom-*.zip --json > preflight.json || test $? = 1
python3.12 -ISB -c 'import json; r=json.load(open("preflight.json")); print("AG-READINESS", ",".join(c["id"] for c in r["checks"] if c["status"]!="pass") or "ready")'
python3.12 -ISB offline_install_guest.py
sync
echo FINISHED
"""


def guest(edition):
    _require(edition in kits.EDITIONS, ERROR)
    source = lesson.guest(release=COURSE)
    _require(sha256(source).hexdigest() == SOURCE, ERROR)
    old, new = [image(a).split("@sha256:")[1] for a in ("arm64", "amd64")]
    code = source.decode()
    # Only the QA client uses longer waits. Keep the installed product and its deadlines intact.
    for before, after in ((old, new), (old[:16] + "@sha256:", new[:16] + "@sha256:"),
                          ("timeout=760", "timeout=3600"), ("timeout=850", "timeout=2100"),
                          ("timeout=30,", "timeout=90,"), ("[], [], 25)", "[], [], 90)"),
                          ("monotonic() + 270", "monotonic() + 900"), ("monotonic() + 240", "monotonic() + 900"),
                          ('if edition == "standard":', f'if edition == "{edition}":'),
                          ('grader_registered=edition == "standard"', 'grader_registered=True'),
                          ('results = {key: check(key) for key in ("standard", "google")}',
                           f'results = {{"{edition}": check("{edition}")}}'),
                          ('operator_zip="both"', f'operator_zip="{edition}"')):
        code = lesson.change(code, before, after)
    code = code.replace("arm64", "amd64").replace("aarch64", "x86_64").replace("ARM64", "AMD64")
    _require(old[:16] not in code and new in code and "x86_64" in code, ERROR)
    compile(code, "offline_install_guest.py", "exec", dont_inherit=True)
    return code.encode()


def catalog(media):
    folder = media / PROFILE.catalog
    raw = _read(folder / "delivery.json", 65536)
    kits.shared._verify_catalog(folder, kits._approved_files(raw, PROFILE))
    return {ed: kits.trust._select(raw, kits.filename(ed, "amd64", release=COURSE), "institution")
            for ed in kits.EDITIONS}


def expected(rows, edition):
    pins = {r["name"]: r["sha256"] for r in rows.values()}
    obj = lesson.expected(pins, PROFILE.installer, kits.installer.PINS["amd64"], release=COURSE)
    row = obj["editions"][edition]
    row["grader_registered"] = True  # Each edition starts on an independent empty engine.
    return dict(obj, operator_zip=edition, editions={edition: row})


def stage(media, edition, row, files, path):
    with BytesIO() as stream, tarfile.open(path, "x") as disk:
        actual = kits.assemble(media, edition, "amd64", stream, release=COURSE)
        _require(actual == row and sha256(stream.getbuffer()).hexdigest() == row["sha256"], ERROR)
        stream.seek(0)
        lines = [row["sha256"] + "  " + row["name"]]
        lines.extend(sha256(data).hexdigest() + "  " + name for name, data in files.items())
        members = {row["name"]: stream, **{name: BytesIO(data) for name, data in files.items()},
                   "SHA256SUMS": BytesIO(("\n".join(lines) + "\n").encode())}
        for name, data in members.items():
            item = tarfile.TarInfo(name)
            item.size, item.mode = data.getbuffer().nbytes, 0o600
            disk.addfile(item, data)


def canonical(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True).encode()


def collect(home, edition, row, files, proof):
    raw = _read(home / "report.raw", 4 << 20)
    transcript = _read(home / "guest.log", 2 << 20)
    lines = transcript.decode().splitlines()
    block = canonical(proof)
    start = 1 << 20
    _require(len(raw) == 4 << 20 and re.fullmatch(rb"\d{10}\n", raw[:11])
             and not any(raw[11:start]) and raw[start:] == block.ljust((4 << 20) - start, b"\0"), ERROR)
    stages = ["SETUP", "PREFLIGHT", "INSTALLED", "GRADER", "ADMIN", "LESSON", "REHEARSAL", "VERIFIED"]
    events = ["AG-START", "AG-READINESS ready", *(f"AG-{s} {edition}" for s in stages),
              "AG-REPORT " + sha256(block).hexdigest(), "FINISHED", "[VM] trial result 0",
              "[VM] complete", "[VM] stopping engine"]
    _require(lines and lines[-1].endswith("reboot: Power down")
             and any(re.fullmatch(r"Linux \S+-generic x86_64", line) for line in lines)
             and any(line.startswith("QEMU emulator version ") for line in lines)
             and "linux/amd64" in lines and "v24.18.0" in lines
             and [line for line in lines if line.endswith(": OK")] == [k + ": OK" for k in (row["name"], *files)]
             and [s for s in lines if s in events or s.startswith(("AG-", "[VM] trial result"))] == events
             and "\n[VM] trial result 0\n0\n[VM] complete\n" in "\n".join(lines), ERROR)
    return sha256(transcript).hexdigest()


def execute(media, edition, output, work=None, node=None, *, verify=False):
    rows = catalog(media)
    proof = expected(rows, edition)
    files = {"offline_install_guest.py": guest(edition),
             "ubuntu_course_preflight.py": _read(ROOT / "scripts/ubuntu_course_preflight.py", 32768)}
    spec = {"ag-init": runner.profile.engine.init_script(), "assemble": runner.profile.assemble(), "ag-trial": TRIAL}
    data = dict(passed=True, synthetic=True, production_approved=False, physical_server=False, emulated=True,
                release=COURSE, edition=edition, cpu=runner.profile.CPU, vcpus=2, node="24.18.0",
                node_sha256=runner.NODE_PIN, report=proof, report_sha256=sha256(canonical(proof)).hexdigest(),
                inputs={k: sha256(v).hexdigest() for k, v in {**files, **spec}.items()}, preflight="ready")
    runner.check_profile()
    if not verify:
        _require(work and node and not output.is_relative_to(work.resolve(strict=True)), ERROR)
        runner.check_runtime(node)
        identity = runner.profile.trusted(work)
        with qa_run.attempt(output, media, preserve_busy=True) as (scratch, record):
            stage(media, edition, rows[edition], files, scratch / "input.tar")
            blob = _read(node, runner.NODE_SIZE)
            _require(sha256(blob).hexdigest() == runner.NODE_PIN, ERROR)
            for name, raw in {**spec, "node.tgz": blob}.items():
                _write(scratch / name, raw)
            print(f"Booting {edition} on offline Ubuntu 24.04 x86-64", flush=True)
            runner.profile.engine.system(work, scratch, [scratch / n for n in (*spec, "node.tgz", "input.tar")])
            digest = collect(scratch, edition, rows[edition], files, proof)
            _require(identity == runner.profile.trusted(work), ERROR)
            verified_builds.wait_idle(scratch)
            record.update(data, transcript_sha256=digest,
                          temporary_bytes=sum(p.stat().st_size for p in scratch.iterdir()))
    saved = _read(output / "verified.json", 32768)
    # The first standard run predated the hard-link and PATH checks. Keep that
    # exact historical record verifiable without allowing the old probe in new trials.
    if verify and edition == "standard" and sha256(saved).hexdigest() == (
            "162d9c4cd68539fd017e08a6361c42a63d4ad6df39ec26a85126a002ca4fa486"):
        data["inputs"]["ubuntu_course_preflight.py"] = (
            "ddac978c830f371fb80655dd0e273bd6028eddac341c23eec06fb6214530c632")
        print("Original standard probe verified. Check the revised preflight separately.")
    result = json.loads(saved)
    log = result["transcript_sha256"]
    size = result["temporary_bytes"]
    _require(type(size) is int and size > rows[edition]["size"] + runner.NODE_SIZE and re.fullmatch("[0-9a-f]{64}", log)
             and canonical(result) == canonical(dict(data, transcript_sha256=log, temporary_bytes=size))
             and canonical(json.loads(_read(output / "summary.json", 32768))) == canonical(dict(result, scratch_removed=True))
             and {p.name for p in output.iterdir()} == {"verified.json", "summary.json"}, ERROR)
    print(f"{edition} · {COURSE} · verified · scratch removed")


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    for key in ("media", "output", "work", "node"):
        cli.add_argument("--" + key, type=_cli_path, required=key in ("media", "output"))
    cli.add_argument("--edition", choices=kits.EDITIONS, required=True)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if (args.verify and (args.work or args.node)) or (not args.verify and not (args.work and args.node)):
        cli.error("Use --verify alone or supply both --work and --node")
    execute(**vars(args))
