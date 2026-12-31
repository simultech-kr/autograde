"""Build one ad-hoc Apple Silicon classroom preview from two pinned local deliveries.

Keep the original IDE, student profiles and extension checkout untouched. Never
install or launch the app. A build report does not attest to a live classroom test.
"""
import argparse
import json
import os
import platform
import re
import runpy
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from enum import Enum
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
from secrets import token_hex
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _regular, _require, _unique
from scripts.ide import check_macos_progress as base
from scripts.ide.package_macos_seat import ZIP, _digest
from scripts.maintenance import stable_run, verified_builds
from scripts.qa_files import _cli_path, _read

class Extension(Enum):
    """Only release pairs whose independent VSIX builds agree are eligible."""
    GUARDED = ("0.5.45", "4c4a3e854ca9147fc80981db482c9558a7923d0ebfec3305d0cbb000d48a75f6")
    RECOVERY = ("0.5.46", "bc8ea4dd7a85dc590e404399ea17475e7d021c1ff25da6d7a597d0bc3f2e4684")

    @property
    def version(self):
        return self.value[0]

    @property
    def pin(self):
        _require(re.fullmatch("[a-f0-9]{64}", self.value[1]), "검증한 VSIX 지문이 필요합니다.")
        return self.value[1]

    @property
    def file(self):
        return f"Autograde-VSCode-{self.version}-{self.pin[:8]}/autograde-vscode-{self.version}-local-preview.vsix"


DEFAULT = Extension.GUARDED
EXTENSIONS = {item.version: item for item in Extension}
VERSION, VSIX_PIN, VSIX = DEFAULT.version, DEFAULT.pin, DEFAULT.file
APP = verified_builds.APP + "/"
EXT = base.BUILTIN.removeprefix(APP)
PACKAGE = EXT + "package.json"
META = "Contents/Resources/autograde/bundle.json"
SBOM = "Contents/Resources/autograde/sbom.cdx.json"
CHANGED = ("out/api.js", "out/extension.js", "out/learningHome.js", "out/receiptCheck.js")
EDITOR = "Contents/Resources/editor/app/out/vs/"
COMPACT = {"removedSourceUrls": 0, "strippedNativeFiles": 0, "removedInlineMaps": 6418,
           "removedMapBytes": 172_537_202}
PATCH = {
    EDITOR + "platform/lifecycle/electron-main/lifecycleMainService.js":
        "0cdcfee8d56ea73de6c4bd998e232f95f631def8a6582c2e639dcc12c6390457",
    EDITOR + "code/electron-main/app.js":
        "4f823e8793e21259cc49a9994dd55e8e68e4e62aabd6625a0e77a9abe334c1fc",
    EDITOR + "workbench/workbench.desktop.main.js":
        "a09a09243ecd4273d64ff3ac8fbf1f3574e64b2c6fd7a98fa583cc87cfae930f",
}
WRONG = "Mac 검토판의 원본, 내장 확장 또는 패치 지문을 확인하세요."


