"""Build an approved institution delivery on a disposable Ubuntu 24.04 amd64 guest.

The host supplies a reviewed R10.49.18 setup ZIP or an R10.49.19 release
directory (server tarball + Web-Class.pyz) or an R10.49.23–R10.49.25 / R10.49.27–R10.49.30 delivery tarball,
its offline ZIP, the official Node.js
Linux tarball, CPython runtime.tar (bin and lib, as in check_ubuntu_python_wheel)
and a local Ubuntu image ID with libsqlite3 + libatomic1. No host directories,
external networking, Docker socket, credentials, or grader in the guest.
"""
import argparse
from contextlib import nullcontext
import hashlib
import io
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import platform
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import URLError
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler

SETUP = "7bd976f1a2727b4edda8ba7299f4d08b64a8ec16510c25241a1917ccfdbf4529"
PINS = {
    "runtime": "ebd68c3fa29faceabb9f41d0b9d2553f40313ed82eac2a82acf70f3e0e4d32f4",
    "node": "1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd",
    "standard": "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d",
    "google": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
}
BASE = "http://127.0.0.1:18082"
COMPARE = "6021de5a13a82042e383239eea12c81587c9b0bf258e39783701b33e2e0631ea"
COHORT_COMPARE = "6bfc27cf733fc79d15e7d824a756e69a4d62210d411e241eeb2d9acc2d4b1b35"
BULK_COMPARE = "079194073461cc7983f1c53b9391ed2e21e39c846fad7e24433b73087ae3d55c"
BULK_STUDIO = "6d450864ebfd7f0884e3b273aa15fcc77147018bc320a74631974029fe42d153"
POINTS = {
    "standard": "4812eaeec1f5195704a4d8b8b3b47476b5b155c59c0eea5418905d6a8e8a84e6",
    "google": "04182ab4a538a50b748d08c401d08a86515659a687b99d2609a8d6f5f520efe6",
}
POINTS_STUDIO = "705e8b818d8541c2a4399636d81049d145a91584a41c62839cece5e60eb5691d"
POINTS_COMPARE = "65e14325126cd3a081c316bb3c2a85335a11757b42eb0dac8c7b4f56d0c14793"
POINTS_INDEX = "fb92d79d5a39e4b9472f965c9b0b468faf3864b580731f9b734771ff3a01e775"
RECEIPT_COMPARE = "e9032b8737eb37eab29cdcf4023c6bbfaf0d0a4d83b7f49e7b0f9077a5d20d9d"
RECEIPT_INDEX = "1036a5ef5809ba3e01f33b878e176a2ce65589aec2c81800ae5d48c64cdb3192"
PORTAL_COMPARE = "381753b47d278dc01dbcf91a12e0a33a321f0e70cc15e5d54313a5e4c75101ed"
PORTAL_INDEX = "ed53ab1b1119aa7d14e84b117e38c19d8dd304002deebc235e5b7ab89a270dad"
FEEDBACK_STUDIO = "feeab9d3a2fbc817c2d2d9c49e41ad54d173d7c0eb2c20134eee6978a7f3c768"
FEEDBACK_COMPARE = "3c19fada4b4882560519fe3b201d5366d236b250d7c9dafa842b161ce5ef5bee"
FEEDBACK_INDEX = "5230cd7d447bb13e87204add34ad93e98d508b9025a50e49f589e88ff393f1af"
COHORT_RESTORE = "1db7bbd299035a9141a8612ed111d47aeb425a55d14c32a9d911108bb218a3ec"
VENDOR_PROOF = "0324ca5c4e4fd362a1d60db7d6003fcaedbfc439709813822a5d1a3229a55013"
GUEST = r"""
set -euo pipefail
cd /tmp
umask 077
tar xf -
sha256sum -c inputs
tar xf runtime.tar
mkdir home node
tar xzf node.tgz --strip-components=1 -C node
export PATH="/tmp/node/bin:/tmp/bin:$PATH" LD_LIBRARY_PATH=/tmp/lib HOME=/tmp/home
export NEXT_TELEMETRY_DISABLED=1
if [[ -f setup.zip ]]; then
  python3 -ISB -m zipfile -e setup.zip .
  sha256sum --quiet -c SHA256SUMS
  python3 -ISB setup.py --prepare --offline --target ubuntu-amd64 --edition "$1"
  (cd server; sha256sum -c --quiet SHA256SUMS)
fi
if [[ ! -d locks ]]; then
  python3 -ISB server/prepare_offline_classroom.py activate --release server/"$1" \
    --bundle offline/"$1"/ubuntu-amd64.zip --cache /tmp/cache > offline.env
  source offline.env
fi
if [[ -f setup.zip ]]; then
  python3 -ISB setup.py --stage-install --offline --target ubuntu-amd64 --edition "$1"
else
  mkdir server/installation
  tar -C server/installation -xzf server/"$1"/Autograde-Institution-Python.tar.gz
fi
cd server/installation
(cd Autograde-Institution-Python; sha256sum --quiet -c SHA256SUMS)
cd /tmp
python3 -ISB check.py --guest --edition "$1" --verified-release "$2"
"""


