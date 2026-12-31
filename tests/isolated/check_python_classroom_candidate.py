"""Rehearse a trusted institutional archive using its installed Python wheel.

Run with the QA Python (-IB) that provides pytest and Playwright. Supply a
second, clean --python venv with the candidate wheel and runtime dependencies.
--web supplies npm dependencies with the institutional semver override already
applied. This test only verifies a private copy. Never reuse a checkout server,
an existing .next cache, the development lab template, or a live database.
"""
from argparse import ArgumentParser
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import runpy
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "Autograde-Institution-Python/source/"
LAB = "release/Autograde-Python-Lab.zip"
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
SEMVER_TOOL = "scripts/next_semver_rebuild.py"
# Same reviewed verifier pinned by the institutional deployer.
SEMVER_TOOL_SHA256 = "a0179049aad8ac9f2e77a4ef0f883e83277cd675ac62d65982102e6ad416392d"
TESTS = (
    "check_first_course", "first_course_server", "classroom_https", "conftest",
    "test_python_practice_autosave", "test_python_practice_draft", "test_bicycle_portal",
    "test_python_https_classroom", "test_python_lesson_export", "python_class_load",
    "python_web_classroom",
)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def stage(root, archive, expected, web):
    payload = archive.read_bytes()
    if sha256(payload).hexdigest() != expected:
        raise ValueError("Candidate archive digest mismatch")
    # Only deploy configuration, frontend and exercise data come from the
    # archive's source directory. No backend Python source is importable here.
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
        for entry in tar:
            if not entry.name.startswith(PREFIX):
                continue
            name = entry.name[len(PREFIX):]
            if not (name.startswith(("web/", "config/", "scripts/deploy/", "src/autograde/workshops/python_bicycle/"))
                    or name in (WHEEL, LAB, SEMVER_TOOL, "src/autograde/web_tokens.css", ".autograde-source-manifest.json")):
                continue
            rel = PurePosixPath(name)
            if (not entry.isfile() or rel.is_absolute() or '..' in rel.parts or str(rel) != name
                    or any(p in {'.next', 'node_modules'} or p.startswith('.env') for p in rel.parts)):
                raise ValueError("Unexpected candidate input")
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as stream:
                stream.write(tar.extractfile(entry).read())
    manifest = json.loads((root / ".autograde-source-manifest.json").read_bytes())
    for name in (LAB, WHEEL, 'web/package-lock.json'):
        if digest(root / name) != manifest[name]:
            raise ValueError(f"Manifest mismatch for {name}")
    if digest(web / "package-lock.json") != manifest["web/package-lock.json"]:
        raise ValueError("npm dependency lock differs from the release")
    modules = web / "node_modules"
    if modules.is_symlink() or not modules.is_dir():
        raise ValueError("Use the installed npm directory from a clean candidate")
    shutil.copytree(modules, root / "web/node_modules", symlinks=True)
    # Reuse the real browser scenarios without inheriting their checkout ROOT.
    (root / 'tests/isolated').mkdir(parents=True)
    for name in TESTS:
        path = f'tests/isolated/{name}.py'
        shutil.copyfile(ROOT / path, root / path)
    for name in ('demo_python_class', 'faculty_live'):
        path = f'scripts/{name}.py'
        shutil.copyfile(ROOT / path, root / path)


def verify_semver(root):
    tool = root / SEMVER_TOOL
    if tool.is_symlink() or digest(tool) != SEMVER_TOOL_SHA256:
        raise ValueError("Unreviewed Next.js semver verifier")
    api = runpy.run_path(str(tool))
    # The workstation's original npm ci installation must never be silently
    # repaired by the acceptance script. Even the scratch copy is verify-only.
    vendor = root / 'scripts/deploy/web_vendor'
    component = api['provenance']()['replacement']['component']
    if component != 'semver@7.8.6' or api['apply'](root / 'web', vendor, verify=True) != 'verified':
        raise ValueError("Next.js semver verification failed")
    return dict(semver_verified=True, semver_component=component,
                semver_provenance_sha256=digest(vendor / 'provenance.json'))


def build_web(root, env):
    before = verify_semver(root)
    subprocess.run(['node', 'node_modules/next/dist/bin/next', 'build', '--webpack'], env=env,
                   cwd=root / 'web', timeout=240, check=True)
    if verify_semver(root) != before:
        raise ValueError("Next.js semver component changed during the build")
    return before


def verify_install(site, wheel):
    package = site / "autograde"
    if package.resolve() != package or any(p.is_symlink() for p in package.rglob('*')):
        raise ValueError("Expected a regular, isolated installation")
    installed = {p.relative_to(site).as_posix(): digest(p) for p in package.rglob('*')
                 if p.is_file() and '__pycache__' not in p.parts}
    with zipfile.ZipFile(wheel) as z:
        packaged = {name: sha256(z.read(name)).hexdigest() for name in z.namelist() if name.startswith('autograde/')}
    if installed != packaged or 'autograde/__init__.py' not in installed:
        raise ValueError("Installed server differs from the candidate wheel")
    return len(installed)


