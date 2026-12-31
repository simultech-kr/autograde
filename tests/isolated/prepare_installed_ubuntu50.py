"""Opt-in R10.49.50 installed-tree QA for local ARM64 or AMD64 Docker, not a server rollout.

Run under python3.12 -ISB. The empty Ubuntu APT fixture alone uses networking.
Neither the installation nor the checker can access the host or Docker socket.
The QA image is temporary. Retain --state privately until clean has succeeded.

Use absolute paths without symlinks and a private, existing parent directory.
With the pinned Ubuntu image already present locally, run in this order:
  prepare --state FILE --media OUTPUT_ROOT --node NODE_26_15_1_TARBALL [--architecture amd64]
  run --state FILE --tool CHECKER.pyz --output FRESH_REPORT_DIRECTORY
  clean --state FILE
Reuse run with a new output path as needed before clean. Exit 0 indicates a
successful command, 1 a completed comparison with differences and 2 an error.
This builds and checks the two installer runtimes without starting services.
"""
from argparse import ArgumentParser
from base64 import b64decode
from contextlib import contextmanager
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import signal
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory, TemporaryFile
from zipfile import ZipFile


BASE = "ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2"
NODE = {"amd64": "1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd",
        "arm64": "445cbe20f8dd106dabd470c81bcb0f7758684dac81dc2b68dffcb8af6de927b5"}
ROOM = "Autograde-Ubuntu-Field-R10.49.50"
ROOM_SHA = "fd661fcd6a2ed4e644e41222389a2c0020eb6337a79baf21c3fda0516fa51b69"
SERVERS = {"standard": "4776b4f10c5d256f524f15258b9d414b8dd2d19a23a66cfbce4de00691d67947",
           "google": "9148e2c79cc22c4f24f5842392576b9c9d3ff0503d19be5cde273cfe94913b5b"}
LABEL = "autograde.installed50"
APT = r"""
export DEBIAN_FRONTEND=noninteractive
printf "Types: deb\nURIs: http://ports.ubuntu.com/ubuntu-ports/\nSuites: noble noble-updates noble-security\nComponents: main universe\nSigned-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n" >/tmp/trial.sources
options=(-o Dir::Etc::sourcelist=/tmp/trial.sources -o Dir::Etc::sourceparts=-
  -o Acquire::Retries=1 -o Acquire::http::Timeout=20 -o Acquire::AllowInsecureRepositories=false
  -o APT::Get::AllowUnauthenticated=false -o APT::Update::Error-Mode=any)
apt-get "${options[@]}" update -qq
apt-get "${options[@]}" install -qq --no-install-recommends -y python3.12-venv git libatomic1 >/dev/null
apt-get clean
rm -rf /var/lib/apt/lists/* /tmp/trial.sources
test "$(id -u ubuntu)" = 1000
dpkg-query -W python3.12 python3.12-venv
"""

