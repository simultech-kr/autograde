"""Create a reproducible, source-independent institutional Python classroom kit.

Build from a reviewed Git checkout. The archive never contains a customer profile,
a deployment directory, a Docker image, a private key, or local student state.
"""
from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import json
import os
from pathlib import Path
import posixpath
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
from installation_profile import validate_profile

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
          "isolated-instructor-authoring", "institution-operations", "python-batch-guidance", "google-classroom")
# Historical archive verifiers still use GUIDES as an exact inventory.
RUBRIC_GUIDE = "rubric-workflow.md"
CURRENT_GUIDES = (*GUIDES, "rubric-workflow")
# The standalone Mac rehearsal and development guides are not installed.
# Point instructors at the equivalent local steps in the unpacked edition.
BATCH_GUIDE = "python-batch-guidance.md"
BATCH_LINKS = {
    "python-feedback-rehearsal.md": ("기관 시험 분반에서 자전거 대여료 실습하기",
                                     "../../../START-HERE.md#자전거-대여료로-수업-시연하기"),
    "instructor-web-mvp.md": ("교수자 웹 과제 등록과 검증", "isolated-instructor-authoring.md"),
    "python-first-class.md": ("분반과 모의 학생 준비", "../../../START-HERE.md#분반과-모의-학생-준비"),
}
# New kits include both individual and case-based feedback. The installer
# also reads historical snapshots, so keep this requirement in the builder.
KIT_FILES = (deploy.REQUIRED_RELEASE_FILES | deploy.UPGRADE_FILES | deploy.TERM_FILES | {deploy.CAFE_BANK}
             | {deploy.INSTALLATION_PROFILE} | deploy.RUBRIC_FILES | deploy.STUDENT_RECORD_FILES | deploy.STUDENT_IDE_FILES
             | deploy.WEB_VENDOR_FILES | deploy.GRADING_SLOT_FILES
             | deploy.IDE_RESTORE_FILES | deploy.RUBRIC_RESTORE_FILES | {deploy.IDE_BACKUP_HEALTH, deploy.PUBLICATION_BACKUP_HEALTH}
             | {"web/src/app/error.tsx", "web/src/app/not-found.tsx", "web/src/features/student/publicOutput.ts",
                "web/src/components/PortalRecovery.tsx", "web/src/components/portalRecovery.module.css",
                "web/src/features/CourseNotice.tsx", "web/src/features/courseNotice.module.css"}
             | deploy.TERM_IMPORT_FILES | deploy.PRACTICE_DRAFT_FILES
             | deploy.WEB_SUBMISSION_FILES | deploy.BROWSER_PRACTICE_FILES | deploy.GUIDANCE_FILES | deploy.REPORT_FILES
             | deploy.SUBMISSION_FEEDBACK_FILES | deploy.BATCH_GUIDANCE_FILES | deploy.FOLLOWUP_FILES
             | {"src/autograde/instructor_recovery_progress.py", "src/autograde/instructor_recovery_browser.py"}
             | deploy.CLASSROOM_FOCUS_FILES | deploy.SEAT_FILES
             | deploy.FACULTY_FILES | deploy.FACULTY_STUDIO_FILES | deploy.SEMESTER_CHECK_FILES
             | deploy.FACULTY_BULK_FILES | {deploy.FACULTY_CASE_RUNNER, "src/autograde/instructor_export_cache.py",
                "src/autograde/assignment_case_review.py", "src/autograde/assignment_delivery_review.py",
                "src/autograde/assignment_admin_operations.py", "src/autograde/assignment_import_help.py",
                "src/autograde/workshops/faculty/score_notice.js",
                "src/autograde/instructor_draft_browser.py", "src/autograde/instructor_course_start.py",
                "src/autograde/instructor_course_opening.py", "src/autograde/instructor_python_readiness.py"})
