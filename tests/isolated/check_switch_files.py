"""Run the standalone switch inspector with the exact .62 and .63 source lists.

Only synthetic program records are prepared. These are offline file checks,
not installation, real upgrades, or authority to open a classroom.
"""
from argparse import ArgumentParser
from hashlib import sha256
from inspect import getsource
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]
import check_admin_verifier as host
from scripts.institution_receiving import receive
from scripts.portal_update import lookup_release as current
from scripts.qa_files import _cli_path, _read, _require

CHECKER = ROOT / "scripts/check_portal_switch.py"


def guest():
    import fcntl
    import json
    import os
    import platform
    import shutil
    import subprocess
    import sys
    import tarfile
    from hashlib import sha256
    from pathlib import Path

    arch, release = sys.argv[1:]
    assert __debug__ and release == "R10.49.63" and sys.version_info[:2] == (3, 12)
    assert os.getuid() == os.geteuid() != 0
    if arch != "macos":
        assert platform.freedesktop_os_release()["VERSION_ID"] == "24.04"
        assert len(Path("/proc/net/route").read_text().splitlines()) == 1
        assert not Path("/var/run/docker.sock").exists()
    os.umask(0o077)
    program = Path("check_portal_switch.py").resolve(strict=True)
    pin = sha256(program.read_bytes()).hexdigest()
    observed = {}

    def invoke(root, status, edition, number):
        command = [sys.executable, "-ISB", program, "--root", root, "--json"]
        child = subprocess.run(command, capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
        value = json.loads(child.stdout)
        assert child.returncode == int(status != "installed") and not child.stderr
        assert not any(key in child.stdout for key in (b"private-test", b"student-marker", bytes(root)))
        assert value["status"] == status and value["may_start"] is False and value["data_verified"] is False
        if status == "installed":
            assert value["edition"] == edition and value["recorded_version"] == f"R10.49.{number}"
        else:
            assert value["recorded_version"] is None
        observed[status] = observed.get(status, 0) + 1

    sizes = {}
    for number in (62, 63):
        for edition in ("standard", "google"):
            name = f"{edition}-{number}"
            root = Path(name).absolute()
            root.mkdir()
            for directory in ("run", "data", "source", ".venv"):
                (root / directory).mkdir()
            lock = root / "run/supervisor.lock"
            lock.touch()
            data = root / "data/sentinel"
            data.write_bytes(b"student-marker")
            # The parent checks the entire ZIP and the individual server pin.
            prefix = "Autograde-Institution-Python/source/"
            with tarfile.open(name + ".tar.gz", "r:gz") as archive:
                index = ".autograde-source-manifest.json"
                raw = archive.extractfile(prefix + index).read()
                manifest = json.loads(raw)
                (root / "source" / index).write_bytes(raw)
                sizes[name] = len(manifest)
                for filename, digest in manifest.items():
                    assert not Path(filename).is_absolute() and ".." not in Path(filename).parts
                    asset = archive.getmember(prefix + filename)
                    assert asset.isfile() and 0 <= asset.size <= 16 << 20
                    content = archive.extractfile(asset).read()
                    assert sha256(content).hexdigest() == digest
                    path = root / "source" / filename
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)
            identifier = "private-test"
            profile = dict(schema="autograde.deployment.v1", deployment="institution", installation_id=identifier,
                           http_server="uvicorn-asgi", instructor_assignment_languages="python",
                           platform="macos" if arch == "macos" else "ubuntu", install_dir=str(root))
            if edition == "google":
                profile["google_client_enabled"] = True
            source_pin = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
            state = dict(source_manifest=manifest, release_id=identifier + "-" + source_pin[:16],
                         status="installed", web_runtime_sha256="0" * 64)
            (root / "deployment.json").write_text(json.dumps(profile))
            (root / "installation.json").write_text(json.dumps(state))
            invoke(root, "installed", edition, number)
            with lock.open("rb") as fd:
                fcntl.flock(fd, fcntl.LOCK_EX)
                invoke(root, "busy", edition, number)
            source = root / "source/README.md"
            prior = source.read_bytes()
            source.write_bytes(prior[:-1] + bytes([prior[-1] ^ 1]))
            invoke(root, "review", edition, number)
            source.write_bytes(prior)
            invoke(root, "installed", edition, number)
            assert data.read_bytes() == b"student-marker"
            shutil.rmtree(root)
    assert pin == sha256(program.read_bytes()).hexdigest()
    print(json.dumps(dict(system=platform.system(), cpu=platform.machine(), python=platform.python_version(),
                          passed=True, synthetic_installation=True, installed_server_tested=False,
                          release=release, production_approved=False, outcomes=observed,
                          verifier_sha256=pin, source_files=sizes), sort_keys=True))


def run(media, output, arch):
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0, "Use Python 3.12 -ISB")
    _require(not output.is_relative_to(media) and output.parent.resolve(strict=True) == output.parent
             and not os.path.lexists(output), "Use a new evidence path")
    data = {"trial.py": (getsource(guest) + "\nguest()\n").encode(),
            "check_portal_switch.py": _read(CHECKER, 32 << 10)}
    for number, spec in ((62, current.previous), (63, current)):
        source = media / Path(spec.UPDATE).stem / spec.UPDATE
        raw = _read(source, 24 << 20)
        _require(sha256(raw).hexdigest() == spec.DELIVERIES[spec.UPDATE], "Update archive changed")
        with ZipFile(BytesIO(raw)) as outer:
            for edition, pin in spec.ARCHIVES.items():
                packed = outer.read(f"server/{edition}.tar.gz")
                _require(sha256(packed).hexdigest() == pin, "Server archive changed")
                data[f"{edition}-{number}.tar.gz"] = packed
    report = (host.mac(data, version=current.VERSION) if arch == "macos"
              else host.ubuntu(data, arch, version=current.VERSION))
    _require(report["passed"] and report["outcomes"] == {"installed": 8, "review": 4, "busy": 4}
             and report["verifier_sha256"] == sha256(_read(CHECKER, 32 << 10)).hexdigest()
             and (arch == "macos" or report["prep_image_removed"]), "Check trial and original files")
    report.update(backend=arch, network_blocked=True)
    receive._write(output, (json.dumps(report, indent=2, sort_keys=True) + "\n").encode())
    print(arch, report["cpu"], report["outcomes"])


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--arch", required=True, choices=("macos", "amd64", "arm64"))
    os.umask(0o077)
    run(**vars(parser.parse_args()))