def require(accepted, message):
    if not accepted:
        raise ValueError(message)


def release_inputs(folder, edition):
    # Select the edition from the release registry rather than trusting the
    # downloaded archive to tell us which of the two variants it contains.
    preparer = Path(__file__).resolve().parents[2] / "scripts/prepare_offline_classroom.py"
    registry = runpy.run_path(str(preparer))
    release = registry["WEB_RELEASES"]["R10.49.19-" + edition]
    return {
        "server/prepare_offline_classroom.py": (preparer, hashlib.sha256(preparer.read_bytes()).hexdigest()),
        f"server/{edition}/Autograde-Institution-Python.tar.gz": (folder / registry["KIT"], release.kit),
        f"server/{edition}/Web-Class.pyz": (folder / registry["WEB"], release.wrapper),
    }


def delivery_inputs(kit, edition, compare):
    """Choose the release from the approved archive digest, never the comparison tool."""
    repository = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repository))
    try:
        from scripts import build_opening_inventory as opening
        from scripts.classroom_maintenance import FEEDBACK, PORTAL, RECEIPT
        from scripts.prepare_python_readiness_update import BULK, COHORT, DELIVERY
    finally:
        sys.path.pop(0)
    kit = Path(os.path.abspath(kit))
    raw = opening.offline.local(kit, 16 << 20)
    digest = hashlib.sha256(raw).hexdigest()
    versions = {DELIVERY[edition]: ("R10.49.23", COMPARE), COHORT[edition]: ("R10.49.24", COHORT_COMPARE),
                BULK[edition]: ("R10.49.25", BULK_COMPARE),
                POINTS[edition]: ("R10.49.27", POINTS_COMPARE),
                RECEIPT[edition]: ("R10.49.28", RECEIPT_COMPARE),
                PORTAL[edition]: ("R10.49.29", PORTAL_COMPARE),
                FEEDBACK[edition]: ("R10.49.30", FEEDBACK_COMPARE)}
    # .25 and .27–.30 internal builds are named after the edition. Never
    # forward its host-side name or permit a different edition or older build.
    named = kit.name == opening.offline.KIT or (
        kit.name == edition + ".tar.gz" and digest in (
            BULK[edition], POINTS[edition], RECEIPT[edition], PORTAL[edition], FEEDBACK[edition]))
    require(named and digest in versions and len(versions) == 7,
            "Expected the selected R10.49.23–R10.49.25 or R10.49.27–R10.49.30 delivery tarball")
    version, compare_digest = versions[digest]
    locks = opening._locks(raw, edition)
    helper = repository / "scripts/prepare_offline_classroom.py"
    files = {
        f"server/{edition}/{opening.offline.KIT}": (kit, digest),
        "server/prepare_offline_classroom.py": (helper, hashlib.sha256(helper.read_bytes()).hexdigest()),
    }
    if compare:
        compare = Path(os.path.abspath(compare))
        data = opening.offline.local(compare, 16 << 20)
        require(compare.name == "Autograde-Compare.pyz" and hashlib.sha256(data).hexdigest() == compare_digest,
                "Use the reviewed comparison tool for " + version)
        files[compare.name] = (compare, compare_digest)
    return files, locks, version


