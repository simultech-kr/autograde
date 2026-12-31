"""Exercise the independent Ubuntu receiver with disposable signatures, one ZIP at a time."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import build_guided_delivery as guided
from scripts import build_publication_handoff as original
from scripts.delivery_signature import verify
from scripts.maintenance import stable_run
from scripts.portal_installer import guided_handout
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_course_preflight import KITS, RELEASE


TOOLS = f"Autograde-Tools-{RELEASE}.zip"
SIGNATURE = "delivery.json.sig"
KEY = "publisher.pub"
ERROR = "기관 시험용 설치 파일과 독립 검증 도구를 확인하세요."


@contextmanager
def test_signer(raw, *, release=RELEASE):
    """No publisher key, agent, user configuration or retained signature is used."""
    with TemporaryDirectory(prefix="ag-synthetic-") as temp:
        home = Path(temp).resolve()
        key = home / "synthetic"
        public = key.with_suffix(".pub")

        def ssh(*args, data=b""):
            return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=home, input=data,
                                  env={"LC_ALL": "C", "HOME": str(home)}, timeout=15,
                                  capture_output=True, check=True).stdout

        ssh("-q", "-t", "ed25519", "-N", "", "-C", "qa-only", "-f", key)
        fingerprint = ssh("-l", "-f", public).decode().split()[1]
        command = ("-Y", "sign", "-n", "autograde-evaluation-v1@simultech-kr", "-f", key)
        signature = home / SIGNATURE
        signature.write_bytes(ssh(*command, data=raw))
        # A valid signature by this very same signer over the four old ZIPs
        # must *not* authorize the newer list containing the recovery tools.
        prior = json.loads(raw)
        prior["artifacts"] = [entry for entry in prior["artifacts"] if entry["name"] != guided._tool_name(release)]
        _require(len(prior["artifacts"]) == 4, ERROR)
        old = (json.dumps(prior, indent=2, sort_keys=True) + "\n").encode()
        previous = ssh(*command, data=old)
        key.unlink()
        yield dict(signature=signature, public_key=public, fingerprint=fingerprint), previous


def digest(path):
    with verify._regular(path) as (stream, _):
        return file_digest(stream, "sha256").hexdigest()


def prepared_files(folder, edition, arch, *, release=RELEASE):
    """Compare every extracted component independently of the generated checksum file."""
    profile = original.resolve(release)
    pins = {
        f"Autograde-Portal-{edition}.zip": profile.archives[edition],
        f"Autograde-Runtime-{arch}.zip": original.installer.PINS[arch],
        profile.kit + ".zip": profile.operations,
        "Autograde-Install.pyz": profile.installer,
        "Autograde-Install-Assist.pyz": "f0f3e553e809f5debf175190a5fd1e1f04546b8414f9eb97f7ef54d775bffb39",
        "Autograde-Installation-Info.py": digest(ROOT / "src/autograde/operations_identity.py"),
        "ubuntu_course_preflight.py": digest(ROOT / "scripts/ubuntu_course_preflight.py"),
    }
    if release == guided.BOARD:
        pins.update(guided.BOARD_PINS)
    elif release == guided.SEAT:
        pins.update(guided.SEAT_PINS)
    pins["START.html"] = sha256(guided_handout.render(edition, arch, dict(pins), release=release)).hexdigest()
    _require(folder.resolve(strict=True) == folder and not folder.stat().st_mode & 0o077
             and {p.name for p in folder.iterdir()} == {*pins, "SHA256SUMS"}, ERROR)
    for name, expected in pins.items():
        path = folder / name
        _require(not path.lstat().st_mode & 0o077 and digest(path) == expected,
                 "준비한 구성 파일 불일치 · " + name)
    sums = _read(folder / "SHA256SUMS", 4096).splitlines()
    _require(sorted(sums) == sorted(original.shared._sums(pins).splitlines()), ERROR)
    return pins["START.html"]


@contextmanager
def changed_tail(path):
    """Modify one byte of a generated test file, never a catalog or release input."""
    with path.open("r+b", buffering=0) as stream:
        stream.seek(-1, os.SEEK_END)
        old = stream.read(1)
        stream.seek(-1, os.SEEK_END)
        stream.write(bytes([old[0] ^ 1]))
        try:
            yield
        finally:
            stream.seek(-1, os.SEEK_END)
            stream.write(old)


def installed_fixture(work, prepared, edition, arch, run, *, release=RELEASE):
    """Prepare the actual signed payload and install only its wheel in a synthetic layout."""
    command = ["Autograde-Install.pyz", "prepare", "--archive", f"Autograde-Portal-{edition}.zip",
               "--runtime", f"Autograde-Runtime-{arch}.zip", "--directory", "classroom-setup"]
    guide = _read(prepared / "START.html", 65536)
    _require(("python3.12 -ISB " + " ".join(command)).encode() in guide, ERROR)
    env = {"HOME": str(work), "TMPDIR": str(work), "PATH": "/usr/bin:/bin", "LC_ALL": "C"}
    setup = subprocess.run([sys.executable, "-ISB", *command], cwd=prepared, env=env,
                           capture_output=True, timeout=90, check=True, stdin=subprocess.DEVNULL)
    status = json.loads(setup.stdout)
    _require(status["ok"] is True and status["status"] == "prepared" and status["release"] == release
             and status["edition"] == edition and status["arch"] == arch and status["offline"] is True
             and status["installed"] is False and status["service_started"] is False, ERROR)
    originals = prepared / "classroom-setup/Autograde-Institution-Python/source"
    index = ".autograde-source-manifest.json"
    manifest = json.loads(_read(originals / index, 1 << 20))
    pin = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    _require(pin == original.resolve(release).manifests[edition], ERROR)
    root = work / "synthetic-server"
    (root / "run").mkdir(parents=True)
    source = root / "source"
    for key, expected in manifest.items():
        _require(not Path(key).is_absolute() and ".." not in Path(key).parts, ERROR)
        dest = source / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        with verify._regular(originals / key) as (src, _), dest.open("xb") as out:
            shutil.copyfileobj(src, out)
        _require(digest(dest) == expected, ERROR)
    (source / index).write_text(json.dumps(manifest))
    wheel, = [key for key in manifest if key.endswith(".whl")]
    site = root / ".venv/lib/python3.12/site-packages"
    uv = shutil.which("uv")
    _require(uv is not None, "호스트 패키지 시험에 uv가 필요합니다.")
    subprocess.run([Path(uv).resolve(), "pip", "install", "--offline", "--no-cache", "--no-config",
                    "--no-python-downloads", "--no-deps", "--no-index", "--link-mode", "copy",
                    "--target", site, "--python", sys.executable, source / wheel],
                   cwd=work, env=env, timeout=60, capture_output=True, check=True, stdin=subprocess.DEVNULL)
    state = dict(status="installed", release_id="synthetic-server-" + pin[:16], source_manifest=manifest)
    (root / "installation.json").write_text(json.dumps(state))
    expected = dict(manifest_sha256=pin, wheel_sha256=manifest[wheel], source_files=len(manifest),
                    python_files=sum(key.startswith("src/autograde/") for key in manifest))
    run("installed", "--directory", root, expected=expected)
    for folder, label in ((source / "src", "changed_source"), (site, "changed_installed_python")):
        with changed_tail(folder / "autograde/operations.py"):
            run("installed", "--directory", root, reject=label)
    run("installed", "--directory", root, expected=expected)
    return expected


def exercise(receiver, folder, edition, arch, fingerprint, old_signature, manifest, *, release=RELEASE, sizes=KITS):
    tools = guided._tool_name(release)
    target = f"{edition}-{arch}"
    work = folder.parent
    kit = original.filename(edition, arch, release=release)
    names = {kit, tools, KEY, SIGNATURE}
    _require({path.name for path in folder.iterdir()} == names, ERROR)
    before = {name: digest(folder / name) for name in names}
    _require(((folder / kit).stat().st_size, before[kit]) == sizes[edition, arch], ERROR)
    _require(b"qa-only" not in _read(folder / KEY, 4096), ERROR)
    prepared = work / "설치 준비"
    denied = []

    def run(action, *options, reject=None, signer=fingerprint, expected=None):
        command = [sys.executable, "-ISB", receiver, action, "--delivery", folder, "--fingerprint", signer,
                   "--json", *options]
        files = set(work.iterdir())
        result = subprocess.run(command, capture_output=True, timeout=60, cwd=work, stdin=subprocess.DEVNULL,
                                env={"HOME": str(work), "TMPDIR": str(work), "LC_ALL": "C", "PATH": "/usr/bin:/bin"})
        _require(result.returncode == (1 if reject else 0) and b"Traceback" not in result.stdout + result.stderr,
                 f"{target} {action} {reject or '정상 수령'} 실패 · 종료 코드 {result.returncode}")
        reply = json.loads(result.stdout)
        _require(reply["production_approved"] is False and os.fsencode(work) not in result.stdout, ERROR)
        if reject:
            _require(reply["ok"] is False and reply["message"] and not reply.get("signature_verified"), ERROR)
            denied.append(reject)
        else:
            _require(reply["ok"] is True and reply["action"] == action
                     and reply["release"] == release and reply["edition"] == edition
                     and reply["arch"] == arch and reply["signature_verified"] is True and reply["installed"] == expected
                     and reply["publisher_fingerprint"] == signer and reply["manifest_sha256"] == manifest
                     and reply["receipt_signed"] is False
                     and reply["artifacts"] == {kit: before[kit], tools: before[tools]}, ERROR)
        if reject or action != "prepare":
            _require(set(work.iterdir()) == files,
                     "검증만 수행하거나 거부할 때 작업 폴더가 달라졌습니다.")

    output = ("--output", prepared)
    run("check")
    run("prepare", *output, signer="SHA256:" + "A" * 43, reject="wrong_publisher")
    for other_edition, other_arch in KITS:
        if (other_edition, other_arch) != (edition, arch):
            other = f"{other_edition}-{other_arch}"
            run("prepare", *output, "--expect", other, reject="expected_" + other)
    signature = folder / SIGNATURE
    valid = _read(signature, 4096)
    signature.write_bytes(old_signature)
    try:
        run("prepare", *output, reject="previous_catalog_signature")
    finally:
        signature.write_bytes(valid)
    for name, label in ((kit, "classroom"), (tools, "tools")):
        path = folder / name
        with changed_tail(path):
            run("check", reject="changed_" + label + "_check")
            run("prepare", *output, reject="changed_" + label + "_prepare")
        saved = work / name
        path.rename(saved)
        try:
            run("prepare", *output, reject="missing_" + label)
            path.symlink_to(saved)
            try:
                run("prepare", *output, reject="linked_" + label)
            finally:
                path.unlink()
        finally:
            saved.rename(path)
    existing = work / "existing"
    existing.mkdir()
    sentinel = existing / "keep"
    sentinel.write_bytes(b"unchanged")
    machine = platform.machine()
    matches = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64"}.get(machine) == arch
    run("installed", "--directory", existing, reject="missing_installation" if matches else "host_cpu_mismatch")
    run("prepare", "--output", existing, reject="existing_folder")
    run("prepare", "--output", folder / "expanded", reject="inside_delivery")
    _require(set(existing.iterdir()) == {sentinel} and sentinel.read_bytes() == b"unchanged", ERROR)
    run("prepare", *output, "--expect", target)
    guide = prepared_files(prepared, edition, arch, release=release)
    comparison = installed_fixture(work, prepared, edition, arch, run, release=release) if matches else None
    _require({path.name for path in folder.iterdir()} == names
             and {name: digest(folder / name) for name in names} == before, ERROR)
    return dict(release=release, edition=edition, arch=arch, classroom_sha256=before[kit],
                tools_sha256=before[tools], start_sha256=guide, prepared_files=9,
                checked=True, prepared=True, host_os=platform.system(), host_machine=machine,
                installed_verified=matches, synthetic_installed_files=comparison, installer_prepare=matches,
                wheel_installed_offline=matches, production_installation=False, service_started=False,
                rejected=denied)


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "catalog", "output"):
        cli.add_argument("--" + name, required=True, type=_cli_path)
    cli.add_argument("--release", choices=guided.assistant.RELEASES, default=RELEASE)
    cli.add_argument("--only", choices=tuple(guided.client.PROFILES),
                     help="Run one combination in a new private directory after a partial run")
    args = cli.parse_args()
    release = args.release
    sizes = KITS
    if release in (guided.BOARD, guided.SEAT):
        rows = guided._base_catalog(args.media, release)["artifacts"]
        sizes = {k: next((r["size"], r["sha256"]) for r in rows
                         if r["name"] == original.filename(*k, release=release)) for k in KITS}
    media, catalog, output = args.media, args.catalog, args.output
    os.umask(0o077)
    _require(sys.version_info[:2] == (3, 12) and output.resolve() == output
             and not output.is_relative_to(media.resolve()) and not output.is_relative_to(catalog.resolve()), ERROR)
    raw = _read(catalog / "delivery.json", 65536)
    receiver = _read(catalog / "Receive.pyz", 4 << 20)
    manifest = sha256(raw).hexdigest()
    _require(guided.catalog(media, catalog, check=True, release=release) == manifest
             and _read(catalog / "Receive.pyz", 4 << 20) == receiver, ERROR)
    output.mkdir(mode=0o700)
    with test_signer(raw, release=release) as (credentials, previous):
        for edition, arch in KITS:
            name = f"{edition}-{arch}"
            if args.only and name != args.only:
                continue
            proof = output / name
            with stable_run.attempt(proof, media) as (work, report):
                tool = work / "Receive.pyz"
                tool.write_bytes(receiver)
                folder = work / "delivery"
                issued = guided.issue(media, catalog, folder, edition, arch, release=release, **credentials)
                try:
                    _require(issued == verify._select(raw, original.filename(edition, arch, release=release),
                                                      "institution"), ERROR)
                    details = exercise(tool, folder, edition, arch, credentials["fingerprint"], previous, manifest,
                                       release=release, sizes=sizes)
                finally:
                    # Do not leave a usable test signature with a failed trial.
                    for item in (SIGNATURE, KEY):
                        (folder / item).unlink(missing_ok=True)
                report.update(**details, passed=True, synthetic=True, signed_by_test_key=True,
                              production_approved=False, catalog_sha256=manifest, receiver_sha256=digest(tool))
            _require(json.loads(_read(proof / "summary.json", 8192)) == dict(report, scratch_removed=True)
                     and set(p.name for p in proof.iterdir()) == {"summary.json", "verified.json"}, ERROR)
            print(name, "verified with a disposable key, temporary copies removed", flush=True)


if __name__ == "__main__":
    main()
