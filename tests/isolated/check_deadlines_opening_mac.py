"""Exercise the actual deadline inspector on disposable offline Mac builds and loopback Nginx."""
from argparse import ArgumentParser
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import signal
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_inspection_mac as reference
from scripts import build_deadlines_opening as kit
from scripts.qa_files import _cli_path, _read

# Each edition's pinned installer must contain the same reviewed build inputs
# as the baseline. Only then will _prepare build the web runtime once for both.
runner = kit._private(reference, "4a7ed712d213509ba08fcd6c62465f63dbdd8e9415da97b19bff654550586079")
trial = kit._private(runner.trial, "388204493112cb8356d45bb160b4f9fd18c72f60f6ce675b704136a92c8c3549")
runner.trial = trial
trial.current = kit.previous.site
trial.latest = kit.components.release
live = runner.live


def local(tool, room, env, profile):
    edition = room.name
    expected = trial.expected(room, edition)
    original = trial.snapshot(room)
    wrong = "standard" if edition == "google" else "google"
    rejected = runner._probe(tool, room, env, expect=wrong, success=False)
    assert rejected["installation"] == "edition" and rejected["packages"] == "not_checked"
    assert trial.snapshot(room) == original
    if edition == "standard":
        # Exercise package integrity separately from version and manifest checks.
        path = room / "source/web/node_modules/client-only/index.js"
        assert path.resolve(strict=True) == path and path.stat().st_nlink == 1 and not path.stat().st_size
        mismatch = room.parent / "difference"
        try:
            path.write_bytes(b"// disposable package test\n")
            changed = runner._probe(tool, room, env, save=mismatch, success=False)
            assert changed["installation"] == "verified" and changed["packages"] == "difference"
            assert not (mismatch / "installed.cdx.json").exists()
            report = json.loads((mismatch / "review.json").read_bytes())
            assert [r["name"] for r in report["components"] if r["status"] == "mismatch"] == ["client-only"]
        finally:
            path.write_bytes(b"")
        original = trial.snapshot(room)

    target = room.parent / ("inventory-" + edition)
    result = runner._probe(tool, room, env, save=target)
    assert result["packages"] == "verified" and trial.snapshot(room) == original
    rows = json.loads((target / "review.json").read_bytes())["components"]
    assert expected == Counter((r["ecosystem"], r["name"], r["version"], r["status"]) for r in rows)
    raw = _read(target / "installed.cdx.json", 256 << 10)
    doc = json.loads(raw)
    assert doc["specVersion"] == "1.6" and doc["bomFormat"] == "CycloneDX"
    properties = {r["name"]: r["value"] for r in doc["metadata"]["properties"]}
    assert properties["autograde:release"] == kit.RELEASE
    assert properties["autograde:kit-sha256"] == profile["installer_sha256"]
    assert properties["autograde:input-bom-sha256"] == profile["bom_sha256"]
    assert properties["autograde:target"] == trial.TARGET and properties["autograde:edition"] == edition
    components = [doc["metadata"]["component"], *doc["components"]]
    actual = Counter(((r["group"] + "/" if r.get("group") else "") + r["name"], r["version"]) for r in components)
    assert actual == Counter((r["name"], r["version"]) for r in rows if r["status"] in ("present", "tool"))
    return dict(local=True, wrong_edition_refused=True, package_difference_tested=edition == "standard",
                installed_components=len(components), cdx_sha256=kit.digest(raw), input_bom=profile["bom_sha256"])


def check(media):
    proof = kit.build(media, media / kit.FOLDER, check=True)
    raw = _read(media / (kit.FOLDER + ".zip"), 512 << 10)
    assert kit.digest(raw) == proof["zip_sha256"] == kit.ARCHIVE
    with ZipFile(BytesIO(raw)) as desk:
        app = desk.read(kit.FOLDER + "/site/Inspect.pyz")
    assert kit.digest(app) == kit.INSPECTOR
    profiles = kit.components.inventory(media)["profiles"]
    results = {}
    with runner.exclusive_rehearsal(), TemporaryDirectory(dir="/private/tmp", prefix="ag-deadline-mac-") as tmp:
        root = Path(tmp).resolve(strict=True)
        tool = root / "tool/Inspect.pyz"
        trial.put(tool, app)
        env = trial.environment(root)
        manifests = runner._prepare(media, root, env)
        tls = live._certificate(root)
        (root / "empty-ca").mkdir(mode=0o700)
        env.update(SSL_CERT_FILE=str(root / "ca.pem"), SSL_CERT_DIR=str(root / "empty-ca"))
        ports = [*live._ports(2), 18082, 18081, 18080]
        assert len(set(ports)) == 5
        config, locations = live.settings(root, ports)
        origin = root / "web"
        for edition, manifest in manifests.items():
            room = root / edition
            for name in ("node_modules", ".next"):
                (origin / name).rename(room / "source/web" / name)
            origin = room / "source/web"
            trial.metadata(room, manifest)
            path = room / "deployment.json"
            profile = json.loads(path.read_bytes())
            profile.update(web_url=f"https://{runner.HOST}:{ports[0]}", api_url=f"https://{runner.HOST}:{ports[1]}",
                           tls_certificate=str(root / "leaf.pem"), tls_key=str(root / "leaf.key"),
                           allowed_cidrs=[runner.HOST + "/32"], google_client_enabled=edition == "google")
            trial.deploy.write_json(path, profile)
            result = local(tool, room, env, profiles[edition + "-" + trial.TARGET])
            result["live"] = runner._live(tool, room, env, ports, tls, config, locations, result["cdx_sha256"])
            results[edition] = result
        assert _read(tool, len(app)) == app
    assert not os.path.lexists(root) and set(results) == {"standard", "google"}
    return dict(passed=True, platform=trial.TARGET, release=kit.RELEASE, editions=results, zip_sha256=kit.ARCHIVE,
                tool_sha256=kit.INSPECTOR, production_approved=False, simulated_installation_state=True,
                loopback_only=True, anonymous_api_fixture=True, real_authentication=False, real_packages=True,
                web_builds=1, next="16.4.6", nginx="1.31.10", temporary_removed=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -IB on the prepared Apple Silicon host as a regular user.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(args.media), sort_keys=True, indent=2))