def delivery_cache(edition):
    helper = runpy.run_path("server/prepare_offline_classroom.py")
    locks = {file.name: file.read_bytes() for file in Path("locks").iterdir()}
    require(len(locks) == 5 and helper["baseline"](locks) == "R10.49.18-" + edition,
            "Invalid transfer lock set")
    cache = Path.cwd() / "cache"
    cache.mkdir(mode=0o700)
    status = helper["verify"](locks, Path.cwd() / "offline" / edition / "ubuntu-amd64.zip", cache)
    require(status["target"] == "ubuntu-amd64" and status["sha256"] == PINS[edition], "Wrong offline set")
    os.environ.update(helper["exports"](cache))
    return status


def installed_studio(root, version):
    """Render using only the installed wheel and its packaged lab, without a teacher session."""
    expected = {
        "R10.49.25": dict(sha256=BULK_STUDIO, bytes=18_495_891, dialog=True),
        "R10.49.27": dict(sha256=POINTS_STUDIO, bytes=18_498_224, dialog=True),
        "R10.49.28": dict(sha256=POINTS_STUDIO, bytes=18_498_224, dialog=True),
        "R10.49.29": dict(sha256=POINTS_STUDIO, bytes=18_498_224, dialog=True),
        "R10.49.30": dict(sha256=FEEDBACK_STUDIO, bytes=18_507_640, dialog=True),
    }
    require(version in expected, "No reviewed editor for this release")
    probe = """
import hashlib, json, sys
from pathlib import Path
from types import SimpleNamespace
from autograde import python_faculty_studio as studio
root = Path.cwd()
prefix = root / ".venv"
if Path(sys.prefix) != prefix or not Path(studio.__file__).resolve().is_relative_to(prefix):
    raise ValueError("Unexpected Python installation")
page = studio.render(SimpleNamespace(paths=SimpleNamespace(root=root / "data")), bulk=True)
print(json.dumps(dict(sha256=hashlib.sha256(page).hexdigest(), bytes=len(page), dialog=b'id="bulk-dialog"' in page)))
"""
    result = json.loads(subprocess.check_output(
        [root / ".venv/bin/python", "-IB", "-c", probe], cwd=root, timeout=60))
    require(result == expected[version],
            "Unexpected installed Python instructor studio")
    return result


def installed_vendor(root, deploy, manifest, digest, node):
    """Verify deploy.build_runtime's result without a manual apply or repair."""
    source = root / "source"
    web = source / "web"
    bundle = source / "scripts/deploy/web_vendor"
    installed = web / "node_modules/next/dist/compiled/semver"
    state = dict(web_runtime_sha256=digest, source_manifest=manifest)
    deploy.verify_installed_web(root, state)
    receipt = json.loads(subprocess.check_output([
        sys.executable, "-ISB", source / "scripts/next_semver_rebuild.py", "verify",
        "--web", web, "--candidate", bundle], timeout=60))
    require(receipt["ok"] is True and receipt["action"] == "verify" and receipt["status"] == "verified"
            and receipt["provenance_sha256"] == VENDOR_PROOF
            and receipt["replacement"]["component"] == "semver@7.8.6", "Unexpected vendor evidence")
    script = """
        const path = require.resolve("next/dist/compiled/semver");
        if (!require(path).satisfies("7.8.6", "^7.8.6")) process.exit(1);
        process.stdout.write(path);
    """
    loaded = subprocess.check_output([node, "-e", script], cwd=web, text=True,
                                     env=deploy.web_environment(node), timeout=20)
    require(loaded == str(installed / "index.js"), "Node resolved an unexpected semver module")
    return dict(component=receipt["replacement"]["component"], provenance_sha256=VENDOR_PROOF,
                files=receipt["replacement"]["files_sha256"], automatic=True, node_loaded=True)


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag == "script" and "src" in attrs:
            self.urls.add(attrs["src"])
        elif tag == "link" and attrs.get("rel") == "stylesheet":
            self.urls.add(attrs["href"])

    def handle_data(self, data):
        if self.in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def verified(self, role):
        require(self.title == role + " 포털 | Autograde", "Wrong portal title")
        require(all(re.fullmatch(r"/app/_next/static/[\w./-]+\.(?:css|js)", url)
                    and ".." not in url for url in self.urls), "Unexpected asset URL")
        require(all(any(url.endswith(s) for url in self.urls) for s in (".js", ".css")),
                "Portal scripts or styles missing")
        return self.urls


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Unexpected HTTP redirect from local portal")