# A baseline writer and a live reader are one release feature. Older snapshots
# lack both. Keep the shared, pinned installer usable with those snapshots.
REPORT_HEALTH = "src/autograde/backup_report_health.py"
REPORT_HEALTH_IMPORTS = {
    "src/autograde/deployment_backup.py": "report_stamp",
    "src/autograde/backup_health.py": "changes",
}
# Only these explicitly expected inputs may be included before their first commit.
TRIAL_FILES = KIT_FILES | deploy.SCORE_CATALOG_ASSETS | deploy.COURSE_FEATURE_MODULES | {
    REPORT_HEALTH, *REPORT_HEALTH_IMPORTS,
    "scripts/deploy/first_admin.py",
    "src/autograde/maintenance.py",
    "src/autograde/maintenance_notice.js",
    "src/autograde/maintenance_view.py",
    "web/src/app/MaintenanceProvider.tsx",
    "web/src/components/MaintenanceNotice.tsx",
    "web/src/components/maintenance.d.ts",
    "web/tests/maintenance.test.ts",
    "src/autograde/instructor_seat.js",
    "web/src/app/faculty-seat.d.ts",
    "web/src/app/useFacultySession.ts",
    "web/tests/faculty-seat.test.ts",
    "web/src/components/SkipToContent.tsx",
    "web/src/features/results/GradingStatus.tsx",
    "web/src/features/student/PendingReceipt.tsx",
    "web/tests/classroom-receipt.test.ts",
    "web/tests/navigation-shell.test.ts",
    "web/tests/portal-recovery.test.ts",
    "web/tests/practice-comparison.test.ts",
    "web/tests/practice-guidance.test.ts",
    "web/tests/publicOutput.test.ts",
    "web/tests/student-client-retry.test.ts",
    "web/tests/student-ide-connection.test.ts",
    "web/tests/student-seat-probe.test.ts",
    "web/tests/student-python-picker.test.ts",
    "src/autograde/instructor_case_batch.py",
    "src/autograde/instructor_case_table.py",
    "src/autograde/instructor_import_browser.py",
    "src/autograde/instructor_feedback.py",
    "src/autograde/instructor_results_settings.py",
    "src/autograde/instructor_account_history.py",
    "src/autograde/portal_ui_config.py",
    "src/autograde/operations_identity.py",
    "src/autograde/operations_support.py",
    "src/autograde/operations_reasons.py",
    "src/autograde/operations_history.py",
    "src/autograde/instructor_course_board.py",
    "src/autograde/instructor_course_board_browser.py",
}
LINK = re.compile(r"\[([^\]\n]+)\]\(([^()\n]+)\)")
GUIDE_BLOCK = re.compile(r"^<!-- kit:(standard|google|archive) -->\n(.*?)^<!-- kit:end -->\n", re.M | re.S)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def regular(path):
    if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Expected a regular release source: " + path.name)
    return path


# Check selected files only. A developer's unlisted files or node_modules cannot
# satisfy an import. This diagnostic complements the packaged Next.js build.
_WEB_TOKENS = re.compile(
    r"""(?P<ignore>//[^\r\n]*|/\*[\s\S]*?\*/|\s+)"""
    r"""|(?P<string>"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|\x60(?:\\.|[^\x60\\])*\x60)"""
    r"""|[A-Za-z_$][\w$]*|.""")
_WEB_EXTENSIONS = (".tsx", ".ts", ".jsx", ".js", ".mts", ".mjs", ".cts", ".cjs")


class MissingWebImport(ValueError):
    def __init__(self, importer, specifier):
        self.importer = importer
        self.specifier = re.split("[?#]", specifier, maxsplit=1)[0]
        super().__init__(f"Missing local web import in release inputs: {importer} -> {self.specifier}. "
                         "Review tracked files and the trial allowlist.")


