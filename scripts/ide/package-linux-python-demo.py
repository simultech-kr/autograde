"""Build the unsigned 0.5.34 lab trial from the verified 0.5.26 Linux x64 archive.

Only listed portable extension files and the pinned classroom editor overlay
can change. Native binaries are never rebuilt or patched by this recipe.
It does not select a production release, sign an archive or contact a service.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import uuid
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "Autograde-IDE-0.5.26-linux-x64"
VERSION = "0.5.34"
NAME = f"Autograde-IDE-{VERSION}-linux-x64"
BASE_SHA = "ace6274b048ce3d6df24b7ef9da8aa54ad91cef13e397a7f56d46b3b589ce7e5"
PREFIX = "editor/app/extensions/autograde/"
ADDED = {"out/practiceExamples.js"}
DELTA = ADDED | {"README.md", "package.json", "out/bundleWorkspace.js", "out/contentSync.js",
         "out/localPractice.js", "out/localPracticeView.js",
         "out/connectionMonitor.js", "out/serverDiscovery.js",
         "out/acceptedAssignmentCatalog.js", "out/acceptedAssignments.js",
         "out/extension.js", "out/helpers.js", "out/learningHome.js", "out/learningHomeView.js",
         "out/resultSummary.js", "out/api.js", "out/learningJourney.js", "out/submissionHistory.js",
         "out/submissionResultMonitor.js", "out/tree.js"}

SBOM = "autograde/sbom.cdx.json"
# Exact tree difference for the pinned baseline. Never remove a similarly
# named dependency from a language extension or a different node_modules.
EDITOR = "editor/app/"
LAUNCHER = "autograde/linux-launcher.mjs"
LAUNCHER_SHA = "83b6d4e2552fb3bff032ee246c3b8a106f346e4022f7261a82239600edd71933"
RENDERER = EDITOR + "out/vs/workbench/workbench.desktop.main.js"
NLS = EDITOR + "out/nls.messages.json"
DESKTOP = {RENDERER, EDITOR + "out/vs/base/common/network.js",
           EDITOR + "out/vs/platform/environment/node/argvHelper.js", EDITOR + "out/vs/code/node/cli.js"}
EXCLUDE = tuple(EDITOR + "node_modules/" + name + "/" for name in (
    "@vscode/copilot-api", "@github/copilot-sdk", "@github/copilot-sdk-linux-x64",
    "@anthropic-ai/sdk", "@babel/runtime", "@koromix/koffi-linux-x64", "koffi",
    "json-schema-to-ts", "ts-algebra", "vscode-jsonrpc"))
OVERLAY = {EDITOR + "package.json", EDITOR + "product.json"} | {
    EDITOR + "out/vs/platform/agentHost/node/" + name + ".js" for name in (
        "agentHostMain", "agentHostServerMain", "agentSdkDownloader", "shared/copilotApiService",
        "copilot/copilotAgent", "copilot/copilotPermissionAttribution",
        "copilot/localModelBridge/shim/copilotRequestHandler", "claude/claudeAgentSdkService",
        "codex/codexSdk")}
NOTICE_REF = "autograde:notice:"
REVIEW = "autograde:license-review-complete"
MAX_NOTICE = 100 << 20
LOCAL_PYTHON = "resources/local-python/"
NOTICES = {"CPython-LICENSE.txt", "CPython-licenses.rst", "NOTICE.txt", "cloudlibc-LICENSE.txt",
           "musl-COPYRIGHT.txt", "wasi-libc-LICENSE-APACHE-LLVM.txt", "wasi-libc-LICENSE-APACHE.txt",
           "wasi-libc-LICENSE-MIT.txt", "wasi-libc-LICENSE.txt"}
PYTHON_NOTICES = {LOCAL_PYTHON + "notices/" + name for name in NOTICES} | {
    LOCAL_PYTHON + "shim/LICENSE-MIT", LOCAL_PYTHON + "shim/LICENSE-APACHE"}


def is_notice(path):
    # Must match ide/code-oss/distribution-inventory.mjs for both archives.
    name = path.rsplit("/", 1)[-1]
    return ("/extensions/autograde/resources/local-python/notices/" in path or
            not re.search(r"\.[cm]?[jt]sx?$", name, re.I) and
            re.fullmatch(r"(?:[a-z0-9_.+-]+-)?(?:licen[cs]es?|copying|copyright|notice|thirdpartynotices)"
                         r"(?:[.-].*)?", name, re.I | re.ASCII) is not None)


def baseline_notice(path):
    # 0.5.26 also recorded license-update.mjs. Verify those prior hashes, but
    # don't describe updater source code as a license in the new inventory.
    return re.fullmatch(r"(?:licen[cs]e|copying|notice|thirdpartynotices)(?:[.-].*)?",
                        path.rsplit("/", 1)[-1], re.I | re.ASCII) is not None


def required_notices(mac):
    common = {"runtime/LICENSE", "editor/app/LICENSE.txt", "editor/app/ThirdPartyNotices.txt"}
    common.update(PREFIX + key for key in PYTHON_NOTICES)
    if mac:
        return common | {"licenses/Electron-LICENSE",
                         "editor/Autograde IDE.app/Contents/Resources/LICENSES.chromium.html"}
    return common | {"editor/electron/LICENSE", "editor/electron/LICENSES.chromium.html"}


def notice_records(inventory):
    flags = [p["value"] for p in inventory["metadata"]["properties"] if p["name"] == REVIEW]
    if inventory.get("bomFormat") != "CycloneDX" or flags != ["false"]:
        raise ValueError("Expected an unreviewed CycloneDX inventory")
    records = {}
    for prop in inventory["properties"]:
        if prop["name"].startswith(NOTICE_REF):
            path = prop["name"][len(NOTICE_REF):]
            if path in records:
                raise ValueError("Duplicate notice in SBOM")
            records[path] = prop["value"]
    return records


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def portable_extension(vsix, *, version=VERSION):
    with zipfile.ZipFile(vsix) as archive:
        entries = archive.infolist()
        if len({item.filename for item in entries}) != len(entries) or sum(item.file_size for item in entries) > 64 << 20:
            raise ValueError("Unexpected VSIX layout")
        files = {entry.filename.removeprefix("extension/"): archive.read(entry)
                 for entry in entries if entry.filename.startswith("extension/") and not entry.is_dir()}
    # Mirror the built-in extension policy. No new files or dependency changes.
    for name in ("changelog.md", "DEVELOPMENT.md"):
        files.pop(name, None)
    files["README.md"] = files.pop("readme.md")
    manifest = json.loads(files["package.json"])
    if manifest.get("version") != version:
        raise ValueError("Expected extension version " + version)
    for name in ("devDependencies", "scripts"):
        manifest.pop(name, None)
    files["package.json"] = encode(manifest)
    # The runtime lock covers the interpreter and shim, not all upstream notices.
    for key in PYTHON_NOTICES:
        source = ROOT / "extensions/vscode" / key
        if not files.get(key) or source.is_symlink() or files[key] != source.read_bytes():
            raise ValueError("Missing or modified Python notice in VSIX")
    return files


def refresh_inventory(data, manifest, notices):
    inventory = json.loads(data)
    existing = notice_records(inventory)
    if not required_notices(False) <= notices.keys() or not existing.items() <= notices.items():
        raise ValueError("Missing or modified license notices in Linux archive")
    # The pinned base predates support for vendor-prefixed and plural names.
    inventory["properties"] = [p for p in inventory["properties"] if not p["name"].startswith(NOTICE_REF)]
    inventory["properties"].extend({"name": NOTICE_REF + key, "value": sha}
                                   for key, sha in sorted(notices.items()) if is_notice(key))
    refs = {"autograde-extension", "package:" + PREFIX + "package.json"}
    for component in inventory["components"]:
        ref = component["bom-ref"]
        if ref in refs:
            if component["version"] != "0.5.26":
                raise ValueError("Unexpected prior SBOM version")
            component["version"] = VERSION
            if ref.startswith("package:"):
                component["hashes"] = [{"alg": "SHA-256", "content": hashlib.sha256(manifest).hexdigest()}]
            refs.remove(ref)
    if refs:
        raise ValueError("Incomplete SBOM for approved extension")
    inventory["serialNumber"] = "urn:uuid:" + str(uuid.uuid4())
    inventory["metadata"]["timestamp"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    inventory["metadata"]["properties"].append({"name": "autograde:release-status", "value": "unsigned-trial"})
    return encode(inventory)


def patch_member(name, raw, files, changes):
    if name == "linux-package.json":
        manifest = json.loads(raw)
        if (manifest["extensionVersion"], manifest["platform"], manifest["arch"], manifest["lifecycle"]) != (
                "0.5.26", "linux", "x64", "shared"):
            raise ValueError("Expected the documented Linux lab package")
        manifest["extensionVersion"] = VERSION
        return encode(manifest)
    key = name.removeprefix(PREFIX)
    if key not in files:
        raise ValueError(f"Missing VSIX member {key}")
    if key == "package.json":
        expected = json.loads(raw)
        expected["version"] = VERSION
        if expected != json.loads(files[key]):
            raise ValueError("Extension dependencies, permissions or activation changed")
    if raw != files[key]:
        if key not in DELTA:
            raise ValueError(f"Full Linux build required for {key}")
        changes.add(key)
    return files[key]


def desktop_launcher(raw):
    if hashlib.sha256(raw).hexdigest() != LAUNCHER_SHA:
        raise ValueError("Unexpected Linux desktop launcher")
    candidate = raw.replace(b"VSCODE_DEV: '1', VSCODE_CLI: '1', NODE_ENV: 'development'",
                            b"VSCODE_CLI: '1', NODE_ENV: 'production'").replace(
        b"'--disable-extension=GitHub.copilot',",
        b"'--disable-updates', '--disable-telemetry', '--disable-crash-reporter',\n      '--disable-extension=GitHub.copilot',")
    if (ROOT / "ide/code-oss/linux-launcher.mjs").read_bytes().replace(b"\r\n", b"\n") != candidate:
        raise ValueError("Full build required for changed Linux launcher")
    return candidate


def classroom_editor(base):
    """Read only the fixed editor inputs. No archive module is ever executed."""
    module = ROOT / "ide/code-oss/classroom-runtime.mjs"
    with tempfile.TemporaryDirectory() as tmp:
        editor = Path(tmp)
        seen = set()
        with gzip.open(base, "rb") as uncompressed, \
                tarfile.open(fileobj=uncompressed, mode="r|", bufsize=64 * 1024) as src:
            for item in src:
                top, _, name = item.name.partition("/")
                if name not in OVERLAY | DESKTOP:
                    continue
                if top != BASE or name in seen or not item.isfile() or not 0 < item.size <= (48 if name == RENDERER else 8) << 20:
                    raise ValueError("Invalid editor overlay input")
                seen.add(name)
                path = editor / name.removeprefix(EDITOR)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(src.extractfile(item).read())
        if seen != OVERLAY | DESKTOP:
            raise ValueError("Incomplete classroom editor source")
        subprocess.run(["node", "--input-type=module", "-e",
                        "const runtime = await import(process.argv[1]); runtime.prepareClassroomEditor(process.argv[2]);"
                        "runtime.prepareDesktopRuntime(process.argv[2]);",
                        module.as_uri(), str(editor)], check=True, timeout=60)
        return {name: (editor / name.removeprefix(EDITOR)).read_bytes() for name in OVERLAY | DESKTOP | {NLS}}


def classroom_inventory(data, overlay):
    inventory = json.loads(data)
    records = inventory["components"]
    omitted = {c["bom-ref"] for c in records if c["bom-ref"].removeprefix("package:").startswith(EXCLUDE)}
    expected = {"package:" + folder + "package.json" for folder in EXCLUDE} | {
        "package:" + EDITOR + "node_modules/@github/copilot-sdk/node_modules/zod/package.json",
        "package:" + EDITOR + "node_modules/@vscode/copilot-api/scripts/package.json"}
    if omitted != expected:
        raise ValueError("Unexpected agent SDK inventory in pinned Linux build")
    inventory["components"] = [c for c in records if c["bom-ref"] not in omitted]
    inventory["properties"] = [p for p in inventory["properties"] if not (
        p["name"].startswith(NOTICE_REF) and p["name"][len(NOTICE_REF):].startswith(EXCLUDE))]
    roots = [c for c in records if c["bom-ref"] == "package:" + EDITOR + "package.json"]
    if len(roots) != 1:
        raise ValueError("Missing editor root in Linux inventory")
    sha = hashlib.sha256(overlay[EDITOR + "package.json"]).hexdigest()
    roots[0]["hashes"] = [{"alg": "SHA-256", "content": sha}]
    return encode(inventory)


def refresh(base, candidate, files, *, overlay=None):
    changes, seen = set(), set()
    edited = set()
    if overlay is not None and set(overlay) != OVERLAY | DESKTOP | {NLS}:
        raise ValueError("Unexpected classroom editor change")
    notices, sbom = {}, None
    with gzip.open(base, "rb") as uncompressed, \
            tarfile.open(fileobj=uncompressed, mode="r|", bufsize=64 * 1024) as src, \
            gzip.open(candidate, "xb", compresslevel=4) as compressed, \
            tarfile.open(fileobj=compressed, mode="w|", bufsize=512 * 1024) as dst:
        for item in src:
            top, _, name = item.name.partition("/")
            keytar = (item.issym() and name == "editor/app/extensions/microsoft-authentication/node_modules/keytar"
                      and item.linkname == "../packageMocks/keytar")
            if top != BASE or ".." in name.split("/") or name.startswith("/") or not (item.isfile() or item.isdir() or keytar):
                raise ValueError("Unexpected entry in Linux archive")
            item.name = NAME + ("/" + name if name else "")
            item.pax_headers.pop("path", None)
            if item.isdir() or keytar:
                if overlay is not None and (name + "/").startswith(EXCLUDE):
                    continue
                dst.addfile(item)
                continue
            stream = src.extractfile(item)
            if name == SBOM:
                if sbom is not None or not 0 < item.size <= 8 << 20:
                    raise ValueError("Missing or duplicate SBOM")
                sbom = item, stream.read()
                continue
            notice = is_notice(name) or baseline_notice(name)
            if notice and (name in notices or not 0 < item.size <= MAX_NOTICE):
                raise ValueError("Duplicate, empty or oversized license notice")
            if overlay is not None and name == LAUNCHER:
                if name in edited or not 0 < item.size <= 256 << 10:
                    raise ValueError("Invalid desktop launcher")
                edited.add(name)
                content = desktop_launcher(stream.read())
                item.size = len(content)
                stream = io.BytesIO(content)
            elif overlay is not None and name in overlay:
                if name in edited:
                    raise ValueError("Duplicate editor source")
                edited.add(name)
                item.size = len(overlay[name])
                stream = io.BytesIO(overlay[name])
            elif name.startswith(PREFIX) or name == "linux-package.json":
                if name in seen:
                    raise ValueError("Duplicate trial input")
                content = patch_member(name, stream.read(), files, changes)
                seen.add(name)
                item.size = len(content)
                stream = io.BytesIO(content)
            if notice:
                content = stream.read()
                notices[name] = hashlib.sha256(content).hexdigest()
                stream = io.BytesIO(content)
            if overlay is not None and name.startswith(EXCLUDE):
                continue
            dst.addfile(item, stream)
        # The 0.5.26 baseline predates the local example selector. Add only
        # the reviewed portable JS file from the pinned VSIX, never a tree.
        for key in sorted(ADDED):
            name = PREFIX + key
            content = files.get(key)
            if name in seen or not content or len(content) > 128 * 1024:
                raise ValueError("Missing or invalid new extension module")
            item = tarfile.TarInfo(NAME + "/" + name)
            item.mode, item.size = 0o644, len(content)
            dst.addfile(item, io.BytesIO(content))
            seen.add(name)
            changes.add(key)
        required = {PREFIX + key for key in files} | {"linux-package.json"}
        if not sbom or seen != required or changes != DELTA:
            raise ValueError("Extension layout differs from the approved trial")
        # Serialize only after every payload notice has been read, regardless of tar order.
        item, raw = sbom
        content = refresh_inventory(raw, files["package.json"], notices)
        if overlay is not None:
            if edited != OVERLAY | DESKTOP | {LAUNCHER} or overlay[NLS] != b"[]\n":
                raise ValueError("Missing classroom editor change")
            index = tarfile.TarInfo(NAME + "/" + NLS)
            index.size = len(overlay[NLS])
            dst.addfile(index, io.BytesIO(overlay[NLS]))
            content = classroom_inventory(content, overlay)
        item.size = len(content)
        dst.addfile(item, io.BytesIO(content))


def verify_practice_files(files, *, version=VERSION):
    # Query the standalone checker's approved digests, never execute the VSIX.
    checker = (HERE / "check-ubuntu-classroom.mjs").as_uri()
    result = subprocess.run(["node", "--input-type=module", "-e",
                             "const {practiceFiles} = await import(process.argv[1]);"
                             "console.log(JSON.stringify(practiceFiles(process.argv[2])));",
                             checker, version], check=True, stdout=subprocess.PIPE, timeout=20)
    pins = json.loads(result.stdout)
    if not {"out/localPractice.js", "out/practiceExamples.js", "resources/local-practice-worker.mjs",
            "resources/local-python/runtime.json"} <= pins.keys() or any(
            key not in files or hashlib.sha256(files[key]).hexdigest() != sha for key, sha in pins.items()):
        raise ValueError("Python practice files differ from the classroom checker")


def prepare(directory, vsix, vsix_sha256):
    base = ROOT / "dist/linux-desktop-0.5.26" / (BASE + ".tar.gz")
    if digest(base) != BASE_SHA or digest(vsix) != vsix_sha256:
        raise ValueError("Archive or VSIX digest does not match the approved input")
    files = portable_extension(vsix)
    verify_practice_files(files)
    archive = directory / (NAME + ".tar.gz")
    refresh(base, archive, files, overlay=classroom_editor(base))
    if digest(base) != BASE_SHA or digest(vsix) != vsix_sha256:
        raise ValueError("Release inputs changed during packaging")
    prepare_companions(directory, archive, vsix_sha256)


def prepare_companions(directory, archive, vsix_sha256):
    """Build the installer and its digest-pinned diagnostics next to the finished archive."""
    write_installation_tools(directory, archive, VERSION, HERE / "linux-python-demo.md", {
        "baseArchiveSha256": BASE_SHA, "vsixSha256": vsix_sha256, "portableDelta": sorted(DELTA),
    })


def write_installation_tools(directory, archive, version, guide, provenance):
    if (not re.fullmatch(r"0\.5\.[0-9]+", version)
            or archive != directory / f"Autograde-IDE-{version}-linux-x64.tar.gz"
            or set(directory.iterdir()) != {archive}):
        raise ValueError("Expected a fresh directory containing only the verified archive")
    sha = digest(archive)
    (directory / (archive.name + ".sha256")).write_text(f"{sha}  {archive.name}\n")
    installer = (HERE / "install-ubuntu-ide.sh").read_text()
    if "version=0.5.26\n" not in installer or BASE_SHA not in installer:
        raise ValueError("Linux installer baseline changed")
    installer = installer.replace("version=0.5.26\n", "version=" + version + "\n").replace(BASE_SHA, sha)
    marker = "# The same Linux archive is identified in docs/certification/gs/release-manifest.json."
    if installer.count(marker) != 1:
        raise ValueError("Local-only installer insertion point changed")
    installer = installer.replace(marker,
        '# Unsigned local trial. Never download from a production release by default.\n'
        'set -- --archive "$(dirname -- "$0")/' + archive.name + '" --practice python "$@"')
    script = directory / "install-python-demo.sh"
    for name, checksum in (("check-linux-workbench.mjs", "checker_sha256"),
                           ("check-ubuntu-classroom.mjs", "classroom_sha256")):
        source = (HERE / name).read_bytes()
        line = checksum + "=" + hashlib.sha256(source).hexdigest()
        if line not in installer.splitlines():
            raise ValueError("Installer does not pin the selected diagnostics")
        if version == "0.5.41" and checksum == "classroom_sha256":
            source = subprocess.check_output(["node", HERE / "diagnostic-0541.mjs"], timeout=10)
            old = hashlib.sha256(source).hexdigest()
            if old != "18e59bbe458f42ed1432db794d43d75bb1e24e622c72c5abebe04518588d7846":
                raise ValueError("Expected the original 0.5.41 diagnostics")
            installer = installer.replace(line, checksum + "=" + old)
        (directory / name).write_bytes(source)
    script.write_text(installer)
    script.chmod(0o755)
    (directory / "trial.json").write_bytes(encode({
        **provenance, "status": "unsigned-trial", "platform": "linux-x64", "extensionVersion": version,
        "archiveSha256": sha, "licenseReviewComplete": False,
    }))
    shutil.copyfile(guide, directory / "START-HERE.md")
    (directory / "SHA256SUMS").write_text("".join(
        f"{digest(file)}  {file.name}\n" for file in sorted(directory.iterdir())))
    print(archive.name, sha)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vsix", type=Path, required=True)
    parser.add_argument("--vsix-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new folder. Existing releases are preserved.")
    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix=".linux-trial-") as tmp:
        staging = Path(tmp) / "kit"
        staging.mkdir()
        prepare(staging, args.vsix, args.vsix_sha256)
        args.output.mkdir()
        staging.replace(args.output)