# Use the original offline package validator and the installer build functions.
# Do not emulate the Docker prerequisite check or issue an installation receipt.
INSTALL = r"""
from pathlib import Path
from zipfile import ZipFile
import hashlib, json, os, runpy, shutil, subprocess, sys
base = Path.cwd()
edition = sys.argv[1]
assert os.getuid() == 1000 and sys.version_info[:2] == (3, 12)
assert len(Path('/proc/net/route').read_text().splitlines()) == 1
sys.path.insert(0, str(base / 'prepare.pyz'))
prep = runpy.run_path(str(base / 'prepare.pyz'))
offline = prep['offline']
assert offline.host() == 'ubuntu-arm64'
kit = base / (edition + '.zip')
with ZipFile(kit) as z:
    data = z.read(edition + '.tar.gz')
assert hashlib.sha256(data).hexdigest() == prep['SERVERS'][edition]
locks = prep['locks'](data, (base/'QA3.pyz').read_bytes(), edition)
cache = base/'cache'
cache.mkdir()
bundle = base / (edition + '-deps.zip')
assert offline.verify(locks, bundle, cache)['sha256'] == prep['BUNDLES'][edition]
os.environ.update(offline.exports(cache))
unpacked = base / 'unpacked'
subprocess.run([sys.executable, '-ISB', kit, '--prepare', unpacked], check=True)
src = unpacked / 'Autograde-Institution-Python/source'
sys.path.insert(0, str(src/'scripts/deploy'))
import deploy, deployment_config
target = base / edition
template = json.loads((src/'config/deployment/institution-ubuntu.example.json').read_bytes())
template.update(install_dir=str(target), google_client_enabled=edition == 'google',
    web_url='https://web.example.invalid', api_url='https://api.example.invalid',
    runner_image='docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6')
profile = deployment_config.validate_profile(template)
target.mkdir()
manifest = deploy.copy_source(src,target/'source')
deploy.require_google_runtime(profile, target/'source', manifest)
for directory in (*deploy.RUNTIME_DIRECTORIES, 'data'):
    (target/directory).mkdir(parents=True,exist_ok=True)
for name, content in deploy.render_installation(profile, target/'source', target).items():
    deploy.write_private(target/name,content)
wheel = deploy._server_wheel(manifest)
assert wheel
deploy.build_runtime(target,profile,wheel,{n:shutil.which(n) for n in ['node','npm']})
runtime = deploy.web_runtime_digest(target)
summary = dict(server_sha256=hashlib.sha256(data).hexdigest(), web_runtime_sha256=runtime,
    dependency_sha256=prep['BUNDLES'][edition], source_files=len(manifest),
    node=subprocess.check_output(['node','-v'],text=True).strip(),python=sys.version.split()[0])
(base/(edition+'.json')).write_text(json.dumps(summary))
shutil.rmtree(cache)
shutil.rmtree(unpacked)
"""
SETUP = r"""
umask 077
tar --no-same-owner --no-same-permissions -xf -
tar -xzf node.tgz --no-same-owner
export PATH="$PWD/node-v26.15.1-linux-arm64/bin:$PATH"
test "$(node -v)" = v26.15.1
for edition in standard google; do
    /usr/bin/python3.12 -ISB -c "$1" "$edition" >&2
done
rm -rf node-v26.15.1-linux-arm64
rm -f node.tgz prepare.pyz QA3.pyz standard.zip google.zip standard-deps.zip google-deps.zip
"""

