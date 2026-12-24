"""Install the shipped Ubuntu kit and grade a synthetic class without external networking.

Run on the QA host with Docker and the project dependencies. The student container
has no network interface except loopback. Its smoke checks see ephemeral TLS health
fixtures. Actual assignment, grading and export use a disposable host classroom.
Never point the trial at a live data directory or publish its local receipt as approval.
"""
from __future__ import annotations

import argparse
import base64
from datetime import date
import hashlib
from html import unescape
import http.client
import io
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
VERSION = json.loads((ROOT / "extensions/vscode/package.json").read_bytes())["version"]
ARCHIVE = f"Autograde-IDE-{VERSION}-linux-x64.tar.gz"
FILES = {ARCHIVE, ARCHIVE + ".sha256", "install-python-demo.sh", "START-HERE.md",
         "check-ubuntu-classroom.mjs", "check-linux-workbench.mjs", "trial.json"}
QA_PROFILE = runpy.run_path(str(HERE / "check-linux-workbench-container.py"))["QA_PROFILE"]
STUDENT = "990003"
QUESTIONS = ROOT / "src/autograde/workshops/python_bicycle/instructor"
LIMIT = 2 << 20
BOOT = r'''
set -euo pipefail
. /etc/os-release
test "$ID" = ubuntu && test "$(uname -m)" = x86_64 && test "$(id -u)" = 1000 || exit 1
export HOME="$(mktemp -d)" XDG_RUNTIME_DIR="$(mktemp -d)" NODE_EXTRA_CA_CERTS=/qa/test.pem
cd /trial
printf '%s  SHA256SUMS\n' "$2" | sha256sum --check --quiet -
sha256sum --check --quiet SHA256SUMS
cd "$HOME"
name="Autograde-IDE-$1-linux-x64"
tar -xzOf "/trial/$name.tar.gz" "$name/runtime/bin/node" > ./node
chmod 700 ./node
printf 'AG_SEAT {"ubuntu":"%s"}\n' "$PRETTY_NAME"
exec dbus-run-session -- xvfb-run -a -s '-screen 0 1440x900x24 -nolisten tcp' \
  timeout 500s ./node /qa/scripts/ide/python-trial-seat.cjs "$1"
'''


class TrialFailure(ValueError):
    """Only fixed messages with no classroom data."""


def require(value, why):
    if not value:
        raise TrialFailure(why)


def sha(file):
    require(not file.is_symlink() and file.is_file(), "missing file")
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inspect_inputs(folder, pin):
    sums = folder / "SHA256SUMS"
    require(sha(sums) == pin and sums.stat().st_size < 4096, "installer manifest")
    rows = {}
    for row in sums.read_text(encoding="ascii").splitlines():
        value, _, name = row.partition("  ")
        require(name in FILES and name not in rows and re.fullmatch("[a-f0-9]{64}", value), "manifest entry")
        rows[name] = value
    require(set(rows) == FILES and all(sha(folder / f) == h for f, h in rows.items()), "installer files")
    trial = json.loads((folder / "trial.json").read_bytes())
    require(trial["status"] == "unsigned-trial" and trial["platform"] == "linux-x64" and
            trial["archiveSha256"] == rows[ARCHIVE] and trial["extensionVersion"] == VERSION and
            re.fullmatch("[a-f0-9]{64}", trial["vsixSha256"]), "package identity")
    return trial


