"""Build a self-contained, single-commit portal source bundle for internal review.

Use Python 3.12 with -ISB and Git on macOS or Linux. Review --inspect first.
The approval digest covers both installation inputs and the scripts, example
profiles and manuals needed to reproduce both operator ZIPs. The fixed author
and timestamp identify a synthetic snapshot, not the developer's Git history.
Supply the approved Python lab and setuptools wheel separately to the clone.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import python_trial_history as history
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import python_trial_history as history

ROOT = Path(__file__).resolve().parents[1]
BUILD_FILES = {
    "scripts/build_python_institution.py", "scripts/build_bicycle_institution.py",
    "scripts/pack_portal_trial.py", "scripts/portal_installer/prepare.py",
    "scripts/portal_installer/start.html", "scripts/portal_installer/first_class.html",
    "scripts/deploy/INSTITUTION-PYTHON.md",
    "examples/python-workshop/build_kit.py",
}
_BRANCH = "refs/heads/main"
_COMMITTER = "Autograde Build Snapshot <build@autograde.invalid> 946684800 +0000"
_git, _require = history._git, history._require
# These deferred instructor routes form one feature. Keep the historical
# institution builder byte-identical and limit the exception to this review.
_COURSE_BOARD = frozenset({
    "src/autograde/instructor_trial.py",
    "src/autograde/instructor_course_board.py",
    "src/autograde/instructor_course_board_browser.py",
})

# Run the existing selection logic in a clean child process. In particular
# git status must not refresh the developer's index or call a local monitor.
_SELECTION = """
from pathlib import Path
import json, sys
sys.path.insert(0, sys.argv[1])
from scripts import build_python_institution as kit
kit.TRIAL_FILES = kit.TRIAL_FILES.union(json.loads(sys.argv[2]))
try:
    files, _, _ = kit.snapshot(Path.cwd(), trial=True)
except getattr(kit, 'MissingWebImport', ()) as exc:
    print(json.dumps([exc.importer, exc.specifier]))
    raise SystemExit(3)
