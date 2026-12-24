"""Stage a fresh evaluation directory from a pinned Python demo and its three trial records.

This is a local, unsigned rehearsal. No servers or IDEs are launched by this tool.
"""
from __future__ import annotations

import argparse
import ctypes
from datetime import date
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

SPEC = importlib.util.spec_from_file_location("python_trial", Path(__file__).with_name("build-python-profile.py"))
trial = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trial)
from autograde.platform_runner_image import normalize_runner_image  # noqa: E402

require = trial.require
LINUX_SUMS = f"{trial.LINUX}/SHA256SUMS"
INSTALLER = "install-python-demo.sh"
SOURCES = {
    trial.MAC_ZIP: "Autograde IDE.app.zip", trial.VSIX: Path(trial.VSIX).name,
    trial.TAR: trial.TAR, trial.KIT: "teacher/" + trial.KIT, LINUX_SUMS: LINUX_SUMS,
}
MATERIALS = {"class-preview.html": "class-preview.html", "materials/starter.zip": "student/starter.zip",
             "materials/grading-private.zip": "instructor/grading-private.zip"}
MAC = "qa/mac-trial/"
TEACHER = "qa/teacher-trial.json"
UBUNTU = "qa/linux-trial.json"
GRAPHICAL = MAC + "mac_graphical.json"
ROTATION = MAC + "seat-rotation.json"
EVIDENCE = (TEACHER, UBUNTU, GRAPHICAL, ROTATION, MAC + trial.ARCHIVE_LOG, MAC + trial.SEAT_LOG)
SCOPE = "Local synthetic classes only, uncommitted rehearsal builds. No institutional approval."


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def small(root, name, expected):
    with trial._reference_file(root, name, name).open("rb") as stream:
        raw = stream.read(trial.MAX_TEXT + 1)
    require(0 < len(raw) <= trial.MAX_TEXT and sha(raw) == expected, "SHA-256 mismatch for " + name)
    return raw


def checksums(data):
    result = {}
    for line in data.decode("ascii").splitlines():
        digest, _, name = line.partition("  ")
        require(re.fullmatch("[a-f0-9]{64}", digest) and re.fullmatch(r"[A-Za-z0-9_./ -]+", name)
                and not {"", "..", "."}.intersection(name.split("/")) and name not in result,
                "invalid or duplicate checksum entry")
        result[name] = digest
    return result


def sums(values):
    return "".join(f"{digest}  {name}\n" for name, digest in sorted(values.items())).encode("ascii")


def put(destination, name, raw):
    path = destination / name
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("xb") as stream:
        stream.write(raw)


def copy_verified(source, name, dest, expected):
    # Copy only allowlisted paths. Never link an evaluation to mutable release files.
    path = trial._reference_file(source, name, name)
    dest.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(path, dest)
    require(trial.RECIPE["digest"](dest) == expected, "SHA-256 mismatch for " + name)
    dest.chmod(0o700 if dest.name == INSTALLER else 0o600)


def inputs(source, root, pins):
    packages = {key: pins[name] for key, name in SOURCES.items()}
    for key, name in SOURCES.items():
        copy_verified(source, name, root / key, pins[name])
    companions = checksums(small(root, LINUX_SUMS, packages[LINUX_SUMS]))
    tar = Path(trial.TAR).name
    require(companions.keys() == trial.COMPANIONS | {tar, tar + ".sha256"}
            and companions[tar] == packages[trial.TAR], "Linux manifest mismatch")
    for name in companions.keys() - {tar}:
        rel = f"{trial.LINUX}/{name}"
        require(pins.get(rel, companions[name]) == companions[name], "Linux companion mismatch")
        copy_verified(source, rel, root / rel, companions[name])
    with zipfile.ZipFile(root / trial.KIT) as archive:
        require(len(archive.namelist()) == len(set(archive.namelist()))
                and sum(entry.file_size for entry in archive.infolist()) <= 64 << 20, "kit layout")
        for name, member in MATERIALS.items():
            data = archive.read(member)
            packages[name] = sha(data)
            put(root, name, data)
    require(packages.keys() == trial.PACKAGES, "profile package inventory changed")
    put(root, f"{trial.VERSION}/SHA256SUMS", sums({Path(key).name: packages[key]
                                                  for key in (trial.MAC_ZIP, trial.VSIX)}))
    put(root, "Python-Class-SHA256SUMS", sums(packages))
    return packages


