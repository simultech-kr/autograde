"""Run the real Finder launcher offline in disposable, space-containing kit paths."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Finder launcher requires Bash")
SCRIPT = Path(__file__).resolve().parents[2] / "scripts/prepare-python-demo.command"
DIGEST = "sha256:" + "a" * 64
PIN = "registry.example/approved/fixed-stdio@" + DIGEST
STUB = """#!/bin/sh
exec "$HOST_PYTHON" -I "$BIN/runner.py" "${0##*/}" "$@"
"""
RUNNER = r"""
import json, os, sys, zipfile
from pathlib import Path
name, *args = sys.argv[1:]
if name == 'python3.12' and args[:3] == ['-I', '-B', '-']:
    os.execv(sys.executable, [sys.executable, *args])
if name == 'python3.12' and '-c' in args:
    sys.exit(int(os.environ.get('BAD_VERSION', '0')))
with Path(os.environ['CALLS']).open('a') as stream:
    print(json.dumps([name, *args]), file=stream)
if name == 'python3.12':
    assert args == ['-I', '-m', 'venv', '.venv']
    entry = Path('.venv/bin/python')
    entry.parent.mkdir()
    entry.write_bytes((Path(os.environ['BIN'])/'python3.12').read_bytes())
    entry.chmod(0o700)
elif name == 'python':
    if '-c' not in args:
        assert args[:3] == ['-I', '-m', 'pip']
        assert os.environ['PIP_CONFIG_FILE'] == os.devnull
        if 'install' in args and not os.environ.get('FAIL_PIP'):
            site = Path('.venv/lib/python3.12/site-packages')
            with zipfile.ZipFile(args[-1]) as wheel:
                wheel.extractall(site)
            info = site / 'school_autograde-1.2.3.dist-info'
            (info / 'RECORD').write_text('rewritten by pip')
            (info / 'INSTALLER').write_text('pip')
            cache = site / 'autograde/__pycache__'
            cache.mkdir(exist_ok=True)
            (cache / 'python_workshop.cpython-312.pyc').touch()
            if os.environ.get('BROKEN_INSTALL'):
                (site / 'autograde/python_workshop.py').unlink()
        sys.exit(int(os.environ.get('FAIL_PIP', '0')))
elif name == 'git':
    assert args == ['--version']
elif name == 'docker':
    if args == ['context', 'show']:
        print('desktop-linux')
    elif args[0] == 'context':
        assert args[1:3] == ['inspect', 'desktop-linux']
        print(os.environ.get('CONTEXT', 'unix:///var/run/docker.sock'))
    elif args[0] == 'info':
        assert os.environ['DOCKER_CONTEXT'] == 'desktop-linux'
        if args[-1] == '{{json .DriverStatus}}':
            print('[]' if os.environ.get("CLASSIC") else '[["driver-type","io.containerd.snapshotter.v1"]]')
        else:
            print('linux')
    elif args[:2] == ['image', 'ls']:
        assert args == ['image','ls','--no-trunc','--quiet','autograde-kit-python:test']
        if os.environ.get('TAGGED'):
            print('sha256:' + 'b'*64)
    elif args[:2] == ['image','load']:
        assert args == ['image','load','--quiet','--input','offline/python-arm64.tar']
        sys.exit(int(os.environ.get('LOAD_FAILED', '0')))
    elif args[0] == 'build':
        assert args[1:4] == ['--builder', 'desktop-linux', '--load']
        assert 'BUILDX_BUILDER' not in os.environ
        assert args[-1] == '-' and '--push' not in args and '--tag' in args
        assert sys.stdin.read() == 'FROM local-lesson\n'
    else:
        assert args[:2] == ['image', 'inspect']
        target = args[-1]
        pin = target if '@' in target else target.split(':')[0] + '@sha256:' + 'a'*64
        print(json.dumps({'Os': os.environ.get('IMAGE_OS', 'linux'),
                          'RepoDigests': [] if os.environ.get('NO_DIGEST') else [pin]}))
elif name == 'demo-python.command':
    assert args == ['--check']
    assert Path('build/python-class-demo/image.txt').is_file()
    sys.exit(int(os.environ.get('FAIL_DEMO', '0')))