print(json.dumps([files, getattr(kit, 'CURRENT_GUIDES', kit.GUIDES), sorted(kit.PROFILE_HASHES)]))
"""


def _select(root):
    env = dict(PATH=os.environ.get("PATH", os.defpath), LC_ALL="C", HOME=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1",
               GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="2",
               GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull,
               GIT_CONFIG_KEY_1="core.fsmonitor", GIT_CONFIG_VALUE_1="false",
               GIT_CEILING_DIRECTORIES=str(root.parent))
    result = subprocess.run([sys.executable, "-ISB", "-c", _SELECTION, ROOT, json.dumps(sorted(_COURSE_BOARD))],
                            cwd=root, env=env, capture_output=True, timeout=90)
    # Do not forward arbitrary child diagnostics, source text, URLs or absolute paths.
    if result.returncode == 3 and len(result.stdout) < 1024:
        try:
            importer, specifier = json.loads(result.stdout)
        except (ValueError, TypeError):
            importer = specifier = None
        if (isinstance(importer, str) and re.fullmatch(r"web/src/[\w./-]{1,240}", importer)
                and isinstance(specifier, str) and re.fullmatch(r"\.\.?/[\w./-]{1,240}", specifier)):
            raise ValueError(f"설치본에 웹 파일이 누락됐습니다. {importer} → {specifier} "
                             "경로와 Git 등록 여부, 시험판 허용 목록을 확인하세요.")
    _require(not result.returncode, "설치 입력을 읽지 못했습니다. Git 작업 폴더와 설치 필수 파일을 확인하세요.")
    selected, guides, profiles = json.loads(result.stdout)
    extras = BUILD_FILES | {f"docs/operations/{name}.md" for name in guides}
    extras |= {f"config/deployment/institution-{name}.example.json" for name in profiles}
    _require(not extras.intersection(selected), "빌드 전용 파일과 설치 파일이 중복됩니다.")
    return selected, extras


def inspect(root: Path):
    """Keep exactly the reviewed bytes in memory. Git never reads the source tree for import."""
    root = history._physical(root)
    selected, extras = _select(root)
    sources = {}
    manifest = {"installation": selected, "build": {}}
    remaining = 64 << 20
    for name in sorted(selected.keys() | extras):
        history._validate_name(name)
        _require(all(not p.startswith(".") or p in {".gitkeep", ".gitignore", ".nvmrc"}
                     for p in name.split("/")), "검토되지 않은 숨김 파일입니다.")
        raw, _ = history._read(history._physical(root / name), remaining)
        remaining -= len(raw)
        _require(not re.search(rb"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----", raw),
                 "비공개 키가 들어 있는 파일을 제외한 뒤 다시 확인하세요.")
        digest = sha256(raw).hexdigest()
        if name in extras:
            manifest["build"][name] = digest
        else:
            _require(digest == selected[name], "소스를 읽는 동안 설치 입력이 변경됐습니다.")
        sources[name] = raw
    # An older checkout has neither the new imports nor the three files.
    # Inspect the bytes already reviewed above, without importing the server.
    instructor = sources["src/autograde/instructor_web.py"]
    if _COURSE_BOARD.intersection(selected) or any(Path(name).stem.encode() in instructor for name in _COURSE_BOARD):
        missing = _COURSE_BOARD.difference(selected)
        _require(not missing, "수업 현황 설치 파일이 누락됐습니다. " + ", ".join(sorted(missing)))
    pin = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"inputs_sha256": pin, "installation_files": len(selected),
            "build_files": len(extras), "inputs": manifest}, sources


def _write_bundle(work, sources, pin):
    repo = history._init(work, bare=True)
    message = f"Portal build inputs {pin}\n".encode()
    stream = bytearray(f"commit {_BRANCH}\ncommitter {_COMMITTER}\ndata {len(message)}\n".encode())
    stream += message
    for name, data in sorted(sources.items()):
        mode = "100755" if name.endswith(".sh") else "100644"
        stream += f"M {mode} inline {name}\ndata {len(data)}\n".encode() + data + b"\n"
    _git(repo, "fast-import", "--quiet", data=bytes(stream) + b"\ndone\n")
    commit = _git(repo, "rev-parse", "--verify", "HEAD").decode().strip()
    bundle = work / "source.bundle"
    _git(repo, "bundle", "create", "--version=2", str(bundle), _BRANCH, "HEAD")
    return bundle, commit


def _check_bundle(bundle, commit, inventory):
    # Import into an empty repository and re-run selection after checkout.
    # This also catches build-only paths accidentally turning into release files.
    with TemporaryDirectory(dir=bundle.parent) as temp:
        repo = history._init(temp, bare=False)
        _git(repo, "bundle", "verify", str(bundle))
        refs = _git(repo, "bundle", "unbundle", str(bundle)).decode().splitlines()
        _require(sorted(refs) == [f"{commit} HEAD", f"{commit} {_BRANCH}"], "독립 번들의 참조가 다릅니다.")
        _git(repo, "update-ref", _BRANCH, commit)
        _require(_git(repo, "rev-list", "--all").decode().splitlines() == [commit],
                 "번들에 이전 이력이 포함됐습니다.")
        _require(not _git(repo, "fsck", "--strict", "--full", "--no-progress", "--unreachable"),
                 "번들에 불필요한 Git 개체가 포함됐습니다.")
        _git(repo, "read-tree", "HEAD")
        _git(repo, "checkout-index", "--all")
        actual, sources = inspect(repo)
        tracked = _git(repo, "ls-files", "-z").decode().split("\0")[:-1]
        _require(actual == inventory and tracked == sorted(sources), "복원한 빌드 입력이 다릅니다.")


def create(root: Path, output: Path, expected_inputs_sha256: str):
    """Publish only a checked, fresh bundle and leave existing destinations intact."""
    _require(re.fullmatch(r"[0-9a-f]{64}", expected_inputs_sha256), "검토한 입력 목록의 SHA-256을 지정하세요.")
    output = history._new(output)
    _require(all(part.lower() != ".git" for part in output.parts), "Git 관리 폴더에는 출력할 수 없습니다.")
    inventory, sources = inspect(root)
    _require(inventory["inputs_sha256"] == expected_inputs_sha256, "승인한 입력 목록과 다릅니다. 다시 검토하세요.")
    with TemporaryDirectory(dir=output.parent) as tmp:
        bundle, commit = _write_bundle(Path(tmp), sources, expected_inputs_sha256)
        _check_bundle(bundle, commit, inventory)
        _require(inspect(root)[0] == inventory, "제작 도중 빌드 입력이 변경됐습니다.")
        data, _ = history._read(bundle, 80 << 20)
        bundle.chmod(0o600)
        os.link(bundle, output)
    return {k: v for k, v in inventory.items() if k != "inputs"} | {
        "source_commit": commit, "bundle_sha256": sha256(data).hexdigest(),
        "synthetic_snapshot": True, "production_approved": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inspect", action="store_true", help="설치·빌드 입력 목록과 지문만 표시")
    mode.add_argument("--expected-inputs-sha256", help="별도로 검토한 입력 목록의 SHA-256")
    parser.add_argument("--output", type=Path, help="새 Git 번들 경로")
    args = parser.parse_args(argv)
    if args.inspect == bool(args.output):
        parser.error("검토할 때는 --inspect만, 생성할 때는 --expected-inputs-sha256과 --output을 함께 사용하세요.")
    try:
        result = inspect(ROOT)[0] if args.inspect else create(ROOT, args.output, args.expected_inputs_sha256)
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, RuntimeError, subprocess.SubprocessError):
        parser.error("입력 경로와 Git 실행 환경, 출력 폴더 권한을 확인하세요.")
    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
