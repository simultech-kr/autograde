"""Create a reproducible, source-independent institutional Python classroom kit.

Build from a reviewed Git checkout. The archive never contains a customer profile,
a deployment directory, a Docker image, a private key, or local student state.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/deploy"))
import deploy
from deployment_config import validate_profile

NAME = "Autograde-Institution-Python"
# These are build inputs only. Never put the wheelhouse, caches or tool settings
# in the source snapshot distributed to an institution.
UV_VERSION = "0.10.9"
SETUPTOOLS_VERSION = "84.2.1"
SETUPTOOLS_WHEEL = f"setuptools-{SETUPTOOLS_VERSION}-py3-none-any.whl"
SETUPTOOLS_SHA256 = "ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2"
DEFAULT_BUILD_TOOLS = ROOT / ".cache/python-institution-build"
# Only reviewed, synthetic example profiles may be redistributed. Check the
# decoded fields (including installation paths and CIDRs), not file formatting.
PROFILE_HASHES = {
    "ubuntu": "66cac41f87e1c639067b1e5b955d066a5b0ac417f45e90f6671172d6e9a0f4e3",
    "macos": "6cf2553344495ee9e79cf478a480d5462115c84fe2c1b100ae96b24a243d62a6",
    "windows-wsl2": "06c380847ec9902f50967223b6909239123bc9284d2e49abd9472797929098ee",
}
GUIDES = ("deployment-installers", "asgi-portal", "instructor-personal-auth",
          "isolated-instructor-authoring", "institution-operations")
# New kits include the ten lessons, term import, results checker and lab reports. The installer also reads historical
# snapshots, so keep the stricter requirement local to the new-kit builder.
KIT_FILES = (deploy.REQUIRED_RELEASE_FILES | deploy.UPGRADE_FILES | deploy.TERM_FILES | {deploy.CAFE_BANK}
             | deploy.TERM_IMPORT_FILES
             | deploy.WEB_SUBMISSION_FILES | deploy.BROWSER_PRACTICE_FILES | deploy.GUIDANCE_FILES | deploy.REPORT_FILES
             | deploy.FACULTY_FILES | deploy.FACULTY_STUDIO_FILES | deploy.SEMESTER_CHECK_FILES)
# Only these explicitly expected inputs may be included before their first commit.
TRIAL_FILES = KIT_FILES | {
    "web/src/features/results/GradingStatus.tsx",
    "web/src/features/student/PendingReceipt.tsx",
    "web/tests/student-client-retry.test.ts",
    "src/autograde/instructor_case_batch.py",
    "src/autograde/instructor_case_table.py",
    "src/autograde/instructor_import_browser.py",
    "src/autograde/instructor_feedback.py",
    "src/autograde/instructor_results_settings.py",
    "src/autograde/portal_ui_config.py",
}
LINK = re.compile(r"\[([^\]\n]+)\]\(([^()\n]+)\)")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def regular(path):
    if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Expected a regular release source: " + path.name)
    return path


def snapshot(root, trial):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args])

    commit = git("rev-parse", "HEAD").decode().strip()
    dirty = bool(git("status", "--porcelain=v1", "--untracked-files=normal"))
    if dirty and not trial:
        raise ValueError("Commit the release inputs first or use --trial for an internal rehearsal.")
    paths = {os.fsdecode(n) for n in git("ls-files", "--cached", "-z").split(b"\0") if n}
    if trial:
        paths.update(n for n in TRIAL_FILES if (root / n).is_file())
    files = {}
    for name in sorted(filter(deploy._source_name, paths)):
        files[name] = sha(regular(root / name))
    required = KIT_FILES | {"uv.lock", "scripts/deploy/windows.ps1", "scripts/deploy/macos.sh"}
    missing = required.difference(files)
    if missing:
        raise ValueError("Missing release inputs: " + ", ".join(sorted(missing)))
    return files, commit, dirty


def browser_package(scratch, supplied):
    if supplied is None:
        lab = runpy.run_path(str(ROOT / "examples/python-workshop/browser/build_lab.py"))
        try:
            supplied = lab["pack"](lab["build"](scratch / "lab", lab["OUTPUT"] / "runtime"))
        except (OSError, ValueError, RuntimeError) as exc:
            raise ValueError("Provide --python-lab or prepare the browser runtime with build_lab.py --download --zip") from exc
    path = regular(supplied.absolute())
    if path.stat().st_size > 8 * 1024 * 1024 or sha(path) != deploy.PYTHON_LAB_SHA256:
        raise ValueError("Use --python-lab with the reviewed Autograde-Python-Lab.zip for this release")
    return path


def stage_build_tools(scratch, build_tools):
    """Pass only the approved wheel to uv, even when using a shared wheelhouse."""
    path = build_tools.absolute() / SETUPTOOLS_WHEEL
    try:
        with regular(path).open("rb") as stream:
            wheel = stream.read((1 << 20) + 1)
    except (OSError, ValueError) as exc:
        raise ValueError(
            f"Provide a regular {SETUPTOOLS_WHEEL} using --build-tools DIR. "
            f"On a connected build machine prepare it separately with "
            f"python3.12 -m pip download --no-deps --only-binary=:all: "
            f"--dest .cache/python-institution-build setuptools=={SETUPTOOLS_VERSION}. "
            "Copy that directory to the offline builder."
        ) from exc
    if hashlib.sha256(wheel).hexdigest() != SETUPTOOLS_SHA256:
        raise ValueError(f"Unapproved {SETUPTOOLS_WHEEL}. Expected SHA-256 {SETUPTOOLS_SHA256}")
    staged = scratch / "build-tools"
    staged.mkdir(mode=0o700)
    (staged / SETUPTOOLS_WHEEL).write_bytes(wheel)
    constraints = scratch / "build-constraints.txt"
    constraints.write_text(
        f"setuptools=={SETUPTOOLS_VERSION} --hash=sha256:{SETUPTOOLS_SHA256}\n", encoding="ascii")
    return staged, constraints


def build_environment(scratch):
    """Keep repository credentials, user configuration and tool caches out of the build."""
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "PATHEXT", "COMSPEC") if k in os.environ}
    home, temp = scratch / "home", scratch / "tmp"
    home.mkdir(mode=0o700)
    temp.mkdir(mode=0o700)
    env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home), APPDATA=str(home),
               XDG_CONFIG_HOME=str(home), XDG_CACHE_HOME=str(home), TMPDIR=str(temp), TEMP=str(temp),
               TMP=str(temp), SOURCE_DATE_EPOCH="946684800", PYTHONNOUSERSITE="1", PYTHONUTF8="1")
    return env


def build_artifacts(source, scratch, build_tools):
    if sys.version_info[:2] != (3, 12):
        raise ValueError("Run the institutional build with Python 3.12")
    staged, constraints = stage_build_tools(scratch, build_tools)
    env = build_environment(scratch)
    executable = shutil.which("uv")
    if not executable:
        raise ValueError(f"Provide uv {UV_VERSION} on PATH")
    uv = str(Path(executable).resolve(strict=True))
    version = subprocess.check_output([uv, "--version"], cwd=source, env=env, text=True).split()
    if version[:2] != ["uv", UV_VERSION]:
        raise ValueError(f"Use the reviewed uv {UV_VERSION} for the institutional build")
    common = ["--offline", "--no-cache", "--no-config", "--no-python-downloads", "--python", sys.executable]
    wheels = scratch / "wheels"
    # uv accepts whitespace-separated constraint paths. Use the fixed sibling
    # paths below even when the parent folder has spaces or non-ASCII characters.
    subprocess.run([uv, "build", *common, "--wheel", "--out-dir", str(wheels),
                    "--no-index", "--find-links", os.path.relpath(staged, source),
                    "--build-constraints", os.path.relpath(constraints, source), "--require-hashes"],
                   cwd=source, env=env, check=True)
    wheel, = wheels.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        metadata, = [name for name in archive.namelist() if name.endswith(".dist-info/WHEEL")]
        if f"Generator: setuptools ({SETUPTOOLS_VERSION})".encode() not in archive.read(metadata).splitlines():
            raise ValueError("Unexpected server wheel generator")
    requirements = subprocess.check_output(
        [uv, "export", *common, "--locked", "--extra", "server", "--no-dev",
         "--no-emit-project", "--no-header"], cwd=source, env=env)
    if not requirements.count(b"--hash=sha256:") or b"uvicorn==" not in requirements:
        raise ValueError("Missing locked server dependencies")
    return wheel, requirements


def build_server(source, manifest, scratch, python_lab, *, build_tools=DEFAULT_BUILD_TOOLS):
    wheel, requirements = build_artifacts(source, scratch, build_tools)
    sys.path.insert(0, str(ROOT / "examples/python-workshop"))
    from build_kit import read_wheel
    read_wheel(wheel)
    packaged = "release/" + wheel.name
    (source / "release").mkdir()
    (source / deploy.SERVER_REQUIREMENTS).write_bytes(requirements)
    shutil.copyfile(wheel, source / packaged)
    shutil.copyfile(python_lab, source / deploy.PYTHON_LAB)
    for name in (deploy.SERVER_REQUIREMENTS, packaged, deploy.PYTHON_LAB):
        manifest[name] = sha(source / name)
    deploy.write_json(source / deploy.EXPORT_MANIFEST, manifest)
    if deploy.source_files(source) != manifest:
        raise ValueError("The source changed during packaging")


def instructions(root, kit):
    source = kit / "source"
    extra = {}
    for os_name, expected in PROFILE_HASHES.items():
        dest = Path("config/deployment/institution-" + os_name + ".example.json")
        example = json.loads(regular(root / dest).read_bytes())
        if hashlib.sha256(json.dumps(example, sort_keys=True).encode()).hexdigest() != expected:
            raise ValueError("Expected an unconfigured example: " + dest.name)
        example.update(http_server="uvicorn-asgi", instructor_assignment_languages="python")
        validate_profile(dict(example, runner_image="registry.example.edu/runner@sha256:" + "1" * 64))
        deploy.write_json(source / dest, example)
    for name in GUIDES:
        rel = "docs/operations/" + name + ".md"
        extra[source / rel] = root / rel
    extra[kit / "START-HERE.md"] = root / "scripts/deploy/INSTITUTION-PYTHON.md"
    for dest, origin in extra.items():
        def link(m):
            target = m[2].split("#", 1)[0]
            if not target or target.startswith(("https://", "http://")):
                return m[0]
            candidate = (dest.parent / target).resolve()
            if candidate.is_relative_to(kit) and (candidate in extra or candidate.is_file()):
                return m[0]
            # Operational manuals refer to optional developer-only rehearsals.
            # Keep the topic without shipping a broken link or the development tree.
            if dest.name == "START-HERE.md":
                raise ValueError("Missing getting-started link: " + target)
            return m[1] + " (개발 저장소 참고)"
        deploy.write_private(dest, LINK.sub(link, regular(origin).read_text(encoding="utf-8")))


def archive(kit, output):
    names = {}
    for path in kit.rglob("*"):
        name = path.relative_to(kit).as_posix()
        if path.is_symlink() or path.resolve(strict=True) != path or any(c in name for c in "\r\n\\"):
            raise ValueError("Unsafe archive member")
        if not path.is_dir() and name != "SHA256SUMS":
            names[name] = regular(path)
    sums = "".join(sha(names[n]) + "  " + n + "\n" for n in sorted(names))
    deploy.write_private(kit / "SHA256SUMS", sums)
    names["SHA256SUMS"] = kit / "SHA256SUMS"
    with output.open("xb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for name, path in sorted(names.items()):
                if path.is_symlink() or path.resolve() != path:
                    raise ValueError("Unsafe archive member")
                item = tarfile.TarInfo(NAME + "/" + name)
                item.size = path.stat().st_size
                item.mode = 0o700 if name.endswith(".sh") else 0o600
                with path.open("rb") as data:
                    tar.addfile(item, data)
    with tarfile.open(output, "r:gz") as tar:
        if tar.getnames() != [NAME + "/" + n for n in sorted(names)]:
            raise ValueError("Inconsistent release members")
        for entry, (_, path) in zip(tar, sorted(names.items())):
            if not entry.isfile() or tar.extractfile(entry).read() != path.read_bytes():
                raise ValueError("Release verification failed")


def build(output, *, trial=False, python_lab=None, build_tools=DEFAULT_BUILD_TOOLS):
    if not output.name.endswith(".tar.gz") or output.exists() or output.is_symlink():
        raise ValueError("Specify a new .tar.gz file")
    manifest, commit, dirty = snapshot(ROOT, trial)
    output.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as folder:
        scratch = Path(folder)
        kit = scratch / NAME
        kit.mkdir()
        source = kit / "source"
        deploy._copy_snapshot(ROOT, source, manifest)
        # Build outside the final tree so setuptools intermediates cannot enter the delivery.
        work = scratch / "build"
        deploy.copy_source(source, work)
        final = dict(manifest)
        build_server(work, final, scratch, browser_package(scratch, python_lab), build_tools=build_tools)
        shutil.copytree(work / "release", source / "release")
        deploy.write_json(source / deploy.EXPORT_MANIFEST, final)
        if deploy.source_files(source) != final:
            raise ValueError("Release inputs changed")
        instructions(ROOT, kit)
        if snapshot(ROOT, trial) != (manifest, commit, dirty):
            raise ValueError("Working tree changed while creating the kit")
        receipt = dict(schema="autograde.python-installation.v1", source_commit=commit, modified=dirty,
                       trial=trial, production_approved=False, source_files=len(final),
                       manifest_sha256=sha(source / deploy.EXPORT_MANIFEST),
                       wheel_sha256=final[deploy._server_wheel(final)],
                       requirements_sha256=final[deploy.SERVER_REQUIREMENTS])
        deploy.write_json(kit / "RELEASE.json", receipt)
        file = scratch / "kit.tar.gz"
        archive(kit, file)
        file.chmod(0o600)
        os.link(file, output)
        return dict(receipt, sha256=sha(file), archive=str(output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial", action="store_true", help="Build an explicitly marked local evaluation package")
    parser.add_argument("--python-lab", type=Path, help="Reviewed student ZIP (default: rebuild offline from runtime cache)")
    parser.add_argument("--build-tools", type=Path, default=DEFAULT_BUILD_TOOLS,
                        help=f"Offline directory with {SETUPTOOLS_WHEEL} (default: .cache/python-institution-build). "
                             f"Run with Python 3.12 and uv {UV_VERSION}.")
    parser.add_argument("--output", type=Path, required=True, help="New .tar.gz path")
    args = parser.parse_args()
    try:
        result = build(args.output, trial=args.trial, python_lab=args.python_lab, build_tools=args.build_tools)
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