def records(source, root, pins):
    raw = {key: small(source, key, pins[key]) for key in EVIDENCE}
    teacher, ubuntu, mac, rotation = (trial.parse(raw[key]) for key in (TEACHER, UBUNTU, GRAPHICAL, ROTATION))
    require(teacher.keys() == {"kit_sha256", "kit_members_verified", "tested_on", "image", "kit"}
            and teacher["kit_sha256"] == pins[SOURCES[trial.KIT]]
            and type(teacher["kit_members_verified"]) is int
            and teacher["kit_members_verified"] == len(trial.KIT_FILES)
            and teacher["kit"].keys() == {"fresh_install", "empty_authoring_login", "guided_browser_grading",
                                          "previous_best", "instructor_semester_export", "backup_and_restore",
                                          "archive_revival_denied"}, "teacher trial identity")
    tested = date.fromisoformat(teacher["tested_on"])
    require(tested <= date.today() and ubuntu["date"] == teacher["tested_on"] == tested.isoformat(),
            "different or invalid trial dates")
    require(ubuntu["image"] == teacher["image"] == normalize_runner_image(teacher["image"]), "grading image")
    require(ubuntu.keys() == {"date", "client", "image", "classroomSha256", "archiveSha256", "vsixSha256",
                              "status", "result", "ubuntuImage", "readyChecks", "launch", "synthetic",
                              "deployment_ready", "installation", "portScope", "httpRequests"}
            and re.fullmatch(r"Ubuntu 24\.04\.\d+ LTS Docker amd64", ubuntu["client"])
            and re.fullmatch(r"sha256:[0-9a-f]{64}", ubuntu["ubuntuImage"])
            and type(ubuntu["httpRequests"]) is int and 0 < ubuntu["httpRequests"] <= 500,
            "Ubuntu trial identity")
    trial.matches(ubuntu, dict(classroomSha256=pins[LINUX_SUMS], archiveSha256=pins[trial.TAR],
                               vsixSha256=pins[SOURCES[trial.VSIX]], status="unsigned-trial", readyChecks=3,
                               launch="x11", synthetic=True, deployment_ready=False,
                               installation="fresh-and-recheck", portScope="loopback-fixture",
                               result=dict(version=trial.VERSION, scores=[60, 100], previousBest=60, localRequests=0,
                                           material=dict(downloaded=1, reused=1), syntheticSemesterExport=True,
                                           feedback=["main.py:1:8", "main.py:3"], practiceExamples=True)),
                  "Ubuntu trial result")
    require(mac.keys() == {"version", "arch", "signature", "archiveSha256", "loopback_launch",
                           "workspace_trust_control", "normal_exit_cleanup", "concurrent_launch_blocked",
                           "early_finish_blocked"} and mac["archiveSha256"] == pins[SOURCES[trial.MAC_ZIP]],
            "Mac archive mismatch")
    # The profile verifier checks the launch, workflow and core rotation results.
    # Retain only the exact fields from the fresh, synthetic rotation diagnostic.
    require(rotation.keys() == {"extension", "platform", "client", "graphical", "synthetic", "students",
                                "clean_exits", "fresh_claims", "saved_versions_each", "restored_latest_each",
                                "same_session_account_switch_blocked", "duplicate_launch_blocked",
                                "interrupted_launcher_recovered", "killed_client_cleaned",
                                "cold_material_downloads", "export_preserved"}, "Mac rotation fields")
    trial.matches(rotation, dict(fresh_claims=4, saved_versions_each=2, duplicate_launch_blocked=True,
                                 cold_material_downloads=4, export_preserved=True), "Mac rotation result")
    require(len(raw[MAC + trial.SEAT_LOG].splitlines()) == 3, "Mac launch log")
    put(root, f"{trial.LINUX}-acceptance.json", raw[UBUNTU])
    put(root, f"{trial.VERSION}/seat-rotation.json", raw[ROTATION])
    for name in (trial.ARCHIVE_LOG, trial.SEAT_LOG):
        put(root, name, raw[MAC + name])
    return dict(tested_on=tested.isoformat(), image=teacher["image"], kit=teacher["kit"],
                kit_members_verified=teacher["kit_members_verified"], mac_graphical=mac,
                mac_seat_rotation=rotation, ubuntu_container=ubuntu,
                source_evidence_sha256={name: pins[name] for name in EVIDENCE})