def _web_imports(text, *, css):
    previous = before = ""
    for token in _WEB_TOKENS.finditer(text):
        if token.lastgroup == "ignore":
            continue
        word = token.group()
        if token.lastgroup == "string":
            path = word[1:-1]
            if css:
                imported = (before, previous) in (("@", "import"), ("url", "("))
            elif previous == "(" and before in ("import", "require"):
                # Ignore computed paths such as import("./locales/" + language).
                following = (t.group() for t in _WEB_TOKENS.finditer(text, token.end()) if t.lastgroup != "ignore")
                imported = next(following, None) in (")", ",")
            else:
                imported = previous in ("from", "import")
            if imported and path.startswith(("./", "../")) and "${" not in path:
                yield path
        before, previous = previous, word


def _web_targets(name, specifier):
    specifier = re.split("[?#]", specifier, maxsplit=1)[0]
    target = posixpath.normpath(posixpath.join(posixpath.dirname(name), specifier))
    yield target
    # TypeScript permits .js specifiers for TS modules. Ambient declarations
    # alone cannot supply the actual instructor_seat.js code at runtime.
    base, ext = posixpath.splitext(target)
    if ext in (".js", ".jsx", ".mjs", ".cjs"):
        for suffix in {".js": (".ts", ".tsx"), ".jsx": (".tsx",),
                       ".mjs": (".mts",), ".cjs": (".cts",)}[ext]:
            yield base + suffix
    elif not target.endswith((*_WEB_EXTENSIONS, ".css", ".json")):
        for suffix in _WEB_EXTENSIONS:
            yield target + suffix
            yield target + "/index" + suffix


def check_web_imports(root, files):
    for name in sorted(files):
        if not name.startswith("web/src/") or not name.endswith((*_WEB_EXTENSIONS, ".css")):
            continue
        content = regular(root / name).read_text(encoding="utf-8")
        for specifier in _web_imports(content, css=name.endswith(".css")):
            if not any(candidate in files for candidate in _web_targets(name, specifier)):
                raise MissingWebImport(name, specifier)


def check_report_health(root, files):
    """A stale importer must not turn a working backup into silent missing evidence."""
    def module(path, source):
        try:
            return ast.parse(source, filename=path).body
        except SyntaxError as exc:
            raise ValueError("Invalid report backup module: " + path) from exc

    connected = set()
    for path, function in REPORT_HEALTH_IMPORTS.items():
        if path not in files:
            continue
        source = (root / path).read_bytes()
        if b"backup_report_health" not in source:
            continue
        for node in module(path, source):
            if (isinstance(node, ast.ImportFrom) and node.level == 1 and node.module == "backup_report_health"
                    and any(alias.name == function for alias in node.names)):
                connected.add(path)
    if connected or REPORT_HEALTH in files:
        missing = (REPORT_HEALTH_IMPORTS.keys() - connected) | ({REPORT_HEALTH} - files.keys())
        if missing:
            raise ValueError("Incomplete report backup integration: " + ", ".join(sorted(missing)))
        helper = module(REPORT_HEALTH, (root / REPORT_HEALTH).read_bytes())
        functions = {node.name for node in helper if isinstance(node, ast.FunctionDef)}
        if not set(REPORT_HEALTH_IMPORTS.values()) <= functions:
            raise ValueError("Incomplete report backup module: " + REPORT_HEALTH)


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
    check_report_health(root, files)
    deploy.check_portal_source(root, files)
    deploy.check_score_catalog_source(root, files)
    check_web_imports(root, files)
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


def build_artifacts(source, scratch, build_tools, *, with_google=False):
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
        [uv, "export", *common, "--locked", "--extra", "server",
         *(["--extra", "google"] if with_google else []), "--no-dev",
         "--no-emit-project", "--no-header"], cwd=source, env=env)
    if not requirements.count(b"--hash=sha256:") or b"uvicorn==" not in requirements:
        raise ValueError("Missing locked server dependencies")
    if with_google and not all(re.search(rb"^" + name + rb"==", requirements, re.M)
                               for name in (b"google-auth", b"requests")):
        raise ValueError("Google runtime dependencies are missing from the locked export")
    return wheel, requirements