def write_trial_zip(folder, pin, output):
    """Publish only the exact student files that passed the isolated check."""
    prefix = output.stem
    require(output.suffix == ".zip" and re.fullmatch(r"Autograde-Ubuntu-[0-9A-Za-z.-]{1,60}", prefix)
            and not os.path.lexists(output), "choose a fresh Autograde-Ubuntu-*.zip")
    inspect_inputs(folder, pin)
    with (folder / "SHA256SUMS").open("rb") as stream:
        manifest = stream.read(4096)
    require(hashlib.sha256(manifest).hexdigest() == pin, "manifest changed")
    expected = {"SHA256SUMS": pin}
    for row in manifest.decode("ascii").splitlines():
        checksum, name = row.split("  ")
        expected[name] = checksum
    require(set(expected) == FILES | {"SHA256SUMS"}, "student file list")
    require(expected[ARCHIVE + ".sha256"] == hashlib.sha256(
        f"{expected[ARCHIVE]}  {ARCHIVE}\n".encode("ascii")).hexdigest(), "archive checksum file")
    # Fixed timestamps and Unix permissions. Keep the inner tarball compressed as is.
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        draft = Path(tmp) / output.name
        with zipfile.ZipFile(draft, "x") as bundle:
            for name in sorted(expected):
                file = folder / name
                require(file.is_file() and not file.is_symlink(), "student file changed")
                member = zipfile.ZipInfo(f"{prefix}/{name}")
                member.create_system = 3
                mode = 0o755 if name == "install-python-demo.sh" else 0o644
                member.external_attr = (stat.S_IFREG | mode) << 16
                member.file_size = file.stat().st_size
                with file.open("rb") as src, bundle.open(member, "w") as dst:
                    shutil.copyfileobj(src, dst, 1024**2)
        with zipfile.ZipFile(draft) as bundle:
            require(len(bundle.infolist()) == len(expected), "unexpected ZIP entry")
            for name, checksum in expected.items():
                with bundle.open(f"{prefix}/{name}") as stream:
                    require(hashlib.file_digest(stream, "sha256").hexdigest() == checksum, "student ZIP mismatch")
        # Do not replace any existing delivery, including a concurrent build.
        os.link(draft, output)


def test_files(folder):
    # The private key is short-lived and only visible through a private
    # scratch directory plus the isolated client's read-only mount.
    folder.chmod(0o755)
    dest = folder / "scripts/ide"
    dest.mkdir(parents=True)
    for file in ("check-linux-python-ux.cjs", "check-linux-practice.cjs",
                 "check-python-workshop.cjs", "python-trial-seat.cjs"):
        shutil.copyfile(HERE / file, dest / file)
    cases = folder / QUESTIONS.relative_to(ROOT)
    cases.mkdir(parents=True)
    for file in ("partial.py", "solution.py"):
        shutil.copyfile(QUESTIONS / file, cases / file)
    (folder / "tls.cnf").write_text("[req]\ndistinguished_name=dn\nx509_extensions=ext\n[dn]\n"
                                    "[ext]\nsubjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:TRUE\n")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-config", "tls.cnf", "-subj", "/CN=Local QA", "-keyout", "test.key", "-out", "test.pem"],
                   check=True, cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    for file in folder.rglob("*"):
        file.chmod(0o755 if file.is_dir() else 0o644)


def student_request(port, message):
    # The client cannot choose the upstream host or port; do not follow redirects.
    url, method = message["path"], message["method"]
    require(url.startswith("/v1/") and len(url) <= 4096 and method in {"GET", "POST", "PUT", "DELETE"},
            "unexpected API route")
    body = base64.b64decode(message["body"], validate=True)
    blocked = {"host", "connection", "content-length", "transfer-encoding", "upgrade", "expect", "proxy-authorization"}
    headers = {k: v for k, v in message["headers"].items() if k.lower() not in blocked}
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request(method, url, body or None, headers=headers)
        reply = conn.getresponse()
        data = reply.read(LIMIT + 1)
        require(len(data) <= LIMIT, "oversized demo response")
        return {"status": reply.status, "headers": {k: v for k, v in reply.getheaders() if k.lower() not in blocked},
                "body": base64.b64encode(data).decode()}
    finally:
        conn.close()


