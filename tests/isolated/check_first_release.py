"""Verify a trusted institution ZIP through the first class on a disposable HTTPS portal.

Requires the QA Python 3.12 environment, a primed npm cache, native Nginx,
Chrome and the local classroom grading image. No production endpoints.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _read, _regular, _require

DRIVER = "tests/isolated/check_first_course.py"
HARNESS = (DRIVER, "tests/isolated/first_course_server.py", "tests/isolated/classroom_https.py",
           "scripts/faculty_live.py")
CHECKS = (
    "fresh installation, first administrator MFA and new section",
    "separate instructor with access to the assigned section",
    "roster before activation, course opening and invitation",
    "membership changed after issuance, session rechecked and fresh code issued",
    "invited student registration, opt-in, verification and roster match",
    "enrollment count and scoped list, Python assignment setup and recheck",
    "Python practice, official submission and grade",
)
# Never publish authentication pages, user tables, activation links or a full browser viewport.
IMAGES = ("pending-375.png", "grant-1366.png", "assigned-1366.png", "hint-375.png", "result-1366.png")
LAB = "release/Autograde-Python-Lab.zip"
CONFIG = ("config/nginx-autograde-portal.conf.example", "config/nginx-autograde-next.locations.conf.example")
LIMIT = 34 << 20


def read_archive(archive, pin):
    match = re.fullmatch(r"Autograde-Portal-(standard|google)\.zip", archive.name)
    _require(archive.is_absolute() and match and re.fullmatch("[0-9a-f]{64}", pin), "Check archive name and SHA-256")
    raw = _read(archive, LIMIT)
    _require(sha256(raw).hexdigest() == pin, "Check the original archive and independently trusted SHA-256")
    edition = match.group(1)
    server = edition + ".tar.gz"
    with ZipFile(BytesIO(raw)) as z:
        _require(sorted(z.namelist()) == ["__main__.py", server] and z.getinfo(server).file_size <= 32 << 20,
                 "Unexpected operator ZIP entries")
        digest = sha256(z.read(server)).hexdigest()
    files = verified_server(BytesIO(raw), edition, digest)
    release = json.loads(files["RELEASE.json"])
    _require(release["modified"] is False and re.fullmatch("[0-9a-f]{40}", release["source_commit"]),
             "Use an unmodified release snapshot")
    return files, dict(edition=edition, source_commit=release["source_commit"], archive_sha256=pin,
                       server_sha256=digest, wheel_sha256=release["wheel_sha256"])


def packaged_files(files, wheel_sha):
    """Use the original wheel entries only after a complete comparison, including resources."""
    wheels = [n for n in files if n.startswith("source/release/") and n.endswith(".whl")]
    _require(len(wheels) == 1 and sha256(files[wheels[0]]).hexdigest() == wheel_sha, "Review packaged wheel")
    original = {n.removeprefix("source/src/"): v for n, v in files.items() if n.startswith("source/src/autograde/")}
    with ZipFile(BytesIO(files[wheels[0]])) as z:
        names = [n for n in z.namelist() if n.startswith("autograde/")]
        _require(len(names) == len(original) and set(names) == set(original)
                 and "autograde/__init__.py" in original, "Wheel inventory differs from server source")
        result = {}
        for name in names:
            _require(z.getinfo(name).file_size == len(original[name]) and z.read(name) == original[name],
                     "Wheel differs from server source")
            result["src/" + name] = z.read(name)
    for key, value in files.items():
        if key.startswith("source/"):
            rel = key.removeprefix("source/")
            if rel.startswith(("web/", "scripts/deploy/")) or rel in (*CONFIG, LAB):
                result[rel] = value
    _require(all(k in result for k in (*CONFIG, LAB, "web/package-lock.json", "web/package.json",
                                       "scripts/deploy/deploy.py", "scripts/deploy/deployment_config.py")),
             "Incomplete web, lab or deployment inputs")
    return result, len(names)


def _stage(folder, files):
    for key, raw in files.items():
        path = folder / key
        _require(not Path(key).is_absolute() and ".." not in Path(key).parts and "\\" not in key
                 and path.relative_to(folder).as_posix() == key, "Invalid trial path")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        _write(path, raw)


def _run(step, command, cwd, env):
    # Output may include account secrets. Capture only the driver's explicit success lines.
    print("QA · " + step, flush=True)
    with subprocess.Popen(command, cwd=cwd, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE if step == "classroom" else subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as proc:
        try:
            out, _ = proc.communicate(timeout=600)
        except BaseException:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(20)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
            raise
    if step == "classroom":
        passed = [ln.removeprefix("PASS · ") for ln in out.decode(errors="replace").splitlines()
                  if ln.startswith("PASS · ")]
        _require(not proc.returncode and passed == list(CHECKS),
                 f"Classroom stopped after {len(passed)} confirmed steps. Review the private QA directory.")
    else:
        _require(not proc.returncode, step + " failed. Check the local npm cache and Node.js version.")


def _screens(folder):
    shots = {}
    for name in IMAGES:
        data = _read(folder / name, 2 << 20)
        _require(data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
                 and data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"), "Invalid screenshot")
        shots[name] = data
    return shots


def run(archive, pin, output):
    _require(output.is_absolute() and not os.path.lexists(output) and not os.environ.get("DOCKER_HOST"),
             "Use a fresh absolute evidence path and a local Docker context")
    files, receipt = read_archive(archive, pin)
    source, count = packaged_files(files, receipt["wheel_sha256"])
    harness = {k: _read(ROOT / k, 1 << 20) for k in HARNESS}
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "USER", "LOGNAME", "TMPDIR", "DOCKER_CONTEXT",
                                    "DOCKER_CONFIG", "XDG_RUNTIME_DIR") if k in os.environ}
    env.update(NEXT_TELEMETRY_DISABLED="1", npm_config_offline="true", npm_config_userconfig=os.devnull,
               npm_config_audit="false", npm_config_fund="false")
    mac = sys.platform == "darwin"
    with qa_run.attempt(output, archive.parent, preserve_busy=mac, mac_classroom=mac) as (work, record):
        _stage(work, {**source, **harness})
        web, shots = work / "web", work / "screens"
        _run("npm ci", ["npm", "ci", "--offline", "--no-audit", "--no-fund"], web, env)
        _run("Next.js build", ["npm", "run", "build"], web, env)
        _require((web / ".next/BUILD_ID").is_file(), "Missing production web build")
        _run("classroom", [sys.executable, "-IB", work / DRIVER, "--web", web, "--evidence", shots,
                           "--start-flow"], work, env)
        _require(sha256(_read(archive, LIMIT)).hexdigest() == pin, "Archive changed during QA")
        for key, raw in {**source, **harness}.items():
            # Empty package markers are valid. _read deliberately rejects empty archives.
            with _regular(work / key) as (stream, size):
                _require(size == len(raw) and stream.read(size + 1) == raw, "Packaged inputs changed during QA: " + key)
        _require(all(_read(ROOT / k, 1 << 20) == v for k, v in harness.items()), "QA driver changed")
        images = _screens(shots)
        for name, raw in images.items():
            _write(output / name, raw)
            _require(_read(output / name, 2 << 20) == raw, "Review saved screenshots")
        record.update(receipt, synthetic=True, production_approved=False, passed=True, start_flow=True,
                      wheel_entries=count, next_build=True, local_https=True, google_signin=False,
                      checks=CHECKS, scores=[60, 100], previous_best=60,
                      harness_sha256={k: sha256(v).hexdigest() for k, v in harness.items()},
                      images={k: sha256(v).hexdigest() for k, v in images.items()})
    return json.loads(_read(output / "summary.json", 64 << 10))


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -IB as an unprivileged QA user")
    os.umask(0o077)
    result = run(args.archive, args.sha256, args.output)
    if result.get("busy_scratch"):
        raise SystemExit("수업 시험 통과 · 사용 중인 작업 폴더를 보존했습니다. 정리 상태를 확인하세요.")
    retained = result.get("retained_empty_directories", 0)
    print(f"PASS · {result['edition']} · {len(result['checks'])} steps · retained_empty_dirs={retained}")


if __name__ == "__main__":
    main()