def _local_dependencies(node):
    """The institutional wheel has one flat Python package, with only __version__ exported."""
    if isinstance(node, ast.Import):
        yield from (alias.name for alias in node.names)
    elif isinstance(node, ast.ImportFrom):
        if node.level > 1:
            raise ValueError("Relative import outside autograde")
        base = node.module or ""
        if node.level:
            base = "autograde" + ("." + base if base else "")
        if base == "autograde":
            yield from ("autograde." + a.name for a in node.names if a.name not in {"__version__", "*"})
        else:
            yield base
    elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
        # The ASGI entry point loads its server lazily using importlib.import_module.
        fn = node.func
        if ((isinstance(fn, ast.Name) and fn.id in {"import_module", "__import__"}) or
                (isinstance(fn, ast.Attribute) and fn.attr == "import_module")):
            value = node.args[0].value
            if isinstance(value, str):
                yield value


def check_wheel_imports(wheel):
    """Check even deferred routes, without importing code or searching the developer's sys.path."""
    with zipfile.ZipFile(wheel) as archive:
        modules = {name for name in archive.namelist() if re.fullmatch(r"autograde/[a-zA-Z0-9_]+\.py", name)}
        if "autograde/__init__.py" not in modules:
            raise ValueError("Missing autograde/__init__.py in server wheel")
        missing = []
        for name in sorted(modules):
            try:
                tree = ast.parse(archive.read(name), filename=name)
            except (SyntaxError, ValueError) as exc:
                raise ValueError(f"Cannot parse server module {name}") from exc
            for node in ast.walk(tree):
                for dependency in _local_dependencies(node):
                    if dependency.startswith("autograde.") and dependency.replace(".", "/") + ".py" not in modules:
                        missing.append(f"{name}:{node.lineno} requires {dependency}")
    if missing:
        raise ValueError("Missing local server imports in wheel\n" + "\n".join(sorted(set(missing))))
    return len(modules)


def build_server(source, manifest, scratch, python_lab, *, build_tools=DEFAULT_BUILD_TOOLS, with_google=False):
    wheel, requirements = build_artifacts(source, scratch, build_tools, with_google=with_google)
    sys.path.insert(0, str(ROOT / "examples/python-workshop"))
    from build_kit import read_wheel
    read_wheel(wheel)
    check_wheel_imports(wheel)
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


def operator_guide(text, *, with_google):
    """Keep the edition and scope in START-HERE without changing the v1 receipt."""
    edition = "google" if with_google else "standard"
    sections = [block[1] for block in GUIDE_BLOCK.finditer(text)]
    if sections != ["standard", "google", "google", "archive"]:
        raise ValueError("Missing or misplaced installation guide sections")
    rendered = GUIDE_BLOCK.sub(lambda block: block[2] if block[1] == edition else "", text)
    if ("<!-- kit:" in rendered or "## 9. " in rendered
            or "## 기존 평가판 갱신과 복귀" in rendered or "upgrade-plan" in rendered
            or "기관 평가용 신규 설치" not in rendered.splitlines()[0]
            or f"source/docs/operations/{BATCH_GUIDE}" not in {m[2] for m in LINK.finditer(rendered)}
            or f"source/docs/operations/{RUBRIC_GUIDE}" not in {m[2] for m in LINK.finditer(rendered)}
            or '"instructor_rubric_web_enabled": true' not in rendered
            or "서버 제출본으로 이어서 실습" not in rendered):
        raise ValueError("Unexpected content in the installation and maintenance guide")
    return rendered