def probe(child):
    browser = build_opener(ProxyHandler({}), NoRedirect())

    def get(path, mime):
        with browser.open(BASE + path, timeout=15) as response:
            require(response.geturl() == BASE + path and response.status == 200
                    and response.headers.get_content_type() in mime, "Unexpected HTTP response " + path)
            data = response.read(16 << 20)
            require(0 < len(data) < 16 << 20, "Empty or oversized response")
            return data

    for _ in range(100):
        require(child.poll() is None, "Next.js exited early")
        try:
            status = json.loads(get("/app/healthz", {"application/json"}))
            break
        except URLError:
            time.sleep(.2)
    else:
        raise ValueError("Next.js did not start")
    require(status == {"ok": True, "service": "autograde-instructor-web", "contract_version": "1"},
            "Unexpected portal health response")
    urls = set()
    pages = {}
    for path, role in (("/app", "교수자"), ("/app/student", "학생")):
        page = Assets()
        page.feed(get(path, {"text/html"}).decode())
        urls.update(page.verified(role))
        pages[path] = page.title
    for url in sorted(urls):
        get(url, {"text/css"} if url.endswith(".css") else {"text/javascript", "application/javascript"})
    return dict(pages=pages, assets=len(urls), health=status)


def restore_probe(root, deploy, profile, manifest, digest, tools):
    """Run only in the disposable guest, after the API, web, and Next.js processes exit."""
    checker = Path.cwd() / "check_cohort_restore.py"
    require(root == Path("/tmp/ubuntu-demo") and not root.is_symlink()
            and hashlib.sha256(checker.read_bytes()).hexdigest() == COHORT_RESTORE,
            "Use the approved restore check inside the disposable Ubuntu installation")
    # Mirror the profile and lock files normally persisted by the supervisor.
    # This sandbox builds the wheel and web directly (no access to a Docker socket).
    release = deploy.release_id(profile, manifest)
    deploy.write_json(root / "deployment.json", profile)
    deploy.write_json(root / "installation.json", dict(status="installed", source_manifest=manifest,
                      binaries=tools, web_runtime_sha256=digest, release_id=release))
    (root / "run/supervisor.lock").touch(mode=0o600, exist_ok=True)
    directory = Path.cwd() / "backups"
    directory.mkdir(mode=0o700)
    pilot = root / "pilot.csv"

    def backup():
        r = subprocess.run([root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli", "backup",
                            "--config", pilot, "--destination", directory, "--release-id", release],
                           cwd=root, timeout=90, capture_output=True)
        require(r.returncode == 0, "Could not create disposable classroom backup")
        return json.loads(r.stdout)["result"]

    def compare(snapshot, code):
        process = subprocess.run([sys.executable, "-ISB", checker, "--root", root, "--backup", snapshot["archive"],
                                  "--backup-sha256", snapshot["sha256"]],
                                 timeout=90, capture_output=True, text=True)
        require(process.returncode == (0 if code == "ok" else 2) and f" · {code} · " in process.stdout
                and not process.stderr and not list(root.glob(".check-restore-*"))
                and not list(root.glob(".verify-upgrade-*")),
                "Unexpected Ubuntu restore comparison for " + code + " · " +
                ("; ".join(re.findall(r" · ([a-z_]+) · ", process.stdout)) or "no status"))

    def inventory():
        return {p: hashlib.sha256(p.read_bytes()).digest() for p in
                (pilot, *(root / "data").rglob("*"), *directory.iterdir()) if p.is_file()}

    first = backup()
    latest = backup()
    original = inventory()
    compare(first, "backup_not_latest")
    compare(dict(latest, sha256="0" * 64), "backup_digest_mismatch")
    compare(latest, "ok")
    require(original == inventory(), "Backup comparison changed a classroom file")
    raw = pilot.read_bytes()
    try:
        pilot.write_bytes(raw + b"\n")
        compare(latest, "backup_not_current")
        require(pilot.read_bytes() == raw + b"\n", "Backup comparison overwrote a local edit")
    finally:
        pilot.write_bytes(raw)
    require(original == inventory(), "Backup comparison changed classroom data")
    return dict(latest=True, earlier_rejected=True, digest_rejected=True, settings_change_detected=True,
                contents_preserved=True, services_started_by_checker=False, production_restore=False)