def publish(staged, output):
    """Atomic no-replace rename even if a second invocation creates an empty directory."""
    if os.name == "nt":
        staged.rename(output)  # Windows refuses an existing destination.
        return
    libc = ctypes.CDLL(None, use_errno=True)
    src, dest = os.fsencode(staged), os.fsencode(output)
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        status = libc.renamex_np(src, dest, 0x00000004)  # RENAME_EXCL
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        status = libc.renameat2(-100, src, -100, dest, 1)  # AT_FDCWD, RENAME_NOREPLACE
    else:
        raise trial.InvalidTrial("exclusive directory publication unavailable")
    if status != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def stage(release, output, manifest_sha256, base_commit=None):
    require(release.is_dir() and release.absolute() == release.resolve(strict=True), "release directory")
    require(output.parent.is_dir() and output.absolute().parent == output.parent.resolve(strict=True)
            and not os.path.lexists(output), "new output directory required")
    require(re.fullmatch("[0-9a-f]{64}", manifest_sha256), "manifest SHA-256")
    if base_commit is None:
        base_commit = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=trial.ROOT, text=True,
                                     capture_output=True, check=True, timeout=10).stdout.strip()
    require(re.fullmatch("[0-9a-f]{40}", base_commit) and base_commit != "0" * 40, "base Git commit")
    source = release.resolve(strict=True)
    manifest = small(source, "SHA256SUMS", manifest_sha256)
    pins = checksums(manifest)
    require(set(SOURCES.values()) | set(EVIDENCE) <= pins.keys(), "missing package or QA digest in SHA256SUMS")
    with tempfile.TemporaryDirectory(prefix=".python-evaluation-", dir=output.parent.resolve()) as folder:
        root = Path(folder) / "evaluation"
        root.mkdir(mode=0o700)
        proof = records(source, root, pins)
        packages = inputs(source, root, pins)
        receipt = dict(scope=SCOPE, base_commit=base_commit, packages=packages,
                       source_manifest_sha256=manifest_sha256, **proof)
        data = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
        put(root, trial.RECEIPT, data)
        pin = sha(data)
        verified = trial.evaluate(root, receipt_sha256=pin, write=True)
        require(verified["valid"] and verified["receipt_sha256"] == pin and not verified["deployment_ready"]
                and not verified["evidence_verified"], "evaluation status")
        publish(root, output.absolute())
    return dict(valid=True, receipt_sha256=pin, source_manifest_sha256=manifest_sha256, base_commit=base_commit,
                profile=trial.PROFILE, evidence=trial.EVIDENCE, deployment_ready=False, evidence_verified=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True, help="Python release folder with SHA256SUMS")
    parser.add_argument("--manifest-sha256", required=True, help="Expected SHA-256 of the release SHA256SUMS")
    parser.add_argument("--output", type=Path, required=True, help="New evaluation directory in an existing parent")
    parser.add_argument("--base-commit", help="40-character Git SHA, defaults to the current checkout HEAD")
    args = parser.parse_args(argv)
    try:
        result = stage(**vars(args))
    except Exception as error:
        print(json.dumps({"valid": False, "deployment_ready": False,
                          "check": str(error) if isinstance(error, trial.InvalidTrial) else type(error).__name__}))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