def account_guide(text):
    """Keep the operating instructions in sync without shipping source-tree setup commands."""
    start = "## 관리자 첫 로그인"
    recovery = "복구 코드까지 분실한 경우"
    tabs = "## 여러 탭에서 로그인하기"
    tests = "## 검증"
    sections = (start, recovery, tabs, tests)
    if not all(text.count(section) == 1 for section in sections):
        raise ValueError("Check the account guide sections before preparing an installer")
    a, b, c, d = (text.index(section) for section in sections)
    if not a < b < c < d:
        raise ValueError("Check the account guide section order")
    guide = ("# 교수자 계정과 담당 분반 관리\n\n"
             "서버 설치와 최초 관리자 준비는 [설치 안내](../../../START-HERE.md)를 따른다. "
             "기존 수업을 갱신했다면 관리자 계정을 다시 만들지 않는다.\n\n"
             + text[a:b] + "복구 코드까지 분실했다면 기관 담당자에게 본인 확인과 인증 앱 초기화를 요청한다. "
             "비밀번호와 인증 코드를 지원 요청에 첨부하지 않는다.\n\n" + text[c:d])
    guide = re.sub(r"^\[.*?\]\(\.\./testing/.*?\.md\).*?\n\n", "", guide, flags=re.M)
    # The offline administrator guide has no repository-only screenshots.
    guide = re.sub(r"^!\[[^\n]*?\]\(\.\./testing/assets/[^)]+\)\n\n", "", guide, flags=re.M)
    return LINK.sub(lambda m: m[1] if m[2].startswith("../testing/") else m[0], guide).rstrip() + "\n"


def rubric_guide(text):
    """Keep the shared teaching steps and use the setup and backup instructions in this kit."""
    first = "## 수업에서 처음 사용할 때"
    steps = "1. **평가 기준·루브릭 → 루브릭 등록**"
    end = "## 기존 기준을 가져올 때"
    if any(text.count(key) != 1 for key in (first, steps, end)) or not text.index(first) < text.index(steps) < text.index(end):
        raise ValueError("Check the rubric workflow before preparing an installer")
    intro = text[:text.index(first)]
    intro = re.sub(r"^개발판 · .*\n\n", "", intro, flags=re.M)
    body = text[text.index(steps):text.index(end)]
    # These two optional screenshots show the same 60 vs 50 point example as the text.
    body = re.sub(r" \[[^\]\n]+\]\(\.\./testing/[^)]+\)[^\n]*$", "", body, flags=re.M)
    return (intro + first + "\n\n"
            "담당 교과목과 분반을 확인하세요. **평가 기준·루브릭** 메뉴가 보이지 않으면 "
            "[설치 시 선택한 기능](../../../START-HERE.md#교수자-비공개-평가-선택)과 "
            "[개인 교수자 계정의 담당 분반](instructor-personal-auth.md)을 확인하세요.\n\n"
            + body + end + "\n\n"
            "**기존 루브릭 JSON 가져오기**에서 해당 분반과 과제의 `autograde.rubric.v1` 문서를 선택하세요. "
            "파일은 UTF-8로 32 KiB 이내여야 합니다. 일반 고정 입출력 과제의 검사 이름은 등록 순서대로 "
            "`case_1`, `case_2`입니다. 검사 연결이 불확실하면 작성 화면에서 등록된 검사를 직접 선택하세요.\n\n"
            "[자전거 대여료 시연으로 돌아가기](../../../START-HERE.md#자전거-대여료로-수업-시연하기)\n")