def reviewed_index(version, comparison):
    """Check the tool before execution, then validate its report against the same release."""
    reviewed = {"R10.49.27": (POINTS_COMPARE, POINTS_INDEX),
                "R10.49.28": (RECEIPT_COMPARE, RECEIPT_INDEX),
                "R10.49.29": (PORTAL_COMPARE, PORTAL_INDEX),
                "R10.49.30": (FEEDBACK_COMPARE, FEEDBACK_INDEX)}
    if version not in reviewed:
        return None
    tool, index = reviewed[version]
    require(hashlib.sha256(comparison.read_bytes()).hexdigest() == tool,
            f"Expected the reviewed {version} comparison tool")
    return index


def guest(edition, version):
    root = Path.cwd() / "server/installation/Autograde-Institution-Python"
    source = root / "source"
    release = platform.freedesktop_os_release()
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    active = {f.parent.name for f in Path("/sys/class/net").glob("*/flags") if int(f.read_text(), 16) & 1}
    require(Path.cwd() == Path("/tmp") and os.getuid() == 1000 and active == {"lo"}
            and int(status["CapEff"], 16) == 0 and int(status["NoNewPrivs"]) == 1
            and release["ID"] == "ubuntu" and release["VERSION_ID"] == "24.04"
            and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 12)
            and not Path("/var/run/docker.sock").exists(), "Use the isolated Ubuntu guest")
    sys.path.insert(0, str(source / "scripts/deploy"))
    from deployment_config import validate_profile, render_installation, RUNTIME_DIRECTORIES
    import deploy
    # Profiles are inputs to installation, not files in the deployed snapshot.
    profile = json.loads((source / "config/deployment/institution-ubuntu.example.json").read_text())
    delivery = Path("locks").is_dir()
    require((delivery and version in ("R10.49.23", "R10.49.24", "R10.49.25", "R10.49.27", "R10.49.28", "R10.49.29", "R10.49.30")) or
            (not delivery and version == ("R10.49.18" if Path("setup.zip").exists() else "R10.49.19")),
            "Unexpected verified release")
    if delivery:
        transfer = delivery_cache(edition)
        root = Path.cwd() / "ubuntu-demo"
        root.mkdir(mode=0o700)
        deploy._copy_snapshot(source, root / "source", deploy.source_files(source))
        source = root / "source"
    google = edition == "google"
    profile.update(installation_id="ubuntu-demo", google_client_enabled=google, install_dir=str(root),
                   http_server="uvicorn-asgi", runner_image="example.edu/grader@sha256:" + "b" * 64)
    profile = validate_profile(profile)
    for name in RUNTIME_DIRECTORIES:
        (root / name).mkdir(mode=0o700, exist_ok=True, parents=True)
    (root / "pilot.csv").write_text(render_installation(profile, source, root)["pilot.csv"])
    manifest = deploy.source_files(source)
    deploy.require_google_runtime(profile, source, manifest)
    wheel = deploy._server_wheel(manifest)
    require(wheel and (b"google-auth==" in (source / deploy.SERVER_REQUIREMENTS).read_bytes()) == google,
            "Unexpected release variant")
    tools = {name: shutil.which(name) for name in ("node", "npm")}
    packaged = not Path("setup.zip").exists()
    if packaged:
        require(not Path("candidate").exists() and not os.path.lexists(source / "web/node_modules")
                and not os.path.lexists(source / "web/.next"), "Expected a clean institution source")
    trial = Path.cwd() / "trial"
    if Path("candidate").exists():
        # Preserve the original project layout. globals.css imports the
        # design tokens shared with the Python-rendered portal.
        shutil.copytree(source, trial / "source")
    deploy.build_runtime(root, profile, wheel, tools)
    digest = deploy.web_runtime_digest(root)
    if packaged:
        verified = installed_vendor(root, deploy, manifest, digest, tools["node"])
    web = source / "web"
    sys.path.insert(0, str(Path(__file__).parent))
    from ubuntu_portal_sessions import serve
    with serve(root, profile, detailed=packaged) as sessions:
        results = dict(portal(tools, web, deploy), backend=sessions)
    require(deploy.web_runtime_digest(root) == digest, "Web runtime changed after startup")
    if packaged:
        require(installed_vendor(root, deploy, manifest, digest, tools["node"]) == verified,
                "Vendor evidence changed after service startup")
        results.update(release=version, vendor=verified, setup_zip_tested=False,
                       kit_sha256=hashlib.sha256((Path("server") / edition / "Autograde-Institution-Python.tar.gz").read_bytes()).hexdigest())
    if delivery:
        results.update(transfer=transfer, google_external_auth_tested=False, production_approved=False)
        if version in ("R10.49.25", "R10.49.27", "R10.49.28", "R10.49.29", "R10.49.30"):
            results["installed_bulk_studio"] = installed_studio(root, version)
        comparison = Path.cwd() / "Autograde-Compare.pyz"
        if comparison.exists():
            index = reviewed_index(version, comparison)
            output = Path.cwd() / "result"
            comparison_run = subprocess.run([sys.executable, "-ISB", comparison, "--root", root,
                                             "--edition", edition, "--output", output], timeout=240)
            report = output / "report.json"
            require(report.is_file() and report.resolve() == report and report.stat().st_size < 4 << 20,
                    "Missing or oversized installation comparison")
            raw = report.read_bytes()
            details = json.loads(raw)
            if index is not None:
                require(details.get("report_sha256") == index, "Unexpected installation review index")
            require(details["schema"] == "autograde.institution-files.v1" and details["release"] == version
                    and details["scope"] == edition + "/ubuntu-amd64" and details["kit_sha256"] == results["kit_sha256"]
                    and details["transfer_sha256"] == transfer["sha256"] and len(details["review"]) == 32
                    and details["production_approved"] is False and details["license_review_complete"] is False,
                    "Unexpected comparison metadata")
            if comparison_run.returncode or details["passed"] is not True:
                print(json.dumps(details["groups"], ensure_ascii=False), flush=True)
                raise ValueError("Installed files differ from reference")
            results.update(comparison=details, comparison_report_sha256=hashlib.sha256(raw).hexdigest(),
                           comparison_tool_sha256=hashlib.sha256(comparison.read_bytes()).hexdigest())
            require(deploy.web_runtime_digest(root) == digest, "Comparison changed the web runtime")
            if Path("check_cohort_restore.py").exists():
                require(version == "R10.49.24", "Restore check requires R10.49.24")
                results["backup_rehearsal"] = restore_probe(root, deploy, profile, manifest, digest, tools)
    if Path("candidate").exists():
        results["derivative"] = derived_web(tools, trial, deploy)
        require(deploy.web_runtime_digest(root) == digest, "Original web runtime changed")
    print(json.dumps(dict(os=release["PRETTY_NAME"], architecture=platform.machine(),
                          python=platform.python_version(), node=subprocess.check_output(
                              ["node", "-v"], text=True).strip(), edition=edition, web_sha256=digest,
                          physical_host=False, external_network=False, docker_grading=False,
                          **results), ensure_ascii=False))