def autosave_args(root, image):
    # Load tests/isolated/conftest.py before pytest sees any other existing path.
    return ['tests/isolated/test_python_practice_autosave.py', '-q', '-p', 'no:cacheprovider', '--tb=short',
            '--basetemp', str(root / 'practice'), '--classroom-nginx', 'native',
            '--classroom-next', str(root / 'web'), '--classroom-http-server', 'uvicorn-asgi',
            '--isolated-grading-image', image, '--python-editor-browser', 'chrome']


def rehearse(qa_site):
    # This entry runs under the clean runtime venv via -IB. Verify the package
    # before exposing the QA dependencies, without processing their .pth files.
    if not __debug__ or sys.prefix == sys.base_prefix or not sys.flags.isolated:
        raise ValueError("Use a clean Python venv with assertions enabled")
    root = Path.cwd()
    site = Path(sysconfig.get_path("purelib")).resolve()
    count = verify_install(site, root / WHEEL)
    import autograde
    from autograde.python_lab_browser import read_template, PAGE

    def verify_imports():
        for name, mod in tuple(sys.modules.items()):
            if name == 'autograde' or name.startswith('autograde.'):
                if not Path(mod.__file__).resolve().is_relative_to(site / 'autograde'):
                    raise ValueError(f"Unexpected import for {name}")

    verify_imports()
    sys.path.extend([qa_site, str(root / 'tests/isolated')])
    import pytest
    from check_first_course import IMAGE, verify

    web = root / "web"
    verify(web, root / 'opening', readiness=True, verification=True)
    template = root / PAGE
    template.write_bytes(read_template(root / LAB, packaged=True))
    os.environ['AUTOGRADE_PYTHON_LAB_HTML'] = str(template)
    code = pytest.main(autosave_args(root, IMAGE))
    if code != 0:
        raise RuntimeError('Installed browser autosave check failed')
    verify_imports()
    if any((root / 'build').glob('tls-class-*')):
        raise RuntimeError("Disposable HTTPS classroom was not cleaned up")
    (root / "result.json").write_text(json.dumps(dict(installed_package_files=count,
        installed_imports_checked=True, exercise_lab_sha256=digest(root / LAB), image=IMAGE,
        wheel_sha256=digest(root / WHEEL), next_build_id=(web / ".next/BUILD_ID").read_text().strip())))


def candidate(archive, expected, web, python, evidence):
    if not __debug__ or os.geteuid() == 0 or os.environ.get('DOCKER_HOST'):
        raise ValueError("Use an unoptimized QA interpreter with a local Docker context as a regular user.")
    if os.path.lexists(evidence):
        raise ValueError("Use a new evidence directory")
    # Keep venv/bin/python un-resolved, even when Python is a symlink.
    python = python.absolute()
    evidence = evidence.absolute()
    qa_site = sysconfig.get_path("purelib")
    env = {key: os.environ[key] for key in ('PATH', 'HOME', 'DOCKER_CONTEXT', 'DOCKER_CONFIG', 'TMPDIR', 'LANG')
           if key in os.environ}
    env.update(NEXT_TELEMETRY_DISABLED='1', PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    with tempfile.TemporaryDirectory(prefix='ag-installed-', dir='/tmp') as scratch:
        root = Path(scratch).resolve()
        stage(root, archive, expected, web)
        semver = build_web(root, env)
        subprocess.run([python, '-IB', '-c',
                        'import sys,runpy;runpy.run_path(sys.argv[1])["rehearse"](sys.argv[2])',
                        Path(__file__).resolve(), qa_site], env=env, cwd=root, check=True)
        shots = {f'activation-{name}-{width}.png': root / 'opening' for name in ('needed', 'issued')
                 for width in (1366, 375)}
        shots.update({f'autosave-{name}.png': root / 'practice/test_python_practice_autosave0'
                      for name in ('mobile', 'conflict', 'saved', 'opt-in')})
        # Required captures also reject a pytest skip or accidental test deselection.
        capture_hashes = {name: digest(folder / name) for name, folder in shots.items()}
        report = json.loads((root / 'result.json').read_text())
        report.update(**semver, archive_sha256=expected, screenshots=capture_hashes, activation=True,
                      first_grade=100, autosave=True, official_submissions_from_autosave=0)
        evidence.mkdir(mode=0o700, parents=True)
        for name, folder in shots.items():
            shutil.copyfile(folder / name, evidence / name)
    (evidence / 'check.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print("PASS · verified installed wheel, clean Next.js build, first course, grade and autosave", flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for arg in ('archive', 'web', 'python', 'evidence'):
        parser.add_argument('--' + arg, type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    candidate(args.archive, args.sha256, args.web, args.python, args.evidence)