def instructions(root, kit, *, with_google=False, source_names=()):
    source = kit / "source"
    extra = {}
    # The ZIP verifier renders only the manuals, using the reviewed server
    # inventory to resolve local links without copying the entire server.
    included = {source / name for name in source_names}
    for os_name, expected in PROFILE_HASHES.items():
        dest = Path("config/deployment/institution-" + os_name + ".example.json")
        example = json.loads(regular(root / dest).read_bytes())
        if hashlib.sha256(json.dumps(example, sort_keys=True).encode()).hexdigest() != expected:
            raise ValueError("Expected an unconfigured example: " + dest.name)
        example.update(http_server="uvicorn-asgi", instructor_assignment_languages="python")
        validate_profile(dict(example, runner_image="registry.example.edu/runner@sha256:" + "1" * 64))
        deploy.write_json(source / dest, example)
    for name in CURRENT_GUIDES:
        if name == "google-classroom" and not with_google:
            continue
        rel = "docs/operations/" + name + ".md"
        extra[source / rel] = root / rel
    extra[kit / "START-HERE.md"] = root / "scripts/deploy/INSTITUTION-PYTHON.md"
    for dest, origin in extra.items():
        def link(m):
            label, href = (BATCH_LINKS.get(m[2], (m[1], m[2])) if dest.name == BATCH_GUIDE else (m[1], m[2]))
            target = href.split("#", 1)[0]
            if not target or target.startswith(("https://", "http://")):
                return m[0]
            candidate = (dest.parent / target).resolve()
            if candidate.is_relative_to(kit) and (candidate in extra or candidate in included or candidate.is_file()):
                return f"[{label}]({href})"
            # Operational manuals refer to optional developer-only rehearsals.
            # Keep the topic without shipping a broken link or the development tree.
            if dest.name in {"START-HERE.md", BATCH_GUIDE, RUBRIC_GUIDE}:
                raise ValueError("Missing getting-started link: " + target)
            return m[1] + " (개발 저장소 참고)"
        text = regular(origin).read_text(encoding="utf-8")
        if dest.name == "START-HERE.md":
            text = operator_guide(text, with_google=with_google)
        if dest.name == "instructor-personal-auth.md":
            text = account_guide(text)
        if dest.name == RUBRIC_GUIDE:
            text = rubric_guide(text)
        deploy.write_private(dest, LINK.sub(link, text))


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


def installation_guides():
    """Keep development-only links out of installed documentation and wheel metadata."""
    return {
        "README.md": """# Autograde 수업 서버

학생은 수업에 참여해 실습 과제를 받고 코드를 제출합니다. 교수자는 수업과 과제를 관리하고 제출 이력, 채점 결과와 이전 최고점을 확인합니다.

## 시작하기

- 기관 전산 담당자는 원본 설치 ZIP의 `START.html`을 엽니다. 설치와 복원에는 해당 판의 원본 ZIP과 설치 당시의 설정이 필요합니다.
- 교수자는 상단 **담당 수업**에서 분반을 고릅니다. 수업 메뉴의 **과제 관리**에서 배포하고 **제출·채점 현황**에서 학생별 결과를 확인합니다.
- 개인 교수자 계정으로 공용 PC를 이용했다면 변경 사항을 저장하고 **계정·포털 → 로그아웃**을 누릅니다. 다시 로그인해야 하는지 확인한 뒤 모든 탭을 닫습니다.
- 학생은 **내 수업**에서 수업을 열고 **실습 과제**, **학습 자료**, **내 점수**를 이용합니다.

## 운영하기

설치된 소스와 웹 파일은 설치 도구가 대조합니다. 설정 변경은 배포판 안내에 따라 진행하고 변경 전에는 복원 가능한 백업을 확보하세요.
접속에 문제가 있으면 [포털 접속 확인](web/README.md)을 읽어 주세요.
""",
        "web/README.md": """# 교수자·학생 포털 접속 확인

1. 브라우저에서 기관 포털 주소 뒤에 `/app`을 붙여 교수자 화면을 열고 `/app/student`로 학생 화면도 확인합니다.
2. 로그인 후 상단 메뉴에서 담당 수업이나 내 수업을 선택합니다. 교수자 화면이 좁으면 상단의 **수업 메뉴**를 펼칩니다.
3. 두 화면 모두 열리지 않으면 전산 담당자가 운영 도구에서 Next.js와 HTTPS 전달 상태를 확인합니다. 글자만 보이면 `/app/_next/static/`의 CSS와 JavaScript 전달도 확인합니다.
4. 점검이 끝나면 실습실 PC에서 모의 학생으로 과제 수령과 제출을 확인합니다. 공용 PC에서 사용한 계정은 로그아웃합니다.

[수업 서버 안내](../README.md)
""",
    }