def exported(demo, session):
    web, _, key, teacher, *_ = session
    auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
    teacher_web = demo["Browser"](web, auth)
    path = f"/courses/{key}/instructor/semester-results"
    links = [unescape(url) for url in re.findall(r'href="([^"]+)"', teacher_web.request(path).decode())]

    def fetch(name):
        link = next(url for url in links if url.startswith(path + "/" + name + "?") and "scope=all" in url)
        return teacher_web.request(link)

    with zipfile.ZipFile(io.BytesIO(fetch("submissions.zip"))) as z:
        require(z.read("grades.csv") == fetch("grades.csv"), "gradebook CSV")
        students = json.loads(z.read("manifest.json"))["students"]
        rows = {s["student_key"]: s["cells"][0] for s in students}
        require(len(rows) == len(students) == 3 and rows[STUDENT]["score"] == 100, "semester score")
        for student, answer in [("990001", "solution.py"), ("990002", "partial.py"), (STUDENT, "solution.py")]:
            require(z.read(rows[student]["directory"] + "/main.py") == (QUESTIONS / answer).read_bytes(),
                    "semester source")


def validate_report(data):
    expected = {"version": VERSION, "scores": [60, 100], "previousBest": 60, "localRequests": 0,
                "feedback": ["main.py:1:8", "main.py:3"], "material": {"downloaded": 1, "reused": 1},
                "practiceExamples": True}
    require(json.dumps(data, sort_keys=True) == json.dumps(expected, sort_keys=True), "student results")
    return expected


def read_frame(stream):
    # A desktop bus or X11 helper may print startup text to stdout. Never
    # forward it to the API and never include classroom messages in logs.
    for _ in range(32):
        line = stream.readline(LIMIT + 1)
        require(line, "seat stream closed")
        require(len(line) <= LIMIT, "oversized seat response")
        if line.startswith(b"AG_SEAT "):
            message = json.loads(line[8:])
            if isinstance(message, dict) and "failure" in message:
                info = {k: v for k, v in message.items()
                        if k in ("line", "code", "opened", "cleaned", "installed", "desktop")
                        and type(v) in (int, bool)}
                print("Seat check failure", info, flush=True)
                raise TrialFailure("student client check")
            return message
        # xvfb-run can merge stderr into stdout on Ubuntu. Surface only the
        # fixed step names, exit status and failing assertion's source line.
        if line.startswith((b"Ubuntu QA ", b"Installation returned ", b"Ubuntu trial failed at ")):
            stage = next((s for s in ("install fresh", "install recheck", "installed extension", "synthetic class")
                          if s.encode() in line), "installer")
            status = re.search(rb"Installation returned (\d+)", line)
            location = re.search(rb"python-trial-seat\.cjs:(\d+)", line)
            if status:
                print("Installer exit", int(status[1]), flush=True)
            elif location:
                print(stage, "failed at line", int(location[1]), flush=True)
            elif line.startswith(b"Ubuntu QA passed:"):
                print(stage, "passed", flush=True)
    raise ValueError("unexpected seat stream")