CHECK = r"""
from base64 import b64encode
from pathlib import Path
import json, os, platform, subprocess, sys
assert os.getuid()==1000 and sys.version_info[:2]==(3,12)
assert len(Path('/proc/net/route').read_text().splitlines()) == 1
os.umask(0o077)
tool = Path('/tmp/inspect.pyz')
tool.write_bytes(sys.stdin.buffer.read())
result = dict(ubuntu=platform.freedesktop_os_release()['VERSION_ID'], architecture=platform.machine(),
              network=False, docker_probe=False, started=False, production_approved=False, editions={})
for edition in ('standard', 'google'):
    target = Path('/tmp')/edition
    run = subprocess.run([sys.executable,'-ISB',tool,'--installation',Path.cwd()/edition,
        '--edition',edition,'--output',target],capture_output=True,timeout=180)
    if run.returncode not in (0,1):
        raise SystemExit('Checker stopped: '+edition+' (exit '+str(run.returncode)+')')
    files={}
    for name in ('report.json','index.html'):
        p=target/name
        assert not p.is_symlink() and p.is_file() and 0<p.stat().st_size<=8<<20
        files[name]=b64encode(p.read_bytes()).decode()
    result['editions'][edition]=dict(files=files,exit_code=run.returncode,
        **json.loads(Path(edition+'.json').read_bytes()))
print(json.dumps(result))
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path, maximum):
    path = path.absolute()
    st = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISREG(st.st_mode) and st.st_nlink == 1
            and 0 < st.st_size <= maximum, "Use an original regular file, without links.")
    with path.open("rb") as stream:
        return stream.read(maximum + 1)


def build_inputs(media, node, stream, arch):
    def add(name, data, expected):
        require(sha256(data).hexdigest() == expected, "Unexpected input: " + name)
        member = tarfile.TarInfo(name)
        member.size, member.mode = len(data), 0o600
        archive.addfile(member, BytesIO(data))
    with tarfile.open(mode="w", fileobj=stream) as archive:
        add("node.tgz", read(node, 80 << 20), NODE[arch])
        for edition, pin in SERVERS.items():
            path = media / "Autograde-Portal-R10.49.50" / f"Autograde-Portal-{edition}.zip"
            add(edition + ".zip", read(path, 16 << 20), pin)
        with (media / ROOM / (ROOM + ".zip")).open("rb") as src:
            require(file_digest(src, "sha256").hexdigest() == ROOM_SHA, "Unexpected field archive.")
            src.seek(0)
            with ZipFile(src) as z:
                digests = {"amd64": [
                    ("standard", "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d"),
                    ("google", "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5")],
                    "arm64": [
                    ("standard", "051c5b48d37edc87b8baa68b67bbf137c53efbf9a39075808a5eb3bdb43d202e"),
                    ("google", "d3926703de45ab0e382860670c1a458552e03525db3c9f5a1e9e0dad6faf1114")]}
                for edition, digest in digests[arch]:
                    add(edition+"-deps.zip", z.read(f"{ROOM}/offline/{edition}/ubuntu-{arch}.zip"), digest)
                with ZipFile(BytesIO(z.read(f"{ROOM}/{arch}/{ROOM}-{arch}.zip"))) as kit:
                    add("prepare.pyz", kit.read("prepare.pyz"),
                        {"amd64": "8b80ccbf9432348f3bef7728295f05b87ad72da87b1b64ecb5a6d2e3134d038c",
                         "arm64": "0350ba2c2b20d6374fe51f8f54d8c4eaa720b635946a59801e4501972d492cbb"}[arch])
                    add("QA3.pyz", kit.read("QA3.pyz"),
                        "72275b335982e7b69024a73acf911692341e541d80bb57248aafa5f843aecf5a")
    stream.seek(0)


class Engine:
    def __init__(self, token, arch="arm64"):
        require(arch in NODE, "Invalid architecture.")
        self.platform = "linux/" + arch
        require(re.fullmatch("[a-f0-9]{32}", token), "Invalid trial identifier.")
        endpoint = os.getenv("DOCKER_HOST")
        if not endpoint or os.getenv("DOCKER_CONTEXT"):
            endpoint = subprocess.check_output(
                ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True).strip()
        require(re.fullmatch(r"unix:///[^\s?#]+", endpoint) and Path(endpoint[7:]).is_socket(),
                "Only a local Docker Unix socket is supported.")
        self.env = {k: v for k, v in os.environ.items()
                    if k not in {"DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"}}
        self.command = ["docker", "--host", endpoint]
        self.token = token

    def docker(self, *args, **opts):
        return subprocess.run([*self.command, *args], env=self.env, stdout=subprocess.PIPE,
                              timeout=900, check=True, **opts).stdout.decode().strip()

    def inspect(self, kind, item):
        prefix = "sha256:" if kind == "image" else ""
        require(re.fullmatch(prefix + "[0-9a-f]{64}", item), "Invalid temporary resource identifier.")
        details, = json.loads(self.docker(kind, "inspect", item))
        require(details["Id"] == item and details["Config"]["Labels"][LABEL] == self.token,
                "Resource outside the current trial.")
        if kind == "image":
            require(not details.get("RepoTags"), "Refusing to use or remove a tagged image.")
            require(details["Os"] + "/" + details["Architecture"] == self.platform,
                    "Unexpected operating system or CPU in QA image.")
        return details

    @contextmanager
    def container(self, image, *cmd, online=False, readonly=False):
        opts = ["--platform", self.platform, "--pull=never", "--label", f"{LABEL}={self.token}",
                "--security-opt=no-new-privileges"]
        if not online:
            opts += ["-i", "--network=none", "--cap-drop=ALL", "--user=1000:1000", "--workdir=/home/ubuntu",
                     "--env=HOME=/home/ubuntu", "--env=LANG=C.UTF-8", "--memory=4608m", "--pids-limit=512"]
        if readonly:
            opts += ["--read-only", "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=128m,mode=1777"]
        item = self.docker("create", *opts, image, *cmd)
        try:
            info = self.inspect("container", item)
            cfg = info["HostConfig"]
            require(not info["Mounts"] and not cfg["Privileged"] and cfg["ReadonlyRootfs"] == readonly
                    and (online or (info["Config"]["User"] == "1000:1000" and cfg["NetworkMode"] == "none")),
                    "Unexpected sandbox configuration.")
            yield item
            state = self.inspect("container", item)["State"]
            require(state["Status"] == "exited" and state["ExitCode"] == 0, "Trial command failed.")
        finally:
            self.inspect("container", item)
            self.docker("container", "rm", "-f", item)

    def commit(self, item):
        state = self.inspect("container", item)["State"]
        require(state["Status"] == "exited" and state["ExitCode"] == 0, "Cannot commit incomplete build.")
        image = self.docker("commit", "--change", f"LABEL {LABEL}={self.token}",
                            "--change", 'CMD ["/bin/false"]', item)
        self.inspect("image", image)
        return image

    def clean(self, images):
        for item in reversed(images):
            self.inspect("image", item)
            self.docker("image", "rm", "--no-prune", item)


def save(path, data):
    with path.open("x") as out:
        out.write(json.dumps(data, indent=2, sort_keys=True) + "\n")


def commands(arch):
    node_arch = "x64" if arch == "amd64" else "arm64"
    return (SETUP.replace("linux-arm64", "linux-" + node_arch), "install",
            INSTALL.replace("ubuntu-arm64", "ubuntu-" + arch))


def prepare(opts):
    arch = opts.architecture
    engine = Engine(secrets.token_hex(16), arch)
    require(not os.path.lexists(opts.state), "Specify a fresh state file.")
    require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                          "{{.Os}}/{{.Architecture}}", BASE) == engine.platform, "Missing pinned Ubuntu base.")
    images = []
    try:
        with TemporaryFile(dir=opts.state.parent) as stream:
            build_inputs(opts.media, opts.node, stream, arch)
            packages = APT if arch == "arm64" else APT.replace(
                "ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
            with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
                engine.docker("start", "-a", apt)
                images.append(engine.commit(apt))
            with engine.container(images[-1], "bash", "-ec", *commands(arch)) as setup:
                engine.docker("start", "-ai", setup, stdin=stream)
                images.append(engine.commit(setup))
        save(opts.state, dict(token=engine.token, images=images, architecture=arch))
    except BaseException:
        engine.clean(images)
        raise
    print("Two Ubuntu runtime trees ready. Run clean with this state when finished.")


def use(opts):
    state = json.loads(read(opts.state, 2048))
    engine = Engine(state["token"], state.get("architecture", "arm64"))
    for item in state["images"]:
        engine.inspect("image", item)
    require(len(state["images"]) == 2, "Unknown QA image set.")
    if opts.command == "clean":
        engine.clean(state["images"])
        opts.state.unlink()
        print("Removed temporary QA images.")
        return 0
    tool = read(opts.tool, 32 << 20)
    dest = opts.output.absolute()
    require(not os.path.lexists(dest) and dest.parent.resolve(strict=True) == dest.parent,
            "Specify a fresh report directory.")
    with engine.container(state["images"][-1], "/usr/bin/python3.12", "-ISB", "-c", CHECK, readonly=True) as job:
        report = json.loads(engine.docker("start", "-ai", job, input=tool))
    report["checker_sha256"] = sha256(tool).hexdigest()
    require(report["ubuntu"] == "24.04" and report["architecture"] == {
        "linux/arm64": "aarch64", "linux/amd64": "x86_64"}[engine.platform],
        "Unexpected Ubuntu version or CPU in result.")
    require(set(report["editions"]) == set(SERVERS), "Expected reports for both editions.")
    with TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "verified"
        stage.mkdir()
        for edition, result in report["editions"].items():
            folder = stage / edition
            folder.mkdir()
            files = result.pop("files")
            for name in ("index.html", "report.json"):
                data = b64decode(files[name], validate=True)
                result[name + "_sha256"] = sha256(data).hexdigest()
                (folder / name).write_bytes(data)
        save(stage / "ubuntu.json", report)
        require(not os.path.lexists(dest), "Existing output directory.")
        stage.rename(dest)
    print(json.dumps({ed: v["exit_code"] for ed, v in report["editions"].items()}))
    return max(v["exit_code"] for v in report["editions"].values())


def main():
    os.umask(0o077)
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for mode in ("prepare", "run", "clean"):
        cmd = sub.add_parser(mode, allow_abbrev=False)
        cmd.add_argument("--state", type=Path, required=True)
        if mode == "prepare":
            cmd.add_argument("--architecture", choices=tuple(NODE), default="arm64")
            cmd.add_argument("--node", type=Path, required=True)
            cmd.add_argument("--media", type=Path, required=True)
        if mode == "run":
            cmd.add_argument("--tool", type=Path, required=True)
            cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(os.getuid() == os.geteuid() != 0 and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and __debug__, "Use python3.12 -ISB without sudo.")
    require(args.state.absolute().parent.resolve(strict=True) == args.state.absolute().parent, "Invalid state path.")
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    return prepare(args) if args.command == "prepare" else use(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, OSError, ValueError, subprocess.SubprocessError) as error:
        print(str(error) if isinstance(error, ValueError) else "Ubuntu installed-tree rehearsal interrupted.",
              file=sys.stderr)
        sys.exit(2)