def portal(tools, web, deploy):
    runtime = subprocess.Popen([tools["node"], "node_modules/next/dist/bin/next", "start",
                                "--hostname", "127.0.0.1", "--port", "18082"],
                               cwd=web, env=deploy.web_environment(tools["node"]))
    try:
        return probe(runtime)
    finally:
        runtime.terminate()
        runtime.wait(timeout=20)


def derived_web(tools, trial, deploy):
    # This trial has a separate npm installation and build directory. It is
    # never substituted for the unmodified release under test.
    web = trial / "source/web"
    deploy.execute([tools["npm"], "ci", "--ignore-scripts", "--offline", "--include=dev"],
                   cwd=web, env=deploy.web_environment(tools["node"], stage="install"))

    def check(action):
        summary = json.loads(subprocess.check_output([
            sys.executable, "-ISB", "next_semver_rebuild.py", action, "--web", web,
            "--candidate", Path.cwd() / "candidate"], timeout=60))
        require(summary["production_approved"] is False and summary["ok"] is True
                and summary["replacement"]["component"] == "semver@7.8.6", "Unexpected trial result")
        print(json.dumps(summary), flush=True)
        return summary["provenance_sha256"]

    receipt = check("apply")
    deploy.execute([tools["npm"], "run", "build"], cwd=web,
                   env=deploy.web_environment(tools["node"], stage="build"))
    build_digest = deploy.web_runtime_digest(trial)
    result = portal(tools, web, deploy)
    require(deploy.web_runtime_digest(trial) == build_digest, "Derived web runtime changed")
    require(check("verify") == receipt, "Candidate provenance changed")
    return dict(result, provenance_sha256=receipt, web_sha256=build_digest, production_approved=False)