def exercise(child, demo, image):
    def read():
        return read_frame(child.stdout)

    def send(value):
        child.stdin.write(json.dumps(value).encode() + b"\n")
        child.stdin.flush()

    client = read()["ubuntu"]
    require(re.fullmatch(r"Ubuntu 24\.04\.\d+ LTS", client), "Ubuntu release")
    print("Starting verified Ubuntu package on private X11", flush=True)
    require(read() == {"ready": True}, "seat readiness")
    print("Ubuntu fresh install, X11 cleanup, shortcut and 3/3 with loopback overrides passed. "
          "Strict settings refused the overrides. A misrouted /v1/healthz failed as expected.", flush=True)
    with demo["classroom"](image) as session:
        web, api, key, _, pins, admin, _ = session
        assignment = demo["rehearse"](*session)
        port = api.server_address[1]
        require(api.public_base_url == f"http://127.0.0.1:{port}", "synthetic loopback")
        send({"claim": demo["claim"](web, key, STUDENT, pins[STUDENT], assignment),
              "assignment": assignment, "port": port})
        for count in range(501):
            message = read()
            if "result" in message:
                require(count > 0 and set(message) == {"result"}, "no requests")
                result = validate_report(message["result"])
                break
            send(student_request(port, message))
        else:
            raise ValueError("loopback request limit")
        require(child.wait(timeout=20) == 0, "container exit")
        exported(demo, session)
        result["syntheticSemesterExport"] = True
    require(not admin.paths.root.exists(), "synthetic server cleanup")
    return {"client": client + " Docker amd64", "httpRequests": count, "result": result}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--sha256", required=True, help="Trusted digest of the Ubuntu kit SHA256SUMS")
    parser.add_argument("--ubuntu-image", required=True, help="Local Docker sha256 image ID, see check-linux-workbench.Dockerfile")
    parser.add_argument("--image", required=True, help="Approved local fixed-stdio grading image by digest")
    parser.add_argument("--qa-namespace-profile", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--zip", type=Path, help="Create a new Autograde-Ubuntu-*.zip after the trial succeeds")
    args = parser.parse_args(argv)
    stage = "release inputs"
    try:
        sys.path.insert(0, str(ROOT / "src"))
        from autograde.platform_runner_image import normalize_runner_image, RunnerImageAvailabilityChecker
        image = normalize_runner_image(args.image)
        RunnerImageAvailabilityChecker().check(image)
        require(not os.path.lexists(args.output) and args.output.parent.is_dir(), "choose a new output")
        if args.zip is not None:
            require(args.zip.parent.is_dir() and not os.path.lexists(args.zip) and
                    args.output.resolve() != args.zip.resolve(), "choose a separate new ZIP output")
        require(re.fullmatch("sha256:[0-9a-f]{64}", args.ubuntu_image), "Ubuntu image")
        trial = inspect_inputs(args.kit, args.sha256)
        flags = []
        if args.qa_namespace_profile:
            require(sha(args.qa_namespace_profile) == QA_PROFILE, "QA profile")
            flags = ["--security-opt", "seccomp=" + str(args.qa_namespace_profile.resolve(strict=True))]
        with tempfile.TemporaryDirectory(prefix="python-seat-") as tmp:
            # Mount only this exact set of QA files, never the repository or the Docker socket.
            qa = Path(tmp) / "qa"
            qa.mkdir()
            test_files(qa)
            mounts = [(qa, "/qa")] + [(args.kit / f, "/trial/" + f) for f in sorted(FILES | {"SHA256SUMS"})]
            for src, target in mounts:
                require("," not in str(src), "bind path")
                flags += ["--mount", f"type=bind,src={src.resolve(strict=True)},dst={target},ro"]
            command = ["docker", "run", "-i", "--pull=never", "--rm", "--init", "--platform=linux/amd64",
                       "--network=none", "--user=1000:1000", "--security-opt=no-new-privileges", *flags,
                       "--memory=4g", "--shm-size=512m", "--pids-limit=512", "--entrypoint=/bin/bash",
                       args.ubuntu_image, "-ec", BOOT, "seat", VERSION, args.sha256]
            stage = "packaged Ubuntu installer, recheck and classroom"
            demo = runpy.run_path(str(HERE.parent / "demo_python_class.py"))
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
                try:
                    report = exercise(child, demo, image)
                finally:
                    if child.poll() is None:
                        child.stdin.close()
                        try:
                            child.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            child.terminate()
            require(sha(args.kit / "SHA256SUMS") == args.sha256, "installer changed")
        payload = {**report, "date": date.today().isoformat(), "status": trial["status"],
                   "archiveSha256": trial["archiveSha256"], "vsixSha256": trial["vsixSha256"],
                   "classroomSha256": args.sha256, "ubuntuImage": args.ubuntu_image, "image": image,
                   "readyChecks": 3, "launch": "x11", "synthetic": True, "deployment_ready": False,
                   "installation": "fresh-and-recheck", "portScope": "loopback-fixture"}
        if args.zip is not None:
            stage = "student ZIP"
            write_trial_zip(args.kit, args.sha256, args.zip)
            payload["studentZipSha256"] = sha(args.zip)
        stage = "trial receipt"
        with args.output.open("x", encoding="utf-8") as dest:
            json.dump(payload, dest, indent=2, sort_keys=True)
            dest.write("\n")
        print("Verified Ubuntu trial, grading, resubmission, CSV, ZIP and cleanup.")
        return 0
    except Exception as err:
        failure = str(err) if isinstance(err, TrialFailure) else type(err).__name__
        print(f"Verification failed during {stage} ({failure}). No release approval.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
