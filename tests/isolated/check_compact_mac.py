"""Check locally built, trusted compact Mac kits in fresh disposable directories.

Use python3.12 -IB. Requires a local Docker engine with the pinned ARM64 image,
Node.js 26, npm and nginx. Do not supply third-party ZIPs or an existing install.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_backup_kit import IMAGE, _check_release, _local_docker, offline
from scripts.build_compact_portal import make_tool, select_release
from scripts.portal_setup import driver


def unpack(kits, edition, root, *, release_number=51):
    release = select_release(release_number)
    name = f"Autograde-Compact-{edition}-macos-arm64.zip"
    # A reduced kit can contain only the two macOS archives. Trust their
    # individual digests from this release's independently pinned full index.
    index = HERE.parents[1] / f"docs/testing/assets/compact{release_number}/SHA256SUMS"
    trusted = offline.local(index, 4096)
    assert sha256(trusted).hexdigest() == (driver.SUMS_PIN if release_number == 51 else release.SUMS_PIN)
    digest, = (row for row in trusted.decode("ascii").splitlines() if row.endswith("  " + name))
    sums = offline.local(kits / "SHA256SUMS", 64 << 10).decode().splitlines()
    assert [line for line in sums if line.endswith("  " + name)] == [digest]
    raw = offline.local(kits / name, 256 << 20)
    pin = sha256(raw).hexdigest()
    assert digest == pin + "  " + name
    root.mkdir(mode=0o700)
    with ZipFile(BytesIO(raw)) as z:
        assert sum(m.file_size for m in z.infolist()) <= 256 << 20
        for item in z.infolist():
            assert Path(item.filename).name == item.filename and "\\" not in item.filename
            assert stat.S_ISREG(item.external_attr >> 16)
            with (root / item.filename).open("xb") as f:
                f.write(z.read(item))
    assert sha256((root / "server.tar.gz").read_bytes()).hexdigest() == release.ARCHIVES[edition]
    body = (root / "manifest.json").read_bytes()
    # The adjacent checksum file cannot authenticate executable code.
    with ZipFile(root / "tool.pyz") as tool:
        assert tool.getinfo("reference.json").file_size <= 16 << 20
        expected = make_tool(body, json.loads(tool.read("reference.json")), version=release.VERSION)
    assert all((root / path).read_bytes() == content for path, content in expected.items())
    manifest = json.loads(body)
    assert (manifest["edition"], manifest["release"], manifest["target"]) == (edition, release.VERSION, "macos-arm64")
    assert manifest["wheel_sha256"] == release.WHEEL and manifest["production_approved"] is False
    return pin, manifest


def exercise(kits, edition, work, endpoint, *, release_number=51):
    release = select_release(release_number)
    root, kit, target = work / "media", work / "class-kit", work / "s"
    pin, profile = unpack(kits, edition, root, release_number=release_number)
    env = dict(PATH=os.environ["PATH"], HOME=str(work), TMPDIR=str(work), LANG="en_US.UTF-8",
               DOCKER_HOST=endpoint, PYTHONDONTWRITEBYTECODE="1")

    def run(*cmd, cwd=root, code=0):
        child = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=600)
        if child.returncode != code:
            raise RuntimeError(f"{edition} {cmd[0]} exited {child.returncode}: {child.stderr[-512:]!r}")
        return child.stdout

    prepare = (sys.executable, "-ISB", "prepare.py")
    run(*prepare, "--output", "../class-kit")
    activated = run("/bin/sh", "-ec", '. ../class-kit/offline.sh; exec "$1" -ISB -c "$2"',
                    "activate", sys.executable, "import json,os; print(json.dumps(dict(os.environ)))")
    options = offline.exports(kit)
    actual = json.loads(activated)
    assert all(actual.get(key) == value for key, value in options.items())
    env.update({key: actual[key] for key in options})
    source = kit / "Autograde-Institution-Python/source"
    manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
    revision = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert release.RELEASES[revision] == (edition, release_number)
    settings = json.loads((source / "config/deployment/institution-macos.example.json").read_bytes())
    settings.update(install_dir=str(target), google_client_enabled=edition == "google",
                    web_url="https://127.0.0.1:24310", api_url="https://127.0.0.1:24300",
                    allowed_cidrs=["127.0.0.1/32"], runner_image=IMAGE,
                    tls_certificate=str(work / "unused.pem"), tls_key=str(work / "unused.key"))
    config = work / "profile.json"
    config.write_text(json.dumps(settings))

    def deploy(action):
        output = run(sys.executable, "-ESB", source / "scripts/deploy/deploy.py",
                     action, "--profile", config, cwd=source)
        reply = json.loads(output.splitlines()[-1])
        assert reply["ok"] is True
        return reply["result"]

    assert deploy("plan")["will_change"] is False and not target.exists()
    for status in ("installed", "already-installed"):
        result = deploy("install")
        assert result["status"] == status and result["started"] is False
    identity = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    if release_number == 52:
        assert identity == release.MANIFESTS[edition]
    suffix = identity[:16]
    _check_release(target, source, settings["installation_id"] + "-" + suffix, env)
    run(target / ".venv/bin/python", "-IB", "-m", "pip", "check", cwd=target)
    report = json.loads(run(*prepare, "--inspect", target))
    assert report["ok"] is True and report["differences"] == [] and not any(report["unexpected"].values())
    assert report["server_sha256"] == release.ARCHIVES[edition] and report["edition"] == edition
    assert report["release"] == release.VERSION and report["target"] == "macos-arm64"
    assert report["checked_components"] == len(profile["packages"]) + 3
    # Replace one byte of a regular file in this temporary install only, keeping the original length.
    name = "source/web/package-lock.json"
    lock = target / name
    assert lock.resolve(strict=True) == lock and lock.stat().st_nlink == 1
    original = lock.read_bytes()
    assert original.startswith(b"{")
    lock.write_bytes(b"[" + original[1:])
    changed = json.loads(run(*prepare, "--inspect", target, code=1))
    assert changed["ok"] is False
    difference, = changed["differences"]
    assert difference["issues"] == [{"path": name, "reason": "content"}]
    return dict(**report, zip_sha256=pin, offline_environment_checked=True, plan_read_only=True,
                installed=True, repeat_install=True, server_wheel_checked=True, pip_check=True,
                tamper_detected=True, tamper_exit=1, services_started=False, synthetic=True)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--kits", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--release", type=int, choices=(51, 52), default=51)
    args = parser.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 12) or not os.getuid() or offline.host() != "macos-arm64":
        parser.error("Use an ordinary account with Python 3.12 and assertions enabled on Apple Silicon")
    os.umask(0o077)
    output = offline._new(args.output)
    endpoint = _local_docker()
    results = {}
    for edition in ("standard", "google"):
        with TemporaryDirectory(dir="/private/tmp", prefix="ag-compact-") as tmp:
            results[edition] = exercise(args.kits.absolute(), edition, Path(tmp), endpoint, release_number=args.release)
        print(edition, "OK", flush=True)
    with output.open("x") as f:
        f.write(json.dumps(results, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