def installation_readmes(source, snapshot):
    result = dict(snapshot)
    for path, text in installation_guides().items():
        if path not in snapshot or sha(regular(source / path)) != snapshot[path]:
            raise ValueError(f"Missing or changed deployment document: {path}")
        (source / path).write_bytes(text.encode("utf-8"))
        result[path] = sha(source / path)
    deploy.write_json(source / deploy.EXPORT_MANIFEST, result)
    return result


def check_selected_modules(root, manifest):
    """Fail before building when the workshop wheel check would reject a missing module.

    Do not silently ship local .py files. They need a reviewed selection or a commit.
    """
    modules = {p.relative_to(root).as_posix() for p in (root / "src/autograde").glob("*.py")}
    missing = sorted(modules.difference(manifest))
    if missing:
        raise ValueError("설치 대상에서 빠진 서버 모듈이 있습니다. 배포 대상과 시험 빌드 목록을 확인하세요. "
                         + ", ".join(missing))


def build(output, *, trial=False, python_lab=None, build_tools=DEFAULT_BUILD_TOOLS, with_google=False):
    if not output.name.endswith(".tar.gz") or output.exists() or output.is_symlink():
        raise ValueError("Specify a new .tar.gz file")
    manifest, commit, dirty = snapshot(ROOT, trial)
    check_selected_modules(ROOT, manifest)
    if with_google:
        deploy.require_google_runtime({"google_client_enabled": True}, ROOT, manifest)
    output.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as folder:
        scratch = Path(folder)
        kit = scratch / NAME
        kit.mkdir()
        source = kit / "source"
        deploy._copy_snapshot(ROOT, source, manifest)
        final = installation_readmes(source, manifest)
        # Build outside the final tree so setuptools intermediates cannot enter the delivery.
        work = scratch / "build"
        deploy.copy_source(source, work)
        build_server(work, final, scratch, browser_package(scratch, python_lab), build_tools=build_tools,
                     with_google=with_google)
        shutil.copytree(work / "release", source / "release")
        deploy.write_json(source / deploy.EXPORT_MANIFEST, final)
        if deploy.source_files(source) != final:
            raise ValueError("Release inputs changed")
        instructions(ROOT, kit, with_google=with_google)
        if snapshot(ROOT, trial) != (manifest, commit, dirty):
            raise ValueError("Working tree changed while creating the kit")
        receipt = dict(schema="autograde.python-installation.v1", source_commit=commit, modified=dirty,
                       trial=trial, production_approved=False, source_files=len(final),
                       manifest_sha256=sha(source / deploy.EXPORT_MANIFEST),
                       wheel_sha256=final[deploy._server_wheel(final)],
                       requirements_sha256=final[deploy.SERVER_REQUIREMENTS])
        if with_google:
            receipt["google_client_available"] = True
        deploy.write_json(kit / "RELEASE.json", receipt)
        file = scratch / "kit.tar.gz"
        archive(kit, file)
        file.chmod(0o600)
        os.link(file, output)
        return dict(receipt, sha256=sha(file), archive=str(output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-google", action="store_true",
                        help="Package pinned Google client dependencies. Includes no credentials and enables no plugin.")
    parser.add_argument("--trial", action="store_true", help="Build an explicitly marked local evaluation package")
    parser.add_argument("--python-lab", type=Path, help="Reviewed student ZIP (default: rebuild offline from runtime cache)")
    parser.add_argument("--build-tools", type=Path, default=DEFAULT_BUILD_TOOLS,
                        help=f"Offline directory with {SETUPTOOLS_WHEEL} (default: .cache/python-institution-build). "
                             f"Run with Python 3.12 and uv {UV_VERSION}.")
    parser.add_argument("--output", type=Path, required=True, help="New .tar.gz path")
    args = parser.parse_args()
    try:
        result = build(args.output, trial=args.trial, python_lab=args.python_lab, build_tools=args.build_tools,
                       with_google=args.with_google)
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
