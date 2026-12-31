"""Check the standalone read-only audit on a private Ubuntu filesystem, with no network."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
import prebuilt_audit_trial as samples
import check_first_class_builds as trial
from scripts import build_prebuilt_audit as builder
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

ERROR = "Ubuntu 대조 도구, 시험 원본 또는 결과를 확인하세요."
CHECK = r"""
from hashlib import sha256
from io import BytesIO
import json, os, platform, stat, subprocess, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert platform.freedesktop_os_release()["VERSION_ID"] == "24.04"
assert platform.machine() == "x86_64" and os.getuid() == os.geteuid() == 1000
assert not os.path.lexists("/var/run/docker.sock") and len(Path("/proc/net/route").read_text().splitlines()) == 1
assert {p.name for p in Path("/sys/class/net").iterdir() if p.is_dir() and int((p/"flags").read_text(),16)&1} == {"lo"}
os.umask(0o077)
pin, edition = sys.argv[1:]
blob = sys.stdin.buffer.read(64 << 20)
assert 0 < len(blob) < 64 << 20 and sha256(blob).hexdigest() == pin
with TemporaryDirectory(dir="/tmp") as name:
    work = Path(name)
    root, cli = work / "offline", work / "Autograde-Check-Web.pyz"
    with ZipFile(BytesIO(blob)) as package:
        assert sum(i.file_size for i in package.infolist()) < 64 << 20
        for entry in package.namelist():
            path = work / entry
            assert entry == cli.name or path.is_relative_to(root) and ".." not in Path(entry).parts
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(package.read(entry))

    def manifest():
        return {path: (s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
                for path in work.rglob("*") if (s := path.lstat())}

    def call(variant, deny=None, text=False, location=root):
        before = manifest()
        run = subprocess.run([sys.executable, "-ISB", cli, "--root", location, "--edition", variant,
                              *([] if text else ["--json"])], cwd=work, capture_output=True, timeout=120)
        assert run.returncode == int(bool(deny)) and not run.stderr and before == manifest()
        assert os.fsencode(work) not in run.stdout and 0 < len(run.stdout) < 8192
        if text:
            assert "103개".encode() in run.stdout and "별도로".encode() in run.stdout
            return
        reply = json.loads(run.stdout)
        assert reply["production_approved"] is False and reply["ok"] == (deny is None)
        if deny:
            assert reply["stage"] == deny
        return reply

    ok = call(edition)
    call(edition, text=True)
    call("google" if edition=="standard" else "standard", "source")
    call(edition, "location", location=work)
    marker = root/"run/upgrade.json"
    marker.touch()
    call(edition, "busy")
    marker.unlink()
    file = root/"source/web/.next/server/app/student/page.js"
    original = file.read_bytes()
    file.write_bytes(original + b" ")
    call(edition, "web")
    file.write_bytes(original)
    assert call(edition) == ok
assert not os.path.lexists(name)
print(json.dumps(ok, sort_keys=True))
"""


def execute(work, media, tool, edition):
    engine = trial.runner.profile.engine
    host = engine.Engine(engine.stamp(work), "amd64")
    _require(engine.image(work, host) == trial.IMAGE, ERROR)
    data = BytesIO()
    with samples.fixture(media, edition) as root:
        with ZipFile(data, "w") as members:
            members.writestr(builder.NAME, tool)
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    members.writestr("offline/" + path.relative_to(root).as_posix(), _read(path, 32 << 20))
            # The empty run directory is part of the expected installation.
            members.writestr("offline/run/.fixture", b"no service")
    _require(not root.exists() and 0 < data.tell() < 64 << 20, ERROR)
    raw = data.getvalue()
    with host.container(trial.IMAGE, "python3.12", "-ISB", "-c", CHECK, sha256(raw).hexdigest(),
                        edition, readonly=True) as job:
        proc = subprocess.run([*host.command, "start", "-ai", job], input=raw, env=host.env, cwd="/",
                              capture_output=True, timeout=850)
        _require(proc.returncode == 0 and not proc.stderr and 0 < len(proc.stdout) < 8192, ERROR)
    return proc.stdout


def run(media, tool, output, work=None):
    _require(media.resolve(strict=True) == media and output.resolve() == output
             and tool.name == builder.NAME and output != tool, ERROR)
    app = _read(tool, 1 << 20)
    _require(app == builder.assemble(media), ERROR)
    if work:
        _require(not os.path.lexists(output) and not output.is_relative_to(media)
                 and output.parent.resolve(strict=True) == output.parent, ERROR)
        original = trial.runner.profile.trusted(work)
    answers = {}
    for edition, profile in builder.profiles(media).items():
        _require(len(profile["files"]) == 103, ERROR)
        answers[edition] = dict(ok=True, release=builder.RELEASE, edition=edition, status="files-match",
                                source_files=480, python_files=308, web_files=103, runtime_verified=False,
                                web_payload_sha256=profile["payload_sha256"], production_approved=False)
        if work:
            raw = execute(work, media, app, edition)
            _require(raw == (json.dumps(answers[edition], sort_keys=True) + "\n").encode(), ERROR)
            print(edition, "Ubuntu CLI: checked", flush=True)
    record = dict(passed=True, synthetic=True, installed_code_executed=False, emulated=True,
                  ubuntu="24.04", cpu="amd64", image=trial.IMAGE, cli_sha256=sha256(app).hexdigest(),
                  trial_sha256=sha256(CHECK.encode()).hexdigest(), results=answers, service_started=False,
                  production_approved=False, readonly_container=True, temporary_removed=True, network=False,
                  per_edition=dict(text=True, json=True, refused=["wrong_edition", "wrong_root", "upgrade", "changed_js"]))
    saved = (json.dumps(record, sort_keys=True, indent=2) + "\n").encode()
    if work:
        _require(original == trial.runner.profile.trusted(work) and _read(tool, 1 << 20) == app, ERROR)
        _write(output, saved)
    _require(_read(output, 16384) == saved, ERROR)
    print("checked", sha256(saved).hexdigest())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "tool", "work", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=name != "work")
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0, ERROR)
    os.umask(0o077)
    run(**vars(parser.parse_args()))