def save_inspection(log, output, edition, kit_sha256, version="R10.49.29"):
    """Keep the actual guest result and recover its report only if the byte hash matches."""
    require(version in ("R10.49.29", "R10.49.30"), "Unsupported Ubuntu inspection release")
    tool, index = (FEEDBACK_COMPARE, FEEDBACK_INDEX) if version == "R10.49.30" else (PORTAL_COMPARE, PORTAL_INDEX)
    # Skip npm installation output. Never write the guest log or any host paths
    # to the verification directory.
    end = log.seek(0, os.SEEK_END)
    log.seek(max(0, end - (256 << 10)))
    lines = log.read().splitlines()
    require(lines and len(lines[-1]) < (256 << 10), "No Ubuntu inspection result")
    record = json.loads(lines[-1])
    report = record["comparison"]
    raw = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    require(len(raw) <= 65536 and hashlib.sha256(raw).hexdigest() == record["comparison_report_sha256"]
            and record["comparison_tool_sha256"] == tool and report["report_sha256"] == index
            and report["scope"] == edition + "/ubuntu-amd64" and record["edition"] == edition
            and record["release"] == report["release"] == version
            and record["kit_sha256"] == report["kit_sha256"] == kit_sha256
            and record["transfer"]["sha256"] == report["transfer_sha256"] == PINS[edition]
            and report["passed"] is True and len(report["review"]) == 32
            and record["os"].startswith("Ubuntu 24.04") and record["architecture"] == "x86_64"
            and all(record[k] is False for k in ("physical_host", "external_network", "docker_grading",
                                                  "google_external_auth_tested", "production_approved"))
            and report["license_review_complete"] is False and report["production_approved"] is False,
            "Ubuntu installation evidence does not match the verified delivery")
    output.mkdir(mode=0o700)
    for name, content in (("report.json", raw), ("result.json", lines[-1] + b"\n")):
        with (output / name).open("xb") as dest:
            dest.write(content)


