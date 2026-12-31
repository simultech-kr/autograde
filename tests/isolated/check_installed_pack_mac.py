"""Exercise Installed-Pack.pyz on real offline Python/Next package trees.

Use one web build for two verified ZIPs with identical web inputs. Installation
metadata is synthetic. No server, accounts, database, authentication or grading.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256, sha512
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts/deploy")]
from check_portal_health_kit import deploy, latest, live, put, site
from scripts import build_history_site as current, build_installed_pack as kit
from scripts.installation_review import python_env, web
from scripts.portal_components import dependency_sources, readiness_inventory as inv
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _read, _cli_path

TARGET = "macos-arm64"
EDITIONS = {"standard": 12, "google": 20}
SCHEMAS = ROOT / "build/notices52"


def environment(root):
    return dict(PATH=f"{live.NODE.parent}:/usr/bin:/bin:/usr/sbin:/sbin", LANG="C.UTF-8",
                HOME=str(root), TMPDIR=str(root) + "/", NEXT_TELEMETRY_DISABLED="1", NODE_ENV="production",
                CI="1", PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_CONFIG_FILE=os.devnull,
                PIP_NO_CACHE_DIR="1", npm_config_offline="true", npm_config_userconfig=os.devnull)


def offline(media, root, edition):
    # The production npm cache is shared by the two editions. Check every Mac
    # tarball in the pinned bundle before reusing the temporary cache copy.
    data, digest = dependency_sources._bundle(media, edition, TARGET)
    cache = root / "npm/_cacache/content-v2/sha512"
    count = 0
    wheels = 0
    with ZipFile(BytesIO(data)) as bundle:
        manifest = json.loads(bundle.read("dependencies.json"))
        assert manifest["target"] == TARGET and manifest["release"] == "R10.49.18-" + edition
        for member, checksum in manifest["files"].items():
            body = bundle.read(member)
            if member.startswith("npm/"):
                pin = sha512(body).hexdigest()
                assert checksum == "sha512:" + pin
                archive = cache / pin[:2] / pin[2:4] / pin[4:]
                assert archive.read_bytes() == body
                count += 1
            else:
                assert checksum == "sha256:" + sha256(body).hexdigest()
                assert member.startswith("wheels/") and member.endswith(".whl")
                if Path(member).name.split("-", 1)[0] in dependency_sources.medium.QA:
                    continue
                put(root / edition / member, body)
                wheels += 1
    assert count == 68 and wheels == EDITIONS[edition], (count, wheels)
    return digest


def install_python(room, env):
    # Match deploy.build_runtime's hash-locked wheel installation. All pip
    # subprocesses are restricted to the release's local dependency directory.
    py = room / ".venv/bin/python"
    for args in ([sys.executable, "-IB", "-m", "venv", room / ".venv"],
                 [py, "-IB", "-m", "pip", "install", "--no-index", "--find-links", room / "wheels",
                  "--require-hashes", "--only-binary=:all:", "-r", room / inv.REQUIREMENTS],
                 [py, "-IB", "-m", "pip", "install", "--no-index", "--no-deps", "--force-reinstall",
                  room / inv.WHEEL],
                 [py, "-IB", "-m", "pip", "check"]):
        with live.child(args, room, env) as proc:
            assert proc.wait(timeout=120) == 0, "offline Python dependency installation"


def source(media, room, edition, payload):
    archive = media / ("Autograde-Portal-Review-" + current.VERSION) / "candidate/portal"
    data = _read(archive / ("Autograde-Portal-" + edition + ".zip"), 16 << 20)
    assert sha256(data).hexdigest() == latest.INSTALLERS[edition, 2]
    files = verified_server(BytesIO(data), edition, latest.ARCHIVES[edition])
    for name, body in files.items():
        if name.startswith("source/"):
            put(room / name, body)
    manifest = json.loads(files[site.MANIFEST])
    assert site._digest(manifest) == current.MANIFESTS[edition]
    assert all(files["source/" + name] == body for name, body in payload.items())
    return manifest


def metadata(room, manifest):
    profile = json.loads((room / "source/config/deployment/institution-macos.example.json").read_bytes())
    profile.update(install_dir=str(room), platform="macos", http_server="uvicorn-asgi",
                   instructor_assignment_languages="python",
                   runner_image="registry.example.edu/lab/grader@sha256:" + "a" * 64,
                   web_url="https://portal.invalid", api_url="https://api.invalid")
    (room / "run").mkdir(mode=0o700)
    deploy.write_json(room / "deployment.json", profile)
    state = dict(status="installed", source_manifest=manifest, web_runtime_sha256=deploy.web_runtime_digest(room),
                 release_id=deploy.release_id(profile, manifest))
    deploy.write_json(room / "installation.json", state)


def expected(room, edition):
    python = python_env.inspect(room / ".venv", (room / inv.REQUIREMENTS).read_bytes(),
                                (room / inv.WHEEL).read_bytes())
    node = web.inspect(room / "source/web", (room / inv.LOCK).read_bytes(),
                       (room / "source/web/package.json").read_bytes())
    assert Counter(row["status"] for row in python) == {"present": EDITIONS[edition] + 1, "tool": 1}
    assert Counter(row["status"] for row in node) == {"present": 66, "optional_absent": 32}
    assert {r["name"] for r in node if r["optional"] and r["status"] == "present"} == {
        "@img/colour", "@img/sharp-darwin-arm64", "@img/sharp-libvips-darwin-arm64",
        "@next/swc-darwin-arm64", "detect-libc", "semver", "sharp"}
    return Counter((kind, row["name"], row["version"], row["status"])
                   for kind, rows in (("python", python), ("npm", node)) for row in rows)


def snapshot(folder):
    # Do not follow venv interpreter links or generated executable aliases.
    return {str(path.relative_to(folder)): web._stamp(path.lstat()) for path in folder.rglob("*")}


def run(tool, room, env, *, difference=False, cdx=False):
    args = [sys.executable, "-ISB", tool, "--root", room]
    if cdx:
        args.append("--cyclonedx")
    result = subprocess.run(args, cwd=room.parent, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=130)
    assert result.returncode == int(difference), ("cli status", result.returncode, difference, cdx)
    raw = result.stdout
    for value in (str(room.parent).encode(), b"portal.invalid", b"api.invalid", b"SUPPLIER_TEST_CHANGE"):
        assert value not in raw and value not in result.stderr
    if cdx and difference:
        assert raw == b""
        return None, None
    assert not result.stderr
    data = json.loads(raw)
    if cdx:
        assert data["bomFormat"] == "CycloneDX" and data["specVersion"] == "1.6"
    else:
        assert raw == (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
        assert data["schema"] == "autograde.installed-pack.v1" and data["release"] == current.VERSION
        assert data["target"] == TARGET and data["edition"] == room.name
        assert data["code"] == ("difference" if difference else "ok") and data["production_approved"] is False
    return data, raw


def validate_cdx(root, env, expected_hashes):
    reply = subprocess.run([SCHEMAS / "schema-venv/bin/python", "-IB", HERE / "check_cyclonedx_schema.py",
                            "--schemas", SCHEMAS / "schemas", "--documents", root],
                           cwd=root, env=env, capture_output=True, check=True, timeout=60)
    record = json.loads(reply.stdout)
    assert record["ok"] and record["document_count"] == 2 and record["document_sha256"] == expected_hashes
    return record


def negative(tool, room, env):
    # Keep the installed module's package.json, version and name unchanged.
    file = room / "source/web/node_modules/client-only/index.js"
    manifest = file.with_name("package.json")
    original = file.read_bytes()
    before = manifest.read_bytes()
    assert file.is_relative_to(room) and file.resolve(strict=True) == file and file.stat().st_nlink == 1
    try:
        file.write_bytes(original + b"\n// SUPPLIER_TEST_CHANGE\n")
        failed, _ = run(tool, room, env, difference=True)
        problems = [(r["name"], r["status"]) for r in failed["components"]
                    if r["status"] not in ("present", "tool", "optional_absent")]
        assert problems == [("client-only", "mismatch")]
        run(tool, room, env, cdx=True, difference=True)
    finally:
        file.write_bytes(original)
    assert manifest.read_bytes() == before and file.read_bytes() == original
    return run(tool, room, env)[0]["components"]


def check(media, folder):
    before = kit.build(media, folder, check=True)
    tool = folder / kit.COMMAND
    payload = live.sources(media)
    del payload["web/README.md"]  # Not included in either server's deployment files.
    observed, hashes = {}, {}
    sample = None
    with TemporaryDirectory(dir="/private/tmp", prefix="ag-pack-mac-") as tmp:
        root = Path(tmp).resolve(strict=True)
        env = environment(root)
        for edition in EDITIONS:
            room = root / edition
            room.mkdir(mode=0o700)
            source(media, room, edition, payload)
        live.prepare(root, payload, env)
        origin = root / "web"
        for edition, count in EDITIONS.items():
            room = root / edition
            bundle = offline(media, root, edition)
            install_python(room, env)
            for name in ("node_modules", ".next"):
                (origin / name).rename(room / "source/web" / name)
            origin = room / "source/web"
            metadata(room, json.loads((room / site.MANIFEST).read_bytes()))
            reference = expected(room, edition)
            initial = snapshot(room)
            data, raw = run(tool, room, env)
            rows = data["components"]
            assert reference == Counter((r["ecosystem"], r["name"], r["version"], r["status"]) for r in rows)
            absent = sorted(r["name"] for r in rows if r["direct_notice"] is False and r["status"] == "present")
            assert absent == ["@img/sharp-libvips-darwin-arm64", "@next/env", "@next/swc-darwin-arm64",
                              "client-only", "saxes"]
            document, encoded = run(tool, room, env, cdx=True)
            components = [document["metadata"]["component"], *document["components"]]
            actual = Counter(((r["group"] + "/" if r.get("group") else "") + r["name"], r["version"])
                             for r in components)
            assert actual == Counter((r["name"], r["version"]) for r in rows if r["status"] in ("present", "tool"))
            assert snapshot(room) == initial
            name = edition + ".cdx.json"
            put(root / name, encoded)
            hashes[name] = sha256(encoded).hexdigest()
            if edition == "standard":
                sample = raw
                assert negative(tool, room, env) == rows
            observed[edition] = dict(archive_sha256=latest.INSTALLERS[edition, 2], offline_sha256=bundle,
                                     files_unchanged=len(initial), checked_rows=len(rows),
                                     python_dependencies=count, own_python=1, installer_tools=1,
                                     npm_installed=66, npm_optional_absent=32, observed=len(components),
                                     missing_direct_notice=absent, cdx_sha256=hashes[name])
        schema = validate_cdx(root, env, hashes)
    assert not root.exists() and before == kit.build(media, folder, check=True) and sample
    return dict(passed=True, target=TARGET, release=current.VERSION, real_packages=True,
                simulated_installation_state=True, production_approved=False, server_started=False,
                temporary_removed=True, cli_sha256=before["entries"][kit.COMMAND],
                sample_sha256=sha256(sample).hexdigest(), semver_rebuilt=True, web_builds=1,
                unchanged_manifest_payload_change_detected=True, difference_cdx_withheld=True,
                repaired=True, editions=observed, cyclonedx=schema), sample


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("media", "folder", "sample"):
        parser.add_argument("--" + option, type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        parser.error("Use the prepared Apple Silicon Mac with Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    assert not os.path.lexists(args.sample) and args.sample.parent.resolve(strict=True) == args.sample.parent
    record, example = check(args.media, args.folder)
    put(args.sample, example)
    print(json.dumps(record, sort_keys=True, indent=2))