else:
    raise AssertionError(name)
"""


@pytest.fixture
def kit(tmp_path):
    root = tmp_path / "교수자 시연 자료" / "server"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    dockerfile = root / "runtime/fixed-stdio/Dockerfile"
    dockerfile.parent.mkdir(parents=True)
    dockerfile.write_text("FROM local-lesson\n")
    (scripts / "demo_python_class.py").touch()
    (scripts / "python_demo_console.py").touch()
    (scripts / "python_demo_console.html").touch()
    (scripts / "ide").mkdir()
    (scripts / "ide/demo-macos-seat.mjs").touch()
    for name in ("author-python.command", "teach-python.command"):
        (scripts / name).touch(mode=0o700)
    wheel = root / "school_autograde-1.2.3-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("autograde/__init__.py", "")
        archive.writestr("autograde/python_workshop.py", "# lesson")
        archive.writestr("autograde/workshops/python_bicycle/instructor/tests.json", "[]")
        for entry in ("METADATA", "WHEEL", "RECORD"):
            archive.writestr(f"school_autograde-1.2.3.dist-info/{entry}", entry)
    launch = shutil.copy(SCRIPT, scripts)
    Path(launch).chmod(0o700)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    (binaries / "runner.py").write_text(RUNNER)
    calls = tmp_path / "calls"
    for stub in (binaries / "git", binaries / "python3.12", binaries / "docker", scripts / "demo-python.command"):
        stub.write_text(STUB)
        stub.chmod(0o700)
    manifest = root / "KIT-SHA256.json"
    manifest.write_text(json.dumps({item.relative_to(root).as_posix(): hashlib.sha256(item.read_bytes()).hexdigest()
                                    for item in root.rglob("*") if item.is_file()}))

    def run(*args, reply="", **extra):
        calls.write_text("")
        result = subprocess.run(["/bin/bash", launch, *args], cwd=tmp_path, input=reply,
            capture_output=True, text=True, timeout=12,
            env={"PATH": f"{binaries}:/usr/bin:/bin", "HOME": str(tmp_path), "BIN": str(binaries),
                 "HOST_PYTHON": sys.executable, "CALLS": str(calls), **extra})
        result.calls = [json.loads(item) for item in calls.read_text().splitlines()]
        assert "Traceback" not in result.stderr, result.stderr
        return result

    return SimpleNamespace(root=root, wheel=wheel, manifest=manifest,
                           pin=root / "build/python-class-demo/image.txt", run=run)


@pytest.mark.parametrize(("host", "endpoint", "expected_calls"), [
    ("tcp://remote.invalid:2376", "unix:///local", []),
    ("", "ssh://remote.invalid", ["context show", "context inspect"]),
    ("", "unix:///local", ["context show", "context inspect", "info --format"]),
])
def test_relaunch_checks_current_docker_context_before_using_the_class(kit, tmp_path, host, endpoint, expected_calls):
    # A teacher can change the selected engine between preparing the kit and
    # opening the IDE. Never contact Docker in this test, even if installed.
    python = kit.root / ".venv/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text('#!/bin/sh\n[ "$1" = -c ] || echo launched > "$STARTED"\nexit 0\n')
    python.chmod(0o700)
    kit.pin.parent.mkdir(parents=True)
    kit.pin.write_text(PIN + "\n")
    launch = shutil.copy(SCRIPT.with_name("demo-python.command"), kit.root / "scripts")
    calls, started = tmp_path / "docker-calls", tmp_path / "started"
    harness = """
    git() { return 0; }
    docker() {
        printf '%s %s\\n' "$1" "$2" >> "$CALLS"
        case "$1 $2" in
            "context show") echo test-engine ;;
            "context inspect") echo "$ENDPOINT" ;;
            "info --format") echo linux ;;
            *) return 1 ;;
        esac
    }
    source "$0" --check
    """
    result = subprocess.run(["/bin/bash", "-c", harness, launch], cwd=tmp_path, timeout=10,
                            env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "DOCKER_HOST": host,
                                 "ENDPOINT": endpoint, "CALLS": str(calls), "STARTED": str(started)},
                            capture_output=True, text=True)
    assert (calls.read_text().splitlines() if calls.exists() else []) == expected_calls
    if "info --format" in expected_calls:
        assert result.returncode == 0 and started.is_file()
    else:
        assert result.returncode != 0 and "원격 Docker" in result.stderr
        assert not started.exists()


def test_finder_consent_build_pin_and_repeat_without_network(kit):
    refused = kit.run(reply="\n")
    assert refused.returncode and "[y/N]" in refused.stdout
    assert not kit.pin.exists() and not (kit.root / ".venv").exists()
    assert all(call[0] == "git" or call[:2] in (["docker", "context"], ["docker", "info"])
               for call in refused.calls)
    first = kit.run(reply="예\n", BUILDX_BUILDER="remote-builder")
    assert first.returncode == 0 and "준비 완료" in first.stdout, first.stderr
    pip, = [call for call in first.calls if "pip" in call]
    assert pip[-1] == str(kit.wheel.resolve()) and "--require-virtualenv" in pip
    build, = [call for call in first.calls if call[:2] == ["docker", "build"]]
    repo = build[build.index("--tag") + 1].split(":")[0]
    pin = f"docker.io/library/{repo}@{DIGEST}"
    assert kit.pin.read_text() == pin + "\n" and not kit.pin.stat().st_mode & 0o077
    assert first.calls[-2][-1] == pin and first.calls[-1] == ["demo-python.command", "--check"]
    second = kit.run()
    assert second.returncode == 0 and "[y/N]" not in second.stdout, second.stderr
    assert not any("pip" in call or "build" in call or "venv" in call for call in second.calls)
    assert second.calls[-1] == first.calls[-1]
    kit.wheel.write_bytes(b"changed server")
    mismatch = kit.run("--allow-network")
    assert mismatch.returncode and not mismatch.calls and "SHA-256" in mismatch.stderr
    # Even a coherent replacement kit must not reuse an unrelated environment.
    hashes = json.loads(kit.manifest.read_text())
    hashes[kit.wheel.name] = hashlib.sha256(kit.wheel.read_bytes()).hexdigest()
    kit.manifest.write_text(json.dumps(hashes))
    other = kit.run("--allow-network")
    assert other.returncode and not other.calls and ".venv" in other.stderr


@pytest.mark.parametrize("name", [
    "school_autograde-1.2.3-py3-none-any.whl", "scripts/demo-python.command",
    "scripts/author-python.command", "scripts/teach-python.command", "scripts/demo_python_class.py",
    "scripts/python_demo_console.py", "scripts/python_demo_console.html", "scripts/ide/demo-macos-seat.mjs",
    "runtime/fixed-stdio/Dockerfile",
])
def test_disagrees_with_kit_before_external_calls_or_install(kit, name):
    (kit.root / name).write_bytes(b"mixed version")
    result = kit.run("--allow-network")
    assert result.returncode and not result.calls and "SHA-256" in result.stderr and name in result.stderr
    assert not (kit.root / ".venv").exists() and not kit.pin.exists()


@pytest.mark.parametrize("change", ["absent", "invalid", "incomplete", "unexpected", "symlink", "folder-link"])
def test_damaged_manifest_or_link_stops_before_setup(kit, tmp_path, change):
    if change == "absent":
        kit.manifest.unlink()
    elif change == "invalid":
        kit.manifest.write_text("{")
    elif change in {"incomplete", "unexpected"}:
        hashes = json.loads(kit.manifest.read_text())
        if change == "incomplete":
            del hashes["scripts/demo_python_class.py"]
        else:
            hashes["../outside"] = "a" * 64
        kit.manifest.write_text(json.dumps(hashes))
    else:
        target = kit.manifest if change == "symlink" else kit.root / "scripts/ide"
        moved = target.rename(tmp_path / "outside")
        target.symlink_to(moved, target_is_directory=moved.is_dir())
    result = kit.run("--allow-network")
    assert result.returncode and not result.calls and "새 폴더" in result.stderr
    assert not (kit.root / ".venv").exists() and not kit.pin.exists()


def test_pinned_image_and_retry_after_failed_install(kit):
    args = ["--allow-network", "--image", PIN]
    failed = kit.run(*args, FAIL_PIP="1")
    assert failed.returncode and not kit.pin.exists() and "설치에 실패" in failed.stderr
    assert kit.run("--image", PIN).returncode  # Retry requires fresh consent.
    result = kit.run(*args)
    assert result.returncode == 0 and kit.pin.read_text() == PIN + "\n", result.stderr
    assert not any("build" in call for call in result.calls)
    failed_check = kit.run(FAIL_DEMO="2")
    assert failed_check.returncode and "시연 점검 실패" in failed_check.stderr
    assert "준비 완료" not in failed_check.stdout


@pytest.mark.parametrize("existing", [".venv", "build/python-class-demo/venv", "build", "build/python-class-demo/image.txt"])
def test_never_overwrites_unmanaged_environment_pin_or_link(kit, tmp_path, existing):
    path = kit.root / existing
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.name == "build":
        path.symlink_to(tmp_path, target_is_directory=True)
    elif path.name == "image.txt":
        path.write_text(PIN.replace("approved", "another") + "\n")
    else:
        path.mkdir()
        (path / "private").write_bytes(b"existing")
    result = kit.run("--allow-network", "--image", PIN)
    assert result.returncode and not result.calls
    if path.name == "build":
        assert path.is_symlink() and not (tmp_path / "python-class-demo").exists()
    elif path.name == "image.txt":
        assert "another" in kit.pin.read_text()
    else:
        assert (path / "private").read_bytes() == b"existing"


@pytest.mark.parametrize("args,env", [
    (["--image", "example/fixed:latest"], {}),
    (["--image", PIN], {"NO_DIGEST": "1"}),
    (["--image", PIN], {"IMAGE_OS": "windows"}),
    ([], {"CONTEXT": "ssh://remote.example"}),
    ([], {"BAD_VERSION": "1"}),
])
def test_invalid_setup_stops_before_install_or_build(kit, args, env):
    result = kit.run("--allow-network", *args, **env)
    assert result.returncode and not (kit.root / ".venv").exists() and not kit.pin.exists()
    assert not any("build" in call for call in result.calls)


def test_build_without_repo_digest_never_uses_image_id(kit):
    result = kit.run("--allow-network", NO_DIGEST="1")
    assert result.returncode and "저장소 SHA-256" in result.stderr
    assert not kit.pin.exists() and not any("demo-python.command" in call for call in result.calls)


@pytest.fixture
def local_kit(kit):
    """Match the generated offline installer without depending on a system Docker daemon."""
    folder = kit.root / "offline"
    folder.mkdir()
    files = {"offline/python-arm64.tar": b"archive", "offline/test-1-py3-none-any.whl": b"wheel"}
    for name, data in files.items():
        (kit.root / name).write_bytes(data)
    metadata = dict(image="offline/python-arm64.tar", tag="docker.io/library/autograde-kit-python:test",
                    pin="docker.io/library/autograde-kit-python@" + DIGEST,
                    wheels=["offline/test-1-py3-none-any.whl"],
                    hashes={key: hashlib.sha256(data).hexdigest() for key, data in files.items()})
    installer = kit.root / "scripts/prepare-python-demo.command"
    installer.write_text(installer.read_text().replace("OFFLINE = None", "OFFLINE = " + json.dumps(metadata))
                         .replace('sys.platform == "darwin" and platform.machine() == "arm64"',
                                  'os.environ.get("NO_ARM") is None'))
    hashes = json.loads(kit.manifest.read_text())
    hashes.update(metadata["hashes"])
    hashes[installer.relative_to(kit.root).as_posix()] = hashlib.sha256(installer.read_bytes()).hexdigest()
    kit.manifest.write_text(json.dumps(hashes))
    return kit


def test_offline_first_install_then_repeat_preserves_existing_docker_image(local_kit):
    first = local_kit.run("--prepare-only")
    assert first.returncode == 0, first.stderr
    assert "네트워크 사용" not in first.stdout and "준비 완료" not in first.stdout
    install, = [cmd for cmd in first.calls if "pip" in cmd and "install" in cmd]
    assert {"--no-index", "--no-deps", "--only-binary=:all:", "offline/test-1-py3-none-any.whl"} <= set(install)
    assert any("pip" in cmd and "check" in cmd for cmd in first.calls)
    assert any(cmd[:3] == ["docker", "image", "load"] for cmd in first.calls)
    assert local_kit.pin.read_text().strip().endswith(DIGEST)
    assert not any(cmd[0] == "demo-python.command" for cmd in first.calls)
    repeat = local_kit.run(TAGGED="1")
    assert repeat.returncode == 0 and "준비 완료" in repeat.stdout
    assert not any({"pip", "load", "build", "pull", "push"}.intersection(cmd) for cmd in repeat.calls)


def test_missing_server_module_after_pip_success_never_marks_install_complete(local_kit):
    result = local_kit.run("--prepare-only", BROKEN_INSTALL="1")
    assert result.returncode and "설치본" in result.stderr and "새 폴더" in result.stderr
    assert not (local_kit.root / ".venv/.installed").exists() and not local_kit.pin.exists()
    assert not any("load" in call or "demo-python.command" in call for call in result.calls)
    # An incomplete server tree is not a clean retry of an interrupted download.
    again = local_kit.run("--prepare-only")
    assert again.returncode and "새 폴더" in again.stderr and not again.calls


@pytest.mark.parametrize("damage", [
    "missing", "edited", "lesson", "stale-module", "stale-dist", "metadata", "link", "marker-link",
])
def test_reused_install_checks_wheel_before_running_venv_or_docker(local_kit, tmp_path, damage):
    kit = local_kit
    assert kit.run("--prepare-only").returncode == 0
    env = kit.root / ".venv"
    site = env / "lib/python3.12/site-packages"
    module = site / "autograde/python_workshop.py"
    marker = env / ".installed"
    private = kit.root / "build/python-class-demo/student.py"
    private.write_bytes(b"student work")
    before = marker.stat().st_mtime_ns
    if damage == "missing":
        module.unlink()
    elif damage == "edited":
        module.write_bytes(b"# change")  # Same size as the original.
    elif damage == "lesson":
        (site / "autograde/workshops/python_bicycle/instructor/tests.json").write_bytes(b"{}")
    elif damage == "stale-module":
        (site / "autograde/old_server.py").touch()
    elif damage == "stale-dist":
        (site / "school_autograde-0.1.0.dist-info").mkdir()
    elif damage == "metadata":
        (site / "school_autograde-1.2.3.dist-info/METADATA").write_text("old")
    else:
        path = module if damage == "link" else marker
        other = path.rename(tmp_path / "other")
        path.symlink_to(other)
    result = kit.run("--prepare-only")
    assert result.returncode and "새 폴더" in result.stderr and not result.calls
    assert private.read_bytes() == b"student work" and marker.stat().st_mtime_ns == before
    if damage == "edited":
        assert module.read_bytes() == b"# change"


@pytest.mark.parametrize("args,env", [
    (["--allow-network"], {}), (["--image", PIN], {}), ([], {"NO_ARM": "1"}),
    ([], {"TAGGED": "1", "NO_DIGEST": "1"}), ([], {"CLASSIC": "1"}),
    ([], {"FAIL_PIP": "1"}), ([], {"LOAD_FAILED": "1"}),
])
def test_offline_setup_refuses_incompatible_input_and_docker_without_network_fallback(local_kit, args, env):
    result = local_kit.run(*args, **env)
    assert result.returncode and not local_kit.pin.exists()
    assert not any({"build", "pull", "push", "demo-python.command"}.intersection(call) for call in result.calls)
    if "LOAD_FAILED" not in env:
        assert not any("load" in call for call in result.calls)


@pytest.mark.parametrize("asset", ["offline/test-1-py3-none-any.whl", "offline/python-arm64.tar"])
def test_offline_asset_mismatch_even_if_external_manifest_changed(local_kit, asset):
    (local_kit.root / asset).write_bytes(b"unapproved")
    manifest = json.loads(local_kit.manifest.read_text())
    manifest[asset] = hashlib.sha256(b"unapproved").hexdigest()
    local_kit.manifest.write_text(json.dumps(manifest))
    failed = local_kit.run()
    assert failed.returncode and "승인본" in failed.stderr and not failed.calls