def _encode(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def _plan(original, preview, *, extension=DEFAULT):
    """Allow only the reviewed runtime delta. Never extract paths supplied by a VSIX."""
    manifest, files = original
    incoming, runtime = preview
    updated = dict(manifest, version=extension.version)
    _require(manifest["version"] == base.PROGRESS_VERSION and len(files) == 245
             and files.keys() == runtime.keys()
             and {k for k in files if files[k] != runtime[k]} == set(CHANGED)
             and updated == {k: v for k, v in incoming.items() if k not in ("scripts", "devDependencies")}, WRONG)
    return _encode(updated)


def _inventory(raw, old_package, package, *, extension=DEFAULT):
    """Keep the checked runtime inventory and record the edited Code-OSS files."""
    bom = json.loads(raw, object_pairs_hook=_unique)
    components = bom["components"]
    index = {c["bom-ref"]: c for c in components}
    manifest = index["package:" + PACKAGE]
    component = index["autograde-extension"]
    _require(len(index) == len(components) and component["version"] == manifest["version"] == base.PROGRESS_VERSION
             and manifest["hashes"] == [{"alg": "SHA-256", "content": sha256(old_package).hexdigest()}], WRONG)
    manifest["version"] = component["version"] = extension.version
    manifest["hashes"][0]["content"] = sha256(package).hexdigest()
    for name, digest in PATCH.items():
        _require("file:" + name not in index, WRONG)
        components.append({"type": "file", "bom-ref": "file:" + name, "name": name,
                           "hashes": [{"alg": "SHA-256", "content": digest}]})
    bom["metadata"]["timestamp"] = datetime.now(UTC).isoformat(timespec="seconds")
    bom["serialNumber"] = "urn:uuid:" + str(uuid4())
    return _encode(bom)


def _prepare(app, source, vsix, node, *, extension=DEFAULT):
    with ZipFile(source) as original, ZipFile(BytesIO(vsix)) as incoming:
        preview = base._contents(BytesIO(vsix), "extension/", version=extension.version)
        package = _plan(base._contents(source, base.BUILTIN), preview, extension=extension)
        meta = json.loads(original.read(APP + META), object_pairs_hook=_unique)
        _require(meta["extensionVersion"] == base.PROGRESS_VERSION, WRONG)
        meta["extensionVersion"] = extension.version
        updates = {PACKAGE: package, META: _encode(meta),
                   SBOM: _inventory(original.read(APP + SBOM), original.read(APP + PACKAGE), package,
                                    extension=extension)}
        for name in CHANGED:
            updates[EXT + name] = incoming.read("extension/" + name)
        for name in (*updates, *PATCH):
            _require(_read(app / name, 32 << 20) == original.read(APP + name), WRONG)
    for name, data in updates.items():
        # The staging app is a fresh private extraction, never an installed app.
        (app / name).write_bytes(data)
    patcher = ROOT / "ide/code-oss/mac-shared-close.mjs"
    result = subprocess.run([node, patcher, "--compact", "--app", app], env={"PATH": "/usr/bin:/bin", "HOME": str(app.parent)},
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=60, check=True)
    _require(json.loads(result.stdout, object_pairs_hook=_unique) == {
        "schema": 1, "privacy": COMPACT,
        "files": [{"path": k, "changed": True, "sha256": v} for k, v in PATCH.items()]}, WRONG)
    expected = {k: sha256(v).hexdigest() for k, v in updates.items()} | PATCH
    _require(all(_digest(app / k) == v for k, v in expected.items()), WRONG)
    return expected, preview, meta


def _sign(app):
    sign = "/usr/bin/codesign"
    # Only the outer seal covers the modified resources. Preserve nested app signatures.
    subprocess.run([sign, "--force", "--sign", "-", app], check=True, timeout=180)
    subprocess.run([sign, "--verify", "--deep", "--strict", app], check=True, timeout=180)
    lines = subprocess.run([sign, "--display", "--verbose=4", app], check=True,
                           timeout=30, capture_output=True).stderr.splitlines()
    _require(b"Identifier=info.cbchoi.autograde.launcher" in lines and b"Signature=adhoc" in lines, WRONG)
    cdhash, = [line.split(b"=")[1] for line in lines if re.fullmatch(rb"CandidateCDHashFull sha256=[a-f0-9]{64}", line)]
    return cdhash.decode("ascii")


def _check_archive(archive, expected, preview, app, *, extension=DEFAULT):
    with _regular(archive) as (stream, size):
        _require(0 < size <= 2 << 30, WRONG)
        pin = file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        deployed = base._contents(stream, base.BUILTIN, version=extension.version)
        base._compare(deployed, preview)
        with ZipFile(stream) as package:
            _require(all(sha256(package.read(APP + k)).hexdigest() == v for k, v in expected.items()), WRONG)
            # Compare the entire signed app, including framework links, without extracting twice.
            _, expanded = verified_builds.inspect_tree(app, time.time(), package)
    return pin, expanded


def _output(path, media, trials):
    # No build may add files inside an earlier Mac or VSIX handoff, even
    # when that handoff was built for the other supported version.
    parts = path.relative_to(media).parts if path.is_relative_to(media) else ()
    _require(path.is_absolute() and path.parent.resolve(strict=True) == path.parent and ".." not in path.parts
             and not path.is_relative_to(trials)
             and not (len(parts) > 1 and parts[0].startswith(("Autograde-IDE-Mac-", "Autograde-VSCode-"))),
             "기존 전달본 및 임시 작업 폴더 밖에 새 출력 경로를 지정하세요.")
    path.mkdir(mode=0o700)


def build(media, output, node, *, extension=DEFAULT):
    _require(sys.platform == "darwin" and platform.machine() == "arm64" and os.geteuid() != 0,
             "Apple Silicon Mac의 일반 사용자 계정에서 실행하세요.")
    _require(node and Path(node).is_file() and os.access(node, os.X_OK), "Node 실행 경로를 확인하세요.")
    _require(isinstance(extension, Extension), WRONG)
    original = media / base.MAC / ZIP
    vsix = _read(media / extension.file, 16 << 20)
    _require(sha256(vsix).hexdigest() == extension.pin and _digest(original) == base.MAC_PIN, WRONG)
    trials = ROOT / "build/ide-trials"
    _require(trials.resolve() == trials, WRONG)
    trials.mkdir(mode=0o700, parents=True, exist_ok=True)
    _output(output, media, trials)
    attempt = trials / ("mac-" + extension.version.replace(".", "") + "-" + token_hex(6))
    trial = runpy.run_path(str(Path(__file__).with_name("check-python-mac-trial.py")))
    print(f"작업 기록 {attempt}", flush=True)
    with stable_run.attempt(attempt, original.parent) as (work, report):
        app = trial["unpack"](original, base.MAC_PIN, work, base.PROGRESS_VERSION)
        source = work / "pinned.zip"
        expected, preview, meta = _prepare(app, source, vsix, node, extension=extension)
        cdhash = _sign(app)
        archive = output / ZIP
        _require(output.resolve(strict=True) == output and not os.path.lexists(archive), WRONG)
        subprocess.run(["/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", app, archive],
                       check=True, timeout=600)
        trial["checked_manifest"](archive, extension.version)
        pin, expanded = _check_archive(archive, expected, preview, app, extension=extension)
        _require(_digest(original) == _digest(source) == base.MAC_PIN
                 and _digest(media / extension.file) == extension.pin, WRONG)
        report.update(passed=True, production_approved=False, signing="ad-hoc", mac_cdhash=cdhash,
                      archive_sha256=pin, base_sha256=base.MAC_PIN, vsix_sha256=extension.pin, extension=extension.version,
                      node=meta["nodeVersion"], upstream=meta["upstreamCommit"], runtime_files=len(preview[1]),
                      updated_files=expected, zip_bytes=archive.stat().st_size, editor_privacy=COMPACT,
                      temporary_file_bytes=expanded + source.stat().st_size)
    raw = _read(attempt / "summary.json", 16384)
    result = json.loads(raw, object_pairs_hook=_unique)
    _require(result == dict(report, scratch_removed=True) and _digest(archive) == pin,
             "압축본과 작업 기록에서 점유 및 자동 정리 상태를 확인하세요.")
    with (output / "mac-build.json").open("xb") as receipt:
        receipt.write(raw)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--node", type=_cli_path, default=shutil.which("node"))
    parser.add_argument("--extension", choices=EXTENSIONS, default=VERSION)
    args = parser.parse_args()
    try:
        report = build(args.media, args.output, args.node, extension=EXTENSIONS[args.extension])
    except (OSError, ValueError, KeyError, BadZipFile, subprocess.SubprocessError, RuntimeError) as exc:
        parser.exit(1, f"Mac 검토판 생성 중단 · {exc}\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
