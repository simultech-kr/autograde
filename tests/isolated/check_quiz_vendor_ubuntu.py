"""Rebuild the vendor .44 handoff and both installations in offline Ubuntu 24.04 amd64.

Run with Python 3.12 -ISB. Requires the already available, pinned test inputs.
Pass --help for paths. This check does not pull images, bind the workspace or
contact a registry. stdout is a receipt. No artifacts leave the disposable guest.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import file_digest, sha256, sha512
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import tarfile
from zipfile import ZipFile

UBUNTU = "sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9"
GIT_IMAGE = "sha256:e9cc0b8eea0641196ba565067450ff83e4cf6ae2de6fb099220efd40f048b712"
GIT = "07997209f4513fdee3e1eb151b1c37d56cfe37f9915d331ec37d688c6b9d3ce9"
UV = "8f8aa2a27b00bf3b35880b2e943bb8fd58714abe0981f8467b90e75faab41131"
RELEASE = "R10.49.44"
NAME = f"Autograde-Python-Vendor-Source-{RELEASE}"
COMMIT = "75481c712df20cd7190760e8632219058eab9404"
TREE = "3f0eec26623f4a34b70fb864f1586490d022fc52"
FIELD = "29a48c8896144e63144aef2b849523b59fa9b47114fd9f3dc17a542c623cf397"
LAB = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
WHEEL = "3a99465d35dcb72d228528b0b6223db02ae661141714799b1a4f8b851b3dc1ec"
PINS = {
    "runtime.tar": "ebd68c3fa29faceabb9f41d0b9d2553f40313ed82eac2a82acf70f3e0e4d32f4",
    "node.tgz": "1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd",
    "uv.whl": "7c9d6deb30edbc22123be75479f99fb476613eaf38a8034c0e98bba24a344179",
    "google.zip": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
}
INSTITUTION = f"Autograde-Python-Institution-{RELEASE}"
SERVER = f"{INSTITUTION}/server"
OUTPUTS = {
    f"{INSTITUTION}/CHECK.json": "9c66382b60de2b143144311e4bceaddb1cada3c7bd20e02370b12fe79c3181ae",
    f"{INSTITUTION}/README.md": "654873cbe5fccf6bf81768f95cd2a415d631e4a840e53570f701977371b63205",
    f"{INSTITUTION}/SHA256SUMS": "2cbdf9f69caf990283a29c8cf2587e0c77b97987cce06cc253948104ec3e7480",
    f"{SERVER}/standard.tar.gz": "fa8caf461f6e9825f7f892be54f45ba8a20133f64879cc6477ffb9c2c612bc2b",
    f"{SERVER}/google.tar.gz": "5758131f49be93449d7b4d9e6a30be730931720ecca5a3df13503c45ba04625c",
    f"Autograde-Python-Setup-{RELEASE}.zip": "6980f82c12539871d1139d290cd7daabacc087a57a9190a58306317e55d8a7dc",
    f"Autograde-Python-Faculty-{RELEASE}.html": "427dff6af7f61f80300ab611a323c41e3b952f2e685f9ec39de186ed98926909",
}
OPTIONS = ["run", "--rm", "--platform=linux/amd64", "--pull=never", "--network=none", "--user=1000:1000",
           "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=256", "--cpus=4"]
BOOT = """
set -euo pipefail
umask 077
cd /tmp
tar xf -
sha256sum --quiet -c inputs
mkdir tools home
tar xf runtime.tar -C tools
tar xzf node.tgz --strip-components=1 -C tools
mv git tools/bin/
chmod 700 tools/bin/git
export HOME=/tmp/home PATH=/tmp/tools/bin:/usr/bin:/bin LANG=C.UTF-8
exec python3.12 -ISB guest.py --guest
"""


def need(value, reason):
    if not value:
        raise ValueError(reason)


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def unpack():
    with ZipFile("uv.whl") as archive:
        uv = archive.read("uv-0.10.9.data/scripts/uv")
        need(sha256(uv).hexdigest() == UV, "Unexpected uv binary")
        binary = Path("tools/bin/uv")
        with binary.open("xb") as out:
            out.write(uv)
        binary.chmod(0o700)
    with ZipFile("google.zip") as archive:
        counts = {"wheels": 0, "npm": 0}
        for name in archive.namelist():
            if name == "dependencies.json":
                continue
            raw = archive.read(name)
            if name.startswith("npm/") and name.endswith(".tgz"):
                key = sha512(raw).hexdigest()
                path = Path("npm/_cacache/content-v2/sha512") / key[:2] / key[2:4] / key[4:]
                counts["npm"] += 1
            else:
                need(re.fullmatch(r"wheels/[A-Za-z0-9_+.\-]+\.whl", name), "Unexpected wheel")
                path = Path(name)
                counts["wheels"] += 1
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(raw)
        need(counts == {"wheels": 25, "npm": 68}, "Incomplete dependency inputs")
    with ZipFile("vendor.zip") as archive:
        for info in archive.infolist():
            target = Path(info.filename)
            need(info.filename.startswith(NAME + "/") and ".." not in target.parts and
                 not info.is_dir() and not stat.S_ISLNK(info.external_attr >> 16), "Unexpected vendor entry")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                out.write(archive.read(info))
    return counts


def run(*args, timeout=60):
    try:
        return subprocess.check_output(args, timeout=timeout, stdin=subprocess.DEVNULL).decode().strip()
    except subprocess.CalledProcessError as exc:
        print(exc.output.decode("utf-8", "replace")[-500:], file=sys.stderr)
        raise


def reject(*args):
    result = subprocess.run(args, timeout=60, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    need(result.returncode == 1 and json.loads(result.stdout).get("ok") is False, "Expected verification failure")


def verify_rebuild(dest, check, proof):
    need(proof == json.loads((dest / "PROOF.json").read_text()) and proof.get("ok") is True
         and proof.get("trial") is True and proof.get("production_approved") is False, "Bad build receipt")
    need(proof["repository"] == check["repository"] and proof["repository"]["version"] == RELEASE
         and proof["repository"]["commit"] == COMMIT and proof["repository"]["tree"] == TREE
         and proof["bundle_sha256"] == check["bundle_sha256"] and proof["versions"] == check["versions"]
         and len(proof["versions"]) == 4, "Rebuilt from a different repository")
    server = proof["server"]
    need(server["installed_offline"] is True and server["modified"] is False and server["source_files"] == 425
         and server["lab_sha256"] == LAB and server["wheel_sha256"] == WHEEL
         and server["archives"] == {k: OUTPUTS[f"{SERVER}/{k}.tar.gz"] for k in ("standard", "google")},
         "Expected clean installations of the two editions")
    web = proof["web"]
    need(web["next_built"] is True and web["node"] == "v26.15.1" and web["semver_verified"] is True
         and web["app_paths"] == 9 and web["generated_assets_byte_compared"] is False, "Web verification failed")
    need(proof["products"] == OUTPUTS, "Unexpected product hashes")
    for key, expected in OUTPUTS.items():
        need(digest(dest / key) == expected, "Rebuilt file differs from original: " + key)


def guest():
    distro = platform.freedesktop_os_release()
    need(distro["ID"] == "ubuntu" and distro["VERSION_ID"] == "24.04" and platform.machine() == "x86_64"
         and os.getuid() == 1000 and Path.cwd() == Path("/tmp")
         and not Path("/var/run/docker.sock").exists(), "Expected unprivileged Ubuntu amd64 guest")
    counts = unpack()
    versions = {name: run(name, "--version") for name in ["git", "uv", "node", "npm"]}
    need(versions["uv"].split()[:2] == ["uv", "0.10.9"] and versions["node"] == "v26.15.1"
         and platform.python_version() == "3.12.14", "Unexpected toolchain")
    print(distro["PRETTY_NAME"], platform.python_version(), versions, file=sys.stderr, flush=True)
    os.chdir(NAME)
    verifier = [sys.executable, "-ISB", "verify.py"]
    check = json.loads(run(*verifier, "--check", timeout=240))
    need(check.get("ok") and check.get("production_approved") is False, "Source check failed")
    repo = Path("../review")
    checkout = json.loads(run(*verifier, "--checkout", str(repo), timeout=240))
    need(checkout["repository"] == check["repository"], "Checked out the wrong version")
    reject(*verifier, "--checkout", str(repo))
    rev = run("git", "-C", str(repo), "rev-parse", "HEAD")
    need(rev == COMMIT and run("git", "-C", str(repo), "rev-parse", "HEAD^{tree}") == TREE
         and not run("git", "-C", str(repo), "remote")
         and not run("git", "-C", str(repo), "status", "--porcelain"), "Unexpected checkout")
    run("git", "-C", str(repo), "fsck", "--full", "--strict", "--no-reflogs")
    commits = run("git", "-C", str(repo), "rev-list", "--reverse", "HEAD").splitlines()
    need(len(commits) == 4, "Expected four snapshots")
    history = {}
    for index, commit in enumerate(commits, 41):
        tag = f"R10.49.{index}"
        receipt = check if tag == RELEASE else json.loads(run(*verifier, "--check", "--version", tag, timeout=240))
        need(receipt["repository"]["version"] == tag and receipt["repository"]["commit"] == commit
             and commit == run("git", "-C", str(repo), "rev-parse", "refs/tags/" + tag), "Snapshot mismatch")
        history[tag] = receipt["repository"]["files"]
    dest = Path("../tested-44")
    proof = json.loads(run(*verifier, "--rebuild", str(dest), "--wheelhouse", "/tmp/wheels",
                           "--npm-cache", "/tmp/npm", timeout=1000))
    verify_rebuild(dest, check, proof)
    compare = json.loads(run(*verifier, "--compare", str(dest)))
    need(compare.get("ok") is True and compare["products"] == proof["products"], "Comparison failed")
    # In this disposable guest only, confirm that even a one-byte change is reported.
    faculty = dest / f"Autograde-Python-Faculty-{RELEASE}.html"
    with faculty.open("r+b") as stream:
        first = stream.read(1)
        stream.seek(0)
        stream.write(bytes([first[0] ^ 1]))
    reject(*verifier, "--compare", str(dest))
    with faculty.open("r+b") as stream:
        stream.write(first)
    need(digest(faculty) == OUTPUTS[faculty.name], "Restoration failed")
    print(json.dumps(dict(release=RELEASE, os=distro["PRETTY_NAME"], architecture=platform.machine(),
                          python=platform.python_version(), tools=versions, uid=os.getuid(), image=UBUNTU,
                          offline_inputs=counts, inputs=PINS, git_binary_sha256=GIT, vendor_sha256=digest(Path("../vendor.zip")),
                          script_sha256=digest(Path(__file__)), checkout=rev, network="none", production_approved=False,
                          outputs=OUTPUTS, proof=proof, checked_snapshots=history, compare=True, changed_file_rejected=True,
                          existing_checkout_rejected=True, sibling_paths=True, ok=True), sort_keys=True, indent=2))


def engine():
    host = os.environ.get("DOCKER_HOST")
    if not host or os.environ.get("DOCKER_CONTEXT"):
        host = run("docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    need(host.startswith("unix:///") and not re.search(r"[?#\x00-\x1f]", host)
         and Path(host[7:]).is_socket(), "A local Docker Unix socket is required")
    for key in ("DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"):
        os.environ.pop(key, None)
    return ["docker", "--host", host]


def checked(path, pin):
    need(re.fullmatch("[a-f0-9]{64}", pin), "Invalid digest")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as reader:
        meta = os.fstat(reader.fileno())
        need(stat.S_ISREG(meta.st_mode) and 0 < meta.st_size <= 600 << 20, "Expected a regular input")
        if meta.st_size > 128 << 20:
            need(pin == PINS["google.zip"] and file_digest(reader, "sha256").hexdigest() == FIELD,
                 "Unexpected Ubuntu field kit")
            reader.seek(0)
            with ZipFile(reader) as archive:
                name = f"Autograde-Ubuntu-Field-{RELEASE}/offline/google/ubuntu-amd64.zip"
                need(archive.getinfo(name).file_size <= 128 << 20, "Oversize package cache")
                data = archive.read(name)
        else:
            data = reader.read((128 << 20) + 1)
    need(sha256(data).hexdigest() == pin, f"SHA-256 mismatch: {path.name}")
    return data


def host(args):
    paths = {"runtime.tar": args.runtime, "node.tgz": args.node, "uv.whl": args.uv_wheel,
             "google.zip": args.dependencies, "vendor.zip": args.archive}
    pins = {**PINS, "vendor.zip": args.sha256}
    files = {key: checked(path, pins[key]) for key, path in paths.items()}
    docker = engine()
    git = subprocess.check_output([*docker, *OPTIONS, "--entrypoint=/bin/cat", GIT_IMAGE, "/usr/bin/git"],
                                  stdin=subprocess.DEVNULL, timeout=60)
    need(sha256(git).hexdigest() == GIT, "Git binary changed")
    program = Path(__file__).read_bytes()
    files.update({"guest.py": program, "git": git})
    pins.update({"guest.py": sha256(program).hexdigest(), "git": GIT})
    files["inputs"] = "".join(f"{value}  {key}\n" for key, value in pins.items()).encode()
    cmd = [*docker, *OPTIONS, "-i", "--memory=5g", "--tmpfs=/tmp:rw,nosuid,nodev,exec,size=2900m",
           "--entrypoint=/bin/bash", UBUNTU, "-ec", BOOT]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as process:
        with process.stdin, tarfile.open(mode="w|", fileobj=process.stdin) as archive:
            for key, data in files.items():
                info = tarfile.TarInfo(key)
                info.size = len(data)
                info.mode = 0o600
                archive.addfile(info, BytesIO(data))
        need(process.wait() == 0, "Ubuntu offline rehearsal failed")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--guest", action="store_true", help="Internal fixture only.", default=False)
    required = "--guest" not in sys.argv
    parser.add_argument("--archive", type=Path, required=required, help="Private .44 vendor ZIP")
    parser.add_argument("--sha256", required=required, help="Trusted vendor ZIP digest")
    parser.add_argument("--runtime", type=Path, required=required, help="Known Ubuntu amd64 CPython 3.12.14 bin/lib tar")
    parser.add_argument("--node", type=Path, required=required, help="Node 26.15.1 Linux x64 tar.gz")
    parser.add_argument("--uv-wheel", type=Path, required=required, help="uv 0.10.9 manylinux x86-64 wheel")
    parser.add_argument("--dependencies", type=Path, required=required,
                        help="Autograde-Ubuntu-Field-R10.49.44.zip or its offline/google/ubuntu-amd64.zip")
    args = parser.parse_args()
    if args.guest:
        guest()
    else:
        host(args)