def run(args):
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", args.ubuntu_image), "Use a local Ubuntu image ID")
    cpus = getattr(args, "cpus", 3)
    require(type(cpus) is int and 1 <= cpus <= 3, "Use one to three CPUs")
    compare = getattr(args, "compare", None)
    delivery = getattr(args, "delivery", None)
    require(not compare or delivery, "--compare requires --delivery")
    locks = {}
    if args.setup:
        version = "R10.49.18"
        inputs = {"setup.zip": (args.setup, SETUP)}
    elif delivery:
        require(not args.candidate, "The delivery must install its own vendor files")
        inputs, locks, version = delivery_inputs(delivery, args.edition, compare)
    else:
        version = "R10.49.19"
        require(not args.candidate, "The packaged release must install its own vendor files")
        inputs = release_inputs(args.release, args.edition)
    output = getattr(args, "output", None)
    if output is not None:
        require(version in ("R10.49.29", "R10.49.30") and compare,
                "--output requires R10.49.29 or R10.49.30 --delivery and --compare")
        output = output.absolute()
        require(output.parent.resolve(strict=True) == output.parent and not os.path.lexists(output),
                "Use a new output directory under a real parent")
    restore = getattr(args, "restore_check", None)
    if restore:
        require(version == "R10.49.24" and compare, "--restore-check requires R10.49.24 --delivery and --compare")
        inputs["check_cohort_restore.py"] = (restore, COHORT_RESTORE)
    inputs.update({
        f"offline/{args.edition}/ubuntu-amd64.zip": (args.offline, PINS[args.edition]),
        "node.tgz": (args.node, PINS["node"]),
        "runtime.tar": (args.runtime, PINS["runtime"]),
    })
    for name, (file, digest) in inputs.items():
        require(file.is_file() and not file.is_symlink() and file.stat().st_size < 150 << 20, "Invalid " + name)
        with file.open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, "Incorrect " + name)
    command = ["docker", "run", "--rm", "-i", "--pull=never", "--platform=linux/amd64", "--network=none",
               "--user=1000:1000", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--pids-limit=512", "--memory=5g", f"--cpus={cpus}", "--tmpfs=/tmp:rw,nosuid,nodev,exec,size=3400m",
               "--entrypoint=/bin/bash", args.ubuntu_image, "-ec", GUEST, "--", args.edition, version]
    # Preserve the original stdout protocol for all existing rehearsals.
    with (tempfile.TemporaryFile() if output else nullcontext()) as log, \
            subprocess.Popen(command, stdin=subprocess.PIPE, **({"stdout": log} if output else {})) as docker:
        with docker.stdin, tarfile.open(mode="w|", fileobj=docker.stdin) as out:
            for name, (file, _) in inputs.items():
                with file.open("rb") as stream:
                    entry = tarfile.TarInfo(name)
                    entry.size = os.fstat(stream.fileno()).st_size
                    out.addfile(entry, stream)
            out.add(Path(__file__), "check.py", recursive=False)
            out.add(Path(__file__).with_name("ubuntu_portal_sessions.py"), "ubuntu_portal_sessions.py", recursive=False)
            if args.candidate:
                tool = Path(__file__).resolve().parents[2] / "scripts/next_semver_rebuild.py"
                out.add(tool, "next_semver_rebuild.py", recursive=False)
                for name in ("provenance.json", "semver/index.js", "semver/package.json", "semver/LICENSE"):
                    path = args.candidate / name
                    require(path.resolve(strict=True) == path.absolute() and path.is_file()
                            and path.stat().st_size <= 128 << 10 and path.stat().st_nlink == 1, "Invalid candidate")
                    out.add(path, "candidate/" + name, recursive=False)
            sums = "".join(f"{pin}  {name}\n" for name, (_, pin) in inputs.items()).encode()
            for name, data in locks.items():
                entry = tarfile.TarInfo("locks/" + name)
                entry.size = len(data)
                out.addfile(entry, io.BytesIO(data))
                sums += f"{hashlib.sha256(data).hexdigest()}  {entry.name}\n".encode()
            entry = tarfile.TarInfo("inputs")
            entry.size = len(sums)
            out.addfile(entry, io.BytesIO(sums))
        if docker.wait():
            if output:
                log.seek(0)
                shutil.copyfileobj(log, sys.stderr.buffer)
            raise ValueError("Ubuntu web verification failed")
        if output:
            kit = f"server/{args.edition}/Autograde-Institution-Python.tar.gz"
            save_inspection(log, output, args.edition, inputs[kit][1], version)
            print(f"{version} {args.edition}/ubuntu-amd64 · report.json · result.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", required=True, choices=["standard", "google"])
    parser.add_argument("--candidate", type=Path, help="Additionally test this private derivative on a separate copy")
    parser.add_argument("--guest", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--verified-release", help=argparse.SUPPRESS)
    parser.add_argument("--cpus", choices=(1, 2, 3), default=3, type=int, help="Guest CPU limit (default 3)")
    source = parser.add_mutually_exclusive_group(required="--guest" not in sys.argv)
    source.add_argument("--setup", type=Path, help="R10.49.18 guided installation ZIP")
    source.add_argument("--release", type=Path, help="R10.49.19 folder containing the selected tarball and Web-Class.pyz")
    source.add_argument("--delivery", type=Path, help="R10.49.23–R10.49.25 or R10.49.27–R10.49.30 institution tarball")
    parser.add_argument("--compare", type=Path, help="Trusted Autograde-Compare.pyz matching the selected delivery")
    parser.add_argument("--output", type=Path, help="Save the R10.49.29 or R10.49.30 guest comparison in a new directory")
    parser.add_argument("--restore-check", type=Path, help="Also test the approved R10.49.24 backup checker")
    for item in ("offline", "node", "runtime"):
        parser.add_argument("--" + item, type=Path, required="--guest" not in sys.argv)
    parser.add_argument("--ubuntu-image", required="--guest" not in sys.argv)
    options = parser.parse_args()
    if options.guest:
        guest(options.edition, options.verified_release)
    else:
        run(options)
