#!/usr/bin/env python3
"""Institution installation and SSH deployment, without a preinstalled package.

Only explicit subcommands mutate state. DNS, certificates, OS packages, existing
installations and cloud infrastructure are never implicitly replaced.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from contextvars import ContextVar
import errno
import hashlib
import http.client
from html.parser import HTMLParser
from http.cookies import CookieError, SimpleCookie
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit
import uuid
import plistlib
import zipfile
import zlib

from deployment_config import ASGI_STOP_TIMEOUT, load_profile, render_installation, RUNTIME_DIRECTORIES
from supervisor import web_environment

SOURCE_ROOT = Path(__file__).resolve().parents[2]
MAINTENANCE_FD = ContextVar('maintenance_fd', default=None)
EXPORT_MANIFEST = '.autograde-source-manifest.json'
SERVER_REQUIREMENTS = 'release/server-requirements.txt'
PYTHON_LAB = 'release/Autograde-Python-Lab.zip'
PYTHON_LAB_SHA256 = 'cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6'
FACULTY_DRAFT = 'src/autograde/workshops/faculty/author_draft.js'
FACULTY_FILES = frozenset({
    'src/autograde/python_faculty.py',
    'src/autograde/workshops/faculty/editor.html',
    'src/autograde/workshops/faculty/author_assessment.js',
    'src/autograde/workshops/faculty/author_archive.js',
    'src/autograde/workshops/faculty/author_read.js',
    FACULTY_DRAFT,
})
FACULTY_STUDIO_FILES = frozenset({
    'src/autograde/python_faculty_studio.py',
    'src/autograde/workshops/faculty/faculty_studio.css',
    'src/autograde/workshops/faculty/faculty_studio.js',
    'src/autograde/workshops/faculty/faculty_studio.html',
    'src/autograde/workshops/faculty/faculty_student_export.js',
    'src/autograde/workshops/faculty/studio_runner.js',
    'src/autograde/workshops/faculty/studio_notices.json',
})
PRACTICE_FILES = frozenset({
    'src/autograde/python_lab_browser.py', 'src/autograde/python_lab_export.py',
    'src/autograde/python_lab_sharing.py', 'web/src/features/student/PracticeDownload.tsx',
})
WEB_SUBMISSION_FILES = frozenset({
    'src/autograde/python_web_submission.py', 'src/autograde/python_web_policy.py',
    'web/src/features/student/PythonSubmission.tsx', 'web/src/features/student/webSubmission.ts',
})
BROWSER_PRACTICE_FILES = frozenset({
    'web/src/features/student/PracticeLaunch.tsx', 'web/src/features/student/PracticeEditor.tsx',
    'web/src/features/student/practiceEditor.module.css', 'web/src/features/student/practicePackage.ts',
    'web/src/features/student/pythonRunner.ts', 'web/src/app/python-lab/frame/route.ts',
})
# The deadline component and instructor check links first ship together in
# R10.46. Keep older, complete browser practice installations readable.
SUBMISSION_DEADLINE = 'web/src/features/student/SubmissionDeadline.tsx'
_GUIDANCE_MARKERS = {
    'web/src/features/student/PracticeEditor.tsx': b'SubmissionDeadline',
    'web/src/features/student/PracticeLaunch.tsx': b'SubmissionDeadline',
    'web/src/features/student/PythonSubmission.tsx': b'SubmissionDeadline',
    'src/autograde/instructor_browser.py': b'data-check-add',
    'src/autograde/instructor_check_feedback.py': b'data-check-add',
}
GUIDANCE_FILES = frozenset(_GUIDANCE_MARKERS) | {
    SUBMISSION_DEADLINE, 'web/src/features/student/StudentPortal.tsx', 'web/src/features/student/student.module.css',
}
# Report-free snapshots predate the new tables. A report release must carry
# its edit and export paths together with the course erasure and grade readers.
REPORT_MODULES = frozenset({
    'src/autograde/lab_reports.py', 'src/autograde/report_git.py', 'src/autograde/instructor_reports.py',
})
REPORT_ASSETS = REPORT_MODULES | {
    'web/src/features/student/LabReport.tsx', 'web/src/features/student/report.ts',
    'web/src/features/student/report.module.css',
}
_REPORT_MARKERS = {
    'src/autograde/course_admin.py': b'lab_reports',
    'src/autograde/course_privacy_archive.py': b'lab_report_revisions',
    'src/autograde/instructor_web.py': b'instructor_reports',
    'src/autograde/instructor_navigation.py': b'can_manage_reports',
    'src/autograde/instructor_portal.py': b'can_manage_reports',
    'src/autograde/student_portal_api.py': b'lab_reports',
    'src/autograde/platform_http.py': b'/assignments/[A-Za-z0-9_-]{1,256}/report',
    'web/src/features/student/StudentPortal.tsx': b'LabReport',
    'web/src/features/student/StudentScores.tsx': b'reportAction',
    'web/src/lib/contracts/instructor.ts': b'"reports"',
    'web/src/features/student/client.ts': rb'\/report$',
    'web/src/features/student/model.ts': b'report_enabled',
}
REPORT_FILES = REPORT_ASSETS | frozenset(_REPORT_MARKERS) | {
    'src/autograde/platform_state.py', 'src/autograde/student_portal_data.py',
    'src/autograde/instructor_web_api.py', 'src/autograde/instructor_design.py',
    'web/src/components/InstructorUI.tsx', 'web/src/features/navigation.ts',
    'src/autograde/student_portal.py', 'src/autograde/student_attempt_view.py', 'src/autograde/published_grade.py',
    'web/src/features/student/PracticeEditor.tsx', 'web/src/features/student/student.module.css',
}
TERM_FILES = frozenset({
    'src/autograde/instructor_semester_picker.py', 'src/autograde/python_semester.py',
    'src/autograde/workshops/python_semester.json',
})
TERM_IMPORT_MODULES = frozenset({
    'src/autograde/python_term_archive.py', 'src/autograde/python_term_import.py',
    'src/autograde/instructor_term_import.py', 'src/autograde/instructor_term_import_browser.py',
})
# Older releases contain the original upload and draft handlers. Only require
# this group for term-import releases, but check all the handlers against pip's
# actual wheel, including the browser script used to generate the CSP hash.
TERM_IMPORT_FILES = TERM_IMPORT_MODULES | {
    'src/autograde/instructor_web.py', 'src/autograde/platform_http.py', 'src/autograde/instructor_upload.py',
    'src/autograde/instructor_navigation.py', 'src/autograde/assignment_admin.py', 'src/autograde/student_materials.py',
    'src/autograde/instructor_browser.py', 'src/autograde/instructor_page.py', 'src/autograde/course_labels.py',
    'src/autograde/platform_auth.py', 'src/autograde/platform_service.py', 'src/autograde/platform_state.py',
}
_TERM_IMPORT_MARKERS = {
    'src/autograde/instructor_web.py': b'instructor_term_import',
    'src/autograde/platform_http.py': b'assignments/import-term',
    'src/autograde/instructor_upload.py': b'allow_term_import',
    'src/autograde/instructor_navigation.py': b'assignments/import-term',
    'src/autograde/assignment_admin.py': b'def _draft_slots(',
    'config/nginx-autograde-portal.conf.example': b'assignments/import-term',
}
SEMESTER_CHECK_ASSETS = frozenset({
    'src/autograde/semester_check.py',
    'src/autograde/workshops/semester/check.html',
    'src/autograde/workshops/semester/check.css',
    'src/autograde/workshops/semester/check.js',
    'src/autograde/workshops/semester/worker.js',
    'src/autograde/workshops/semester/zip.js',
    'src/autograde/workshops/semester/reconcile.js',
})
SEMESTER_CHECK_FILES = SEMESTER_CHECK_ASSETS | {
    'src/autograde/instructor_submission_downloads.py',
    'src/autograde/instructor_semester_web.py',
    'src/autograde/platform_http.py',
}
_CHECK_MARKERS = {
    'src/autograde/instructor_semester_web.py': (b'semester_check', b'/check.html'),
    'src/autograde/instructor_submission_downloads.py': (b'autograde.semester-files.v1',),
    'src/autograde/platform_http.py': (rb'submissions\.zip|check\.html',),
    'pyproject.toml': (b'workshops/semester/',),
}
TERM_CHECK = """\
from autograde import instructor_semester_picker as picker, python_semester as semester

if not callable(picker.picker) or not callable(picker.create) or len(semester.STEPS) != 10:
    raise SystemExit("Python 학기 실습 10개와 등록 화면을 확인하세요.")
for index, name in enumerate(semester.STEPS, 1):
    lab = semester.public_lab(name)
    if (not name.startswith(f"{index:02d}-") or not lab["title"] or not lab["starter"]
            or len(lab["cases"]) != 2 or any(set(case) != {"name", "input", "output"} for case in lab["cases"])):
        raise SystemExit("Python 학기 실습 공개 예제를 확인하세요.")
"""
SERVER_WHEEL = re.compile(r'release/school_autograde-[0-9][0-9A-Za-z.+!_]*-py3-none-any\.whl')
UPGRADE_FILES = frozenset({'scripts/deploy/' + name for name in (
    'upgrade_release.py', 'upgrade_compatibility.py', 'upgrade_backup.py')})
BOOTSTRAP_FILES = frozenset(Path(name).name for name in UPGRADE_FILES) | frozenset({'deploy.py', 'deployment_config.py', 'supervisor.py',
                            'ubuntu.sh', 'macos.sh', 'windows.ps1', 'README.md', 'check_nginx_config.py'})
# Validate the exported file list, not the working tree. In particular, an
# untracked lesson may work locally yet disappear from a release or SSH upload.
REQUIRED_RELEASE_FILES = PRACTICE_FILES | frozenset({
    'pyproject.toml', 'README.md', 'web/package.json', 'web/package-lock.json',
    # The production build also compiles the preview route. It imports only
    # synthetic data from this fixture, and shares CSS tokens with Python.
    'web/next.config.ts', 'web/tsconfig.json', 'web/src/proxy.ts', 'web/tests/fixtures.ts',
    'web/src/app/healthz/route.ts', 'web/src/app/page.tsx', 'web/src/app/student/page.tsx',
    'web/src/features/results/CaseInsights.tsx', 'web/src/features/results/caseInsights.module.css',
    'config/nginx-autograde-portal.conf.example', 'config/nginx-autograde-next.locations.conf.example',
    'scripts/deploy/deploy.py', 'scripts/deploy/deployment_config.py', 'scripts/deploy/supervisor.py',
    'scripts/deploy/ubuntu.sh', 'scripts/configure_portal_ui.py',
    'src/autograde/pilot_portal_cli.py', 'src/autograde/web_tokens.css',
    'src/autograde/assignment_admin_grader.py', 'src/autograde/fixed_stdio_grader.py',
    'src/autograde/fixed_stdio_container_driver.py', 'src/autograde/instructor_case_insights.py',
    'src/autograde/python_workshop.py', 'src/autograde/backup_integrity.py',
    'src/autograde/operations_python.py', 'src/autograde/instructor_student_preview.py',
    'src/autograde/operations_public.py', 'src/autograde/instructor_teaching.py',
    'src/autograde/instructor_assignment_handoff.py',
    'src/autograde/closure_history.py', 'src/autograde/restore_identity.py', 'src/autograde/restore_students.py',
    'src/autograde/restore_seats.py',
    'src/autograde/grading_recovery.py', 'src/autograde/instructor_grading_recovery.py',
    'src/autograde/assignment_languages.py', 'src/autograde/platform_asgi.py', 'src/autograde/asgi_server.py',
    'src/autograde/request_lifetime.py',
    'src/autograde/workshops/python_bicycle/starter/README.md',
    'src/autograde/workshops/python_bicycle/starter/main.py',
    'src/autograde/workshops/python_bicycle/instructor/solution.py',
    'src/autograde/workshops/python_bicycle/instructor/negative.py',
    'src/autograde/workshops/python_bicycle/instructor/partial.py',
    'src/autograde/workshops/python_bicycle/instructor/tests.json',
    'src/autograde/workshops/python_lessons.json',
})
WORKSHOP_CHECK = """\
from autograde.operations_public import check_public
from autograde.operations_python import check_configured_python
from autograde.deployment_backup import rehearse_restore
from autograde.closure_history import issue_history
from autograde.restore_identity import check_identities
from autograde.restore_students import check_students
import autograde.restore_seats
from autograde.grading_recovery import retry_interrupted
from autograde.instructor_grading_recovery import review_panel
from autograde.instructor_case_insights import render_case_insights
from autograde.instructor_teaching import render_lesson
from autograde.instructor_assignment_handoff import student_handoff
from autograde.instructor_student_preview import student_preview
from autograde.python_workshop import build_workshop, workshop_catalog
from autograde.assignment_admin import _grading_bundle, _zip_files

for item in workshop_catalog():
    lesson = build_workshop(item["preset"])
    _zip_files(lesson["starter"], "python")
    _grading_bundle(lesson["grading"], "python")
"""
PORTAL_CHECK = """\
import sys
from autograde.pilot_config import load_pilot_config
from autograde.pilot_portal_cli import _validate_mode

values = load_pilot_config(sys.argv[1]).values
if values["http_server"] != sys.argv[2]:
    raise SystemExit("http_server mismatch between deployment.json and pilot.csv")
_validate_mode(values, isolated=True)
"""
# The system Python that launches deploy.py need not have the server installed.
# Only the release's isolated interpreter handles the backup and its databases.
RESTORE_INSTALLATION = """\
import json, sys
from autograde.backup_integrity import SnapshotCheckError
from autograde.deployment_backup import restore_snapshot
try:
    result = restore_snapshot(**json.loads(sys.argv[1]))
except SnapshotCheckError as exc:
    print(json.dumps({'ok': False, 'code': exc.code, 'message': str(exc)}))
except Exception:
    print(json.dumps({'ok': False, 'code': 'restore_failed',
                      'message': '백업 파일, 원래의 절대 설치 경로와 설정 및 최신 대조 자료를 확인하세요.'}))
else:
    print(json.dumps({'ok': True, 'result': result}))
"""


def execute(argv, *, cwd=None, capture=False, timeout=900, env=None):
    guard = MAINTENANCE_FD.get()
    result = subprocess.run([str(v) for v in argv], cwd=cwd, env=env,
                            capture_output=capture, text=capture, timeout=timeout,
                            **({'pass_fds': (guard,)} if guard is not None else {}))
    if result.returncode:
        if (capture and Path(str(argv[0])).name == 'node' and result.stderr
                and 'libatomic.so.1' in result.stderr):
            raise RuntimeError('Node.js 실행에 필요한 libatomic.so.1을 찾을 수 없습니다. '
                               'Ubuntu에서는 libatomic1 패키지를 설치하고 node --version을 확인하세요.')
        raise RuntimeError(f'{Path(str(argv[0])).name} failed (exit {result.returncode}); check its output.')
    return result.stdout.strip() if capture else None


def write_private(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise ValueError('refusing a symbolic link output')
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with open(temporary, 'x', encoding='utf-8', opener=lambda p, f: os.open(p, f, 0o600)) as out:
            out.write(text)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path, data):
    write_private(path, json.dumps(data, indent=2, ensure_ascii=False) + '\n')


def _source_name(name):
    parts = Path(name).parts
    if not parts or Path(name).is_absolute() or '..' in parts or '\\' in name or Path(name).as_posix() != name:
        return False
    if any(p in {'node_modules', '.next', '__pycache__', '.git', '.venv'} for p in parts):
        return False
    if any(p.startswith('.env') or p.endswith(('.local', '.pem', '.key', '.sqlite3', '.db')) for p in parts):
        return False
    if any(p.lower() in {'roster.csv', 'student_roster.csv', 'credentials.json', '.npmrc', '.pypirc'} for p in parts):
        return False
    if name.startswith('scripts/deploy/') and (len(parts) != 3 or parts[-1] not in BOOTSTRAP_FILES):
        return False
    return (name in {'pyproject.toml', 'README.md', 'uv.lock', 'LICENSE', 'NOTICE', 'scripts/configure_portal_ui.py'}
            or name.startswith(('src/', 'web/', 'scripts/deploy/'))
            or name in {'config/nginx-autograde-portal.conf.example', 'config/nginx-autograde-next.locations.conf.example'})


def _server_wheel(manifest):
    wheels = [name for name in manifest if SERVER_WHEEL.fullmatch(name)]
    if not wheels and SERVER_REQUIREMENTS not in manifest:
        return None
    if len(wheels) != 1 or SERVER_REQUIREMENTS not in manifest or 'uv.lock' not in manifest:
        raise ValueError('incomplete packaged release: require one school_autograde wheel, locked requirements and uv.lock')
    return wheels[0]


CAFE_BANK = 'src/autograde/workshops/python_cafe.json'


def _check_term_wheel(source, wheel, selected, *, faculty_files=FACULTY_FILES):
    # Independent hashes for the source tree and the wheel do not establish
    # that both carry the same six additional lessons and four base lessons.
    required = TERM_FILES | {'src/autograde/workshops/python_lessons.json', 'src/autograde/instructor_web.py'}
    if CAFE_BANK in selected:
        required |= {CAFE_BANK, 'src/autograde/python_workshop.py'}
    if TERM_IMPORT_MODULES.intersection(selected):
        required |= TERM_IMPORT_FILES
    if SUBMISSION_DEADLINE in selected:
        required |= {name for name in GUIDANCE_FILES if name.startswith('src/')}
    if REPORT_MODULES.intersection(selected):
        required |= {name for name in REPORT_FILES if name.startswith('src/')}
    if FACULTY_FILES.intersection(selected):
        required |= faculty_files
    if FACULTY_STUDIO_FILES.intersection(selected):
        required |= FACULTY_STUDIO_FILES
    if SEMESTER_CHECK_ASSETS.intersection(selected):
        required |= SEMESTER_CHECK_FILES
    if WEB_SUBMISSION_FILES.intersection(selected):
        required |= {name for name in WEB_SUBMISSION_FILES if name.startswith('src/')}
        required |= {'src/autograde/student_portal_api.py'}
    try:
        with zipfile.ZipFile(source / wheel) as archive:
            names = archive.namelist()
            if CAFE_BANK not in selected and CAFE_BANK.removeprefix('src/') in names:
                raise ValueError('Python semester wheel contains an unlisted cafe workshop bank')
            if any(path.removeprefix('src/') in names for path in TERM_IMPORT_MODULES.difference(selected)):
                raise ValueError('Python semester wheel contains an unlisted term import module')
            if any(path.removeprefix('src/') in names for path in FACULTY_STUDIO_FILES.difference(selected)):
                raise ValueError('Python semester wheel contains an unlisted faculty studio file')
            if any(path.removeprefix('src/') in names for path in SEMESTER_CHECK_ASSETS.difference(selected)):
                raise ValueError('Python semester wheel contains an unlisted results checker file')
            if any(path.removeprefix('src/') in names for path in REPORT_MODULES.difference(selected)):
                raise ValueError('Python semester wheel contains an unlisted lab report module')
            for path in sorted(required):
                member = path.removeprefix('src/')
                if (names.count(member) != 1 or archive.getinfo(member).file_size != (source / path).stat().st_size
                        or hashlib.sha256(archive.read(member)).hexdigest() != selected[path]):
                    raise ValueError(f'Python semester wheel differs from the release source: {member}')
    except (zipfile.BadZipFile, RuntimeError, zlib.error, EOFError) as exc:
        raise ValueError('invalid Python semester wheel') from exc


def _manifest_object(pairs):
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError('duplicate path in source export manifest')
    return dict(pairs)


# Only verified installed/rollback copies may omit later modules. Never
# relax checks on an incoming source export.
_R1035_INSTALLED_MANIFEST = '25b4cfb7046fcd2724bc59e1aabed7d1cef05f6d4b70bde1f8bb27909c77cb6d'
_R5_INSTALLED_MANIFEST = '2b4f6848b56d7911e2bccce2f607d52494d3d6e1182d5e89aeadba91b3293ce0'
_PRE_TLS_MANIFESTS = frozenset({
    '3f9c4a79ea28639d4ab0cc3f699f315a8308d0f7185160f2c6368eabc447667d',  # R8.1
    'e3500096a5cf57f88e3ffef6469e40ae2c954c4f0330bdb7985bb47a030c7e2e',  # R8.2
})
_PRE_TEACHING_MANIFESTS = frozenset({
    '4d5c1691a6bde35a88cb212f0a9e8efb1eed560c11c888283e6f803439db0768',  # R8.3
    '19ae6429e44cc528ccb6dbe29222c5db9cb5ae9a0d0cb3b4393b15c1729e9132',  # R8.4
    'bf87ab26514ec2c3c9edae20c5e6dfcd50fecbb0f77ec4312064c7c3f9f6de2b',  # R8.5
})
_PRE_HANDOFF_MANIFEST = '251eab75618375d3087f890943d789383f7affd661611869c0a3c20695111cc8'  # R8.6
_PRE_BANK_MANIFESTS = frozenset({
    '9ea6e223b9195ed8b991f4509a7bfc09c4706b5739eb6a61ecf8a354c0996d53',  # R8.9
    '3349d0dadcf3e10e5124ab399f5d886dde3e1baef1325d53fac15cf426272cc3',  # R9.0
    '06a680f2d7ff851ef1dae7890407e4876d5a46522a9671aa9f5e403116f1b605',  # R9.0 teaching
    '1a8b233c4e1c179778e494e45966447b6e0364d53633905064aa33585736b667',  # R9.1
    '6d834bf3686f8819ec64f9803b547ba4f96a1bd398f42008ca935e2e5aa48a9d',  # R9.2
})


_PRE_PRACTICE_MANIFESTS = frozenset({
    '290f677ac85c648a1bbb6494d46d2c566d6eaa61c827a0e1f1399ccbf6c72c20',  # R9.3
    '382054957ca86febcb86897a2ccc2b629cb7be47c0bd6e999134ef12fbd5e3a6',  # R9.5
    '353e85def39ae8d5a0c9873bd05e4480727dda0f4bfc013970e29e742bf8e8a6',  # R9.6
    '0165afa3916e9e2e38527025e23d5457dcb78729e354ba8985a08b04b7b11a97',  # R9.8
})


def source_files(source, *, installed_snapshot=False):
    source = Path(source).resolve(strict=True)
    manifest = source / EXPORT_MANIFEST
    if manifest.is_symlink():
        raise ValueError('source export manifest must not be a symbolic link')
    if manifest.is_file():
        expected = json.loads(manifest.read_text(encoding='utf-8'), object_pairs_hook=_manifest_object)
        if not isinstance(expected, dict):
            raise ValueError('invalid source export manifest')
        names = list(expected)
    else:
        expected = None
        names = execute(['git', '-C', source, 'ls-files', '--cached', '-z'], capture=True).split('\0')
        # New deployment code can be tested before its first commit; no other
        # untracked source/config/data is swept into a release.
        names += ['scripts/deploy/' + name for name in BOOTSTRAP_FILES
                  if (source / 'scripts/deploy' / name).is_file()]
    selected = {}
    checker = False
    guidance = False
    reports = False
    cafe = False
    term_import = False
    for name in sorted(set(names)):
        packaged = expected is not None and (name in (SERVER_REQUIREMENTS, PYTHON_LAB) or SERVER_WHEEL.fullmatch(name))
        if not packaged and not _source_name(name):
            if expected is not None:
                raise ValueError('invalid source export manifest')
            continue
        path = source / name
        if path.is_symlink() or any(p.is_symlink() for p in path.parents if p != source.parent):
            raise ValueError('source releases must not contain symbolic links')
        if not path.is_file():
            raise ValueError(f'missing tracked source: {name}')
        if name == PYTHON_LAB and (expected[name] != PYTHON_LAB_SHA256 or path.stat().st_size > 8 * 1024 * 1024):
            raise ValueError('unverified Python lab package')
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if name in _CHECK_MARKERS and any(marker in data for marker in _CHECK_MARKERS[name]):
            checker = True
        if name in _TERM_IMPORT_MARKERS and _TERM_IMPORT_MARKERS[name] in data:
            term_import = True
        if name in _GUIDANCE_MARKERS and _GUIDANCE_MARKERS[name] in data:
            guidance = True
        if name in _REPORT_MARKERS and _REPORT_MARKERS[name] in data:
            reports = True
        if name in ('src/autograde/python_workshop.py', 'pyproject.toml') and b'python_cafe.json' in data:
            cafe = True
        del data
        if expected is not None and expected[name] != digest:
            raise ValueError('source export checksum mismatch')
        selected[name] = digest
    if cafe and CAFE_BANK not in selected:
        raise ValueError(f'release source is incomplete: {CAFE_BANK}')
    wheel = _server_wheel(selected)
    if not wheel and PYTHON_LAB in selected:
        raise ValueError('incomplete packaged release: missing server wheel')
    missing = REQUIRED_RELEASE_FILES.difference(selected)
    web = 'src/autograde/instructor_web.py'
    routes = (source / web).read_bytes() if web in selected else b''
    # The three server modules predate the checker. Require both sides of the
    # export contract when a route, inventory, package declaration or asset
    # identifies a checker release, even if the manifest omitted its assets.
    if checker or SEMESTER_CHECK_ASSETS.intersection(selected) or any(
            os.path.lexists(source / name) for name in SEMESTER_CHECK_ASSETS):
        missing |= SEMESTER_CHECK_FILES.difference(selected)
        checker = True
    if term_import or any(os.path.lexists(source / name) for name in TERM_IMPORT_MODULES):
        missing |= TERM_IMPORT_FILES.difference(selected)
        term_import = True
    if reports or any(os.path.lexists(source / name) for name in REPORT_ASSETS):
        missing |= REPORT_FILES.difference(selected)
        reports = True
    semester = reports or term_import or checker or bool(TERM_FILES.intersection(selected)) or b'instructor_semester_picker' in routes
    if semester:
        missing = missing | (TERM_FILES | {web}).difference(selected)
    if WEB_SUBMISSION_FILES.intersection(selected) or b'python_web_policy' in routes:
        missing = missing | (WEB_SUBMISSION_FILES | {web, 'src/autograde/student_portal_api.py'}).difference(selected)
    # Older servers ship the original editor alone. A partial Studio export
    # must not silently downgrade to that profile, even if its list was pruned.
    studio = (bool(FACULTY_STUDIO_FILES.intersection(selected)) or b'python_faculty_studio' in routes
              or any(os.path.lexists(source / name) for name in FACULTY_STUDIO_FILES))
    if studio:
        missing |= FACULTY_STUDIO_FILES.difference(selected)
    if studio or FACULTY_FILES.intersection(selected) or b'python_faculty' in routes:
        missing = missing | (FACULTY_FILES | TERM_FILES | {web}).difference(selected)
    panel = 'web/src/features/student/PythonSubmission.tsx'
    if guidance or SUBMISSION_DEADLINE in selected or os.path.lexists(source / SUBMISSION_DEADLINE):
        missing |= GUIDANCE_FILES.difference(selected)
    if (BROWSER_PRACTICE_FILES.intersection(selected)
            or panel in selected and b'PracticeLaunch' in (source / panel).read_bytes()):
        missing = missing | (BROWSER_PRACTICE_FILES | WEB_SUBMISSION_FILES | {'web/src/proxy.ts'}).difference(selected)
    if wheel and PYTHON_LAB not in selected:
        missing = missing | {PYTHON_LAB}
    if missing and installed_snapshot and expected is not None:
        digest = hashlib.sha256(json.dumps(selected, sort_keys=True).encode()).hexdigest()
        # R10.35 ships the original four editor assets. Check every one against
        # its wheel even when planning a rollback to this exact installed copy.
        if missing == {FACULTY_DRAFT} and digest == _R1035_INSTALLED_MANIFEST and wheel and semester:
            _check_term_wheel(source, wheel, selected, faculty_files=FACULTY_FILES - {FACULTY_DRAFT})
            return selected
        prior = PRACTICE_FILES | {PYTHON_LAB}
        if prior <= missing:
            if missing == prior and digest in _PRE_PRACTICE_MANIFESTS:
                return selected
            if missing != prior:
                missing = missing - prior  # Older snapshots still require an exact digest below.
        bank = 'src/autograde/workshops/python_lessons.json'
        if missing == {bank} and digest in _PRE_BANK_MANIFESTS:
            return selected
        # All earlier pinned manifests also predate the catalog.
        missing = missing - {bank}
        if not missing:
            raise ValueError('release source is incomplete. Missing Python exercise catalog.')
        handoff = 'src/autograde/instructor_assignment_handoff.py'
        teaching = 'src/autograde/instructor_teaching.py'
        public_module = 'src/autograde/operations_public.py'
        if missing == {handoff} and digest == _PRE_HANDOFF_MANIFEST:
            return selected
        if missing == {handoff, teaching} and digest in _PRE_TEACHING_MANIFESTS:
            return selected
        if missing == {handoff, teaching, public_module} and digest in _PRE_TLS_MANIFESTS:
            return selected
        if (missing == {handoff, teaching, public_module, 'src/autograde/instructor_student_preview.py'}
                and digest == _R5_INSTALLED_MANIFEST):
            return selected
    if missing:
        raise ValueError('release source is incomplete. Include the missing files in Git or the export manifest ('
                         + ', '.join(sorted(missing)) + ').')
    if wheel and semester:
        _check_term_wheel(source, wheel, selected)
    return selected


def copy_source(source, target):
    return _copy_snapshot(source, target, source_files(source))


def _copy_snapshot(source, target, manifest):
    target.mkdir(mode=0o700)
    for name in manifest:
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(source / name, destination)
        destination.chmod(0o700 if name.endswith('.sh') else 0o600)
    write_json(target / EXPORT_MANIFEST, manifest)
    source_files(target)  # Detect source changes during copying, before executing it.
    return manifest


def check_platform(profile):
    actual = platform.system()
    if actual == 'Windows':
        raise ValueError('Use windows.ps1: the server runs inside WSL2 Ubuntu.')
    if profile['platform'] == 'macos':
        if actual != 'Darwin':
            raise ValueError('macos profile requires macOS')
    else:
        release = Path('/etc/os-release').read_text().splitlines() if actual == 'Linux' else []
        if actual != 'Linux' or not any(line in {'ID=ubuntu', 'ID="ubuntu"'} for line in release):
            raise ValueError('This profile requires Ubuntu (native, VM or WSL2).')
        if profile['platform'] == 'windows-wsl2' and 'microsoft' not in platform.release().lower():
            raise ValueError('windows-wsl2 profile requires an Ubuntu WSL2 environment')
    if os.getuid() == 0:
        raise ValueError('Use the service user for install/start; sudo is only needed for proxy-start on port 443.')


def _runner_platform(docker, runner_image):
    """Check the actual Docker server, which can differ from the CLI host."""
    aliases = {'amd64': 'amd64', 'x86_64': 'amd64', 'arm64': 'arm64', 'aarch64': 'arm64'}
    try:
        server = execute([docker, 'info', '--format', '{{.OSType}}/{{.Architecture}}'],
                         capture=True, timeout=20)
    except RuntimeError as error:
        raise RuntimeError('Docker 엔진에 연결할 수 없습니다. 설치 계정으로 docker info를 확인하세요.') from error
    system, _, cpu = server.partition('/')
    if system != 'linux':
        raise ValueError('Docker 엔진을 Linux 컨테이너 모드로 실행하세요.')
    architecture = aliases.get(cpu)
    if not architecture:
        raise ValueError('Docker 엔진의 CPU를 확인할 수 없습니다. docker info에서 x86_64 또는 aarch64인지 확인하세요.')
    try:
        details = execute([docker, 'image', 'inspect', '--format',
                           '{"digests":{{json .RepoDigests}},"os":{{json .Os}},"arch":{{json .Architecture}}}',
                           runner_image], capture=True, timeout=20)
    except RuntimeError as error:
        raise RuntimeError('승인한 채점 이미지를 찾지 못했습니다. docker image ls --digests로 '
                           '로컬 저장소 이름과 다이제스트가 runner_image와 일치하는지 확인하세요.') from error
    try:
        image = json.loads(details)
    except (ValueError, RecursionError):
        raise ValueError('채점 이미지 정보를 읽지 못했습니다. docker image inspect 결과를 확인하세요.') from None
    digest = runner_image.split('@', 1)[1]
    if (not isinstance(image, dict) or image.get('os') != 'linux'
            or not isinstance(image.get('digests'), list)
            or not any(isinstance(v, str) and v.endswith('@' + digest) for v in image['digests'])):
        raise ValueError('승인한 Linux 채점 이미지의 다이제스트와 runner_image가 일치하는지 확인하세요.')
    image_arch = image.get('arch')
    actual = aliases.get(image_arch) if isinstance(image_arch, str) else None
    if actual != architecture:
        raise ValueError(f'Docker 엔진은 linux/{architecture}이고 채점 이미지 CPU는 {actual or "확인 불가"}입니다. '
                         f'linux/{architecture}용 채점 이미지를 준비하고 runner_image를 다시 지정하세요.')
    return 'linux/' + architecture


def _probe_prerequisites(profile):
    check_platform(profile)
    if sys.version_info < (3, 10):
        raise ValueError('Python 3.10 or newer is required')
    binaries = {name: shutil.which(name) for name in ('node', 'npm', 'git', 'docker', 'nginx')}
    missing = [name for name, path in binaries.items() if path is None]
    if missing:
        raise ValueError('Install prerequisites first: ' + ', '.join(missing))
    reported_node = execute([binaries['node'], '--version'], capture=True, env=web_environment(binaries['node']))
    stable_node = re.fullmatch(r'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', reported_node)
    node_version = tuple(map(int, stable_node.groups())) if stable_node else ()
    # Keep the installer aligned with web/package.json. jsdom requires at
    # least 24.15 on the 24 branch; odd and untested future branches stay out.
    if not ((24, 15, 0) <= node_version < (25, 0, 0)
            or (26, 0, 0) <= node_version < (27, 0, 0)):
        raise ValueError('Node.js >=24.15.0 <25 or >=26.0.0 <27 (stable) is required by the locked web application')
    runner = _runner_platform(binaries['docker'], profile['runner_image'])
    return binaries, {'node_version': reported_node, 'runner_platform': runner, 'digest_verified': True}


def prerequisites(profile):
    return _probe_prerequisites(profile)[0]


def service_files(root, profile):
    supervisor = root / 'source/scripts/deploy/supervisor.py'
    py = root / '.venv/bin/python'
    asgi = profile.get('http_server') == 'uvicorn-asgi'
    # Signal the supervisor first so the portal can finish grading work before
    # the service manager kills any remaining processes in the whole cgroup.
    kill_mode = 'mixed' if asgi else 'control-group'
    timeout = ASGI_STOP_TIMEOUT if asgi else 45
    # Escaping rules differ from shell quoting. Avoid systemd specifier/env expansion.
    def unit_quote(value):
        return '"' + str(value).replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$') + '"'
    command = ' '.join(unit_quote(v) for v in (py, supervisor, '--root', root))
    unit = ('[Unit]\nDescription=Autograde portal and Next.js\nAfter=network-online.target\n'
            f'[Service]\nType=simple\nUMask=0077\nKillMode={kill_mode}\nRestart=on-failure\nRestartSec=5\nTimeoutStopSec={timeout}\n'
            'ExecStart=' + command + '\n[Install]\nWantedBy=default.target\n')
    write_private(root / 'services/autograde.service', unit)
    launch = {'Label': 'info.autograde.' + profile['installation_id'],
              'ProgramArguments': [str(py), str(supervisor), '--root', str(root)],
              'RunAtLoad': True, 'KeepAlive': {'SuccessfulExit': False},
              'WorkingDirectory': str(root),
              'EnvironmentVariables': {'PATH': os.environ.get('PATH', '/usr/bin:/bin')},
              'StandardOutPath': str(root / 'logs/supervisor.log'),
              'StandardErrorPath': str(root / 'logs/supervisor.log')}
    if asgi:
        launch['ExitTimeOut'] = ASGI_STOP_TIMEOUT
    write_private(root / 'services/autograde.plist', plistlib.dumps(launch).decode())


def check_python_runtime(root, profile):
    py = root / '.venv/bin/python'
    execute([py, '-m', 'pip', 'check'])
    execute([py, '-I', '-c', 'from cryptography.fernet import Fernet; import autograde.instructor_account_web'])
    # Verify lazy instructor imports and packaged lesson files from the
    # installed environment, without checkout or PYTHONPATH fallbacks.
    execute([py, '-I', '-c', WORKSHOP_CHECK])
    if (root / 'source/src/autograde/python_semester.py').is_file():
        execute([py, '-IB', '-c', TERM_CHECK])
    if (root / 'source/src/autograde/lab_reports.py').is_file():
        execute([py, '-IB', '-c', 'from autograde import lab_reports, report_git, instructor_reports, '
                 'published_grade, student_attempt_view'])
    teaching = root / 'source/src/autograde/instructor_teaching.py'
    if teaching.is_file() and b'def render_python_precheck(' in teaching.read_bytes():
        execute([py, '-IB', '-c', 'from autograde.instructor_teaching import render_python_precheck; '
                 'render_python_precheck()'])
    if (root / 'source' / SERVER_REQUIREMENTS).is_file():
        execute([py, '-IB', '-c',
                 'import sys; from pathlib import Path; from types import SimpleNamespace as NS; '
                 'from autograde.python_lab_browser import _template; '
                 '_template(NS(paths=NS(root=Path(sys.argv[1]))))', root / 'data'])
    execute([py, '-I', '-c', PORTAL_CHECK, root / 'pilot.csv', profile.get('http_server', 'builtin-pilot')])


def build_runtime(root, profile, wheel, binaries):
    # Both the Python entry points and Next build retain absolute paths.
    venv = root / '.venv'
    execute([sys.executable, '-m', 'venv', venv])
    py = venv / 'bin/python'
    extras = '[server]' if profile.get('http_server') == 'uvicorn-asgi' else ''
    if wheel:
        execute([py, '-m', 'pip', 'install', '--require-hashes', '--only-binary=:all:',
                 '-r', root / 'source' / SERVER_REQUIREMENTS])
        execute([py, '-m', 'pip', 'install', '--no-index', '--no-deps', '--force-reinstall', root / 'source' / wheel])
    else:
        execute([py, '-m', 'pip', 'install', str(root / 'source') + extras])
    check_python_runtime(root, profile)
    # next.config.ts and the portal type check need the locked TypeScript
    # dependencies even on hosts where NODE_ENV=production or npm omits dev.
    execute([binaries['npm'], 'ci', '--include=dev'], cwd=root / 'source/web',
            env=web_environment(binaries['node'], stage='install'))
    execute([binaries['npm'], 'run', 'build'], cwd=root / 'source/web',
            env=web_environment(binaries['node'], stage='build'))


def release_id(profile, manifest):
    return profile['installation_id'] + '-' + hashlib.sha256(
        json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]


def web_runtime_digest(root):
    """Fingerprint fixed build outputs only. Next caches can change while classes run."""
    web = root / 'source/web'
    static = web / '.next/static'
    paths = [web / name for name in ('node_modules/next/dist/bin/next', '.next/BUILD_ID',
                                     '.next/server/app/page.js', '.next/server/app/student/page.js',
                                     '.next/server/app/healthz/route.js')]
    try:
        if static.resolve(strict=True) != static or not static.is_dir():
            raise ValueError
        assets = [p for p in static.rglob('*') if p.suffix in {'.js', '.css'}]
        if {p.suffix for p in assets} != {'.js', '.css'}:
            raise ValueError
        files = {}
        for path in paths + assets:
            if (path.resolve(strict=True) != path or not path.is_file()
                    or not 0 < path.stat().st_size <= 64 * 1024 * 1024):
                raise ValueError
            raw = path.read_bytes()
            if path.name == 'BUILD_ID' and not raw.strip():
                raise ValueError
            files[path.relative_to(web).as_posix()] = hashlib.sha256(raw).hexdigest()
        return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    except (ValueError, OSError, RuntimeError) as exc:
        raise ValueError('Next.js 실행 파일 또는 빌드 결과가 누락되거나 손상되었습니다.') from exc


def _check_installed_copy(root, profile, state, manifest):
    """Check a repeat install without executing or overwriting the existing application."""
    source = root / 'source'
    venv = root / '.venv'
    try:
        if (source.resolve(strict=True) != source or not (source / EXPORT_MANIFEST).is_file()
                or state.get('release_id') != release_id(profile, manifest)
                or source_files(source, installed_snapshot=True) != manifest):
            raise ValueError('설치한 버전과 원본 파일을 확인하세요.')
        python = venv / 'bin/python'
        # The interpreter itself is normally a symlink to the system Python.
        if (python.parent.resolve(strict=True) != python.parent
                or not python.is_file() or not os.access(python, os.X_OK)):
            raise ValueError('설치한 Python 실행 파일을 확인하세요.')
        if _server_wheel(manifest):
            from upgrade_release import _verify_installed_package
            _verify_installed_package(root)
        else:
            site, = (venv / 'lib').glob('python3.*/site-packages')
            for name, expected in manifest.items():
                if name.startswith('src/autograde/'):
                    path = site / name.removeprefix('src/')
                    if (path.resolve(strict=True) != path or not path.is_file()
                            or path.stat().st_size != (source / name).stat().st_size
                            or hashlib.sha256(path.read_bytes()).hexdigest() != expected):
                        raise ValueError('설치한 Python 모듈과 원본이 다릅니다.')
        current = web_runtime_digest(root)
        # Older installers did not record a digest. Still require the core
        # launchers, routes and static files on those copies.
        if state.get('web_runtime_sha256', current) != current:
            raise ValueError('설치 시점과 Next.js 실행 파일 또는 빌드 결과가 다릅니다.')
    except (ValueError, OSError, RuntimeError) as exc:
        raise ValueError('기존 설치 파일의 무결성을 확인할 수 없습니다. 수업 데이터는 변경하지 않았습니다. '
                         '기존 백업을 보존하고 운영 담당자에게 설치 원본 대조와 복구를 요청하세요. '
                         + str(exc)) from exc


def install(profile, source):
    root = Path(profile['install_dir'])
    source = Path(source).resolve(strict=True)
    if root == source or source in root.parents or root in source.parents:
        raise ValueError('installation must be outside the source checkout')
    if len(os.fsencode(root / 'run/control.sock')) > 100:
        raise ValueError('use a shorter installation directory (control socket limit: 100 bytes)')
    if any(p.is_symlink() for p in [root, *root.parents]):
        raise ValueError('installation path cannot contain symbolic links')
    record = root / 'installation.json'
    fresh = not root.exists()
    if not fresh:
        if not record.is_file() or record.is_symlink():
            raise ValueError('refusing to reuse an existing unmanaged installation directory')
        if (root / 'deployment.json').is_symlink() or json.loads((root / 'deployment.json').read_text()) != profile:
            raise ValueError('existing deployment differs; do not overwrite an operating installation')
        state = json.loads(record.read_text())
        if os.path.lexists(root / 'run/upgrade.json'):
            raise ValueError('중단된 버전 전환이 있습니다. 새 설치본의 recover-upgrade로 먼저 복구하세요.')
        if state.get('status') == 'installed':
            manifest = source_files(source)
            if manifest != state.get('source_manifest'):
                raise ValueError('설치된 버전과 전달한 파일이 다릅니다. 기존 설치를 유지했습니다. '
                                 '새 Python 기관 설치본에서 upgrade-plan으로 호환성을 확인하세요.')
            _check_installed_copy(root, profile, state, manifest)
            return {'installation': str(root), 'status': 'already-installed', 'started': False}
        if state.get('status') not in {'preparing', 'failed'}:
            raise ValueError('unrecognized installation state')
        if (root / 'data/instructor-identities.sqlite3').exists():
            raise ValueError('existing account data requires an explicit upgrade plan, not a fresh install')
        if source_files(root / 'source') != state.get('source_manifest'):
            raise ValueError('previous installation snapshot differs from its recorded release')
    else:
        # A failed install resumes from its immutable snapshot. Do not create
        # that installation at all if the release is known to be incomplete.
        manifest = source_files(source)
    wheel = _server_wheel(manifest if fresh else state['source_manifest'])
    if wheel and (profile.get('http_server') != 'uvicorn-asgi' or profile.get('instructor_assignment_languages') != 'python'):
        raise ValueError('Python classroom kit requires uvicorn-asgi and instructor_assignment_languages=python')
    binaries = prerequisites(profile)
    if fresh:
        root.mkdir(parents=True, mode=0o700)
        write_json(root / 'deployment.json', profile)
        state = {'status': 'preparing', 'binaries': binaries}
        write_json(record, state)
        try:
            state['source_manifest'] = _copy_snapshot(source, root / 'source', manifest)
            state['release_id'] = release_id(profile, state['source_manifest'])
        except Exception:
            state['status'] = 'failed'
            write_json(record, state)
            raise
    state.update(status='preparing', binaries=binaries)
    write_json(record, state)
    try:
        for directory in (*RUNTIME_DIRECTORIES, 'data'):
            (root / directory).mkdir(parents=True, exist_ok=True, mode=0o700)
        for name, content in render_installation(profile, root / 'source', root).items():
            write_private(root / name, content)
        build_runtime(root, profile, wheel, binaries)
        state['web_runtime_sha256'] = web_runtime_digest(root)
        service_files(root, profile)
        state['status'] = 'installed'
        write_json(record, state)
    except Exception:
        state['status'] = 'failed'
        write_json(record, state)
        raise
    return {'installation': str(root), 'status': 'installed', 'started': False,
            'next_steps': ['init-admin', 'start', 'proxy-start', 'check', 'MFA enrollment', 'backup and restore drill']}


def installed(profile):
    root = Path(profile['install_dir'])
    if any(p.is_symlink() for p in [root, *root.parents]):
        raise ValueError('unsafe installation path')
    if any((root / name).is_symlink() for name in ('installation.json', 'deployment.json')):
        raise ValueError('unsafe installation metadata')
    if os.path.lexists(root / 'run/upgrade.json'):
        raise ValueError('중단된 버전 전환이 있습니다. 새 설치본의 recover-upgrade로 먼저 복구하세요.')
    state = json.loads((root / 'installation.json').read_text())
    if state.get('status') != 'installed' or json.loads((root / 'deployment.json').read_text()) != profile:
        raise ValueError('use the installed deployment.json and complete installation first')
    return root, state


@contextmanager
def _exclusive_setup(root):
    """Never initialize an administrator while restoring an existing institution."""
    import fcntl
    with (root / 'installation.json').open('rb') as metadata:
        try:
            fcntl.flock(metadata, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('다른 계정 초기화 또는 복원이 진행 중입니다.') from None
        yield


def restore_installation(profile, root, state, args):
    import fcntl
    check_platform(profile)
    if not args.archive or not re.fullmatch('[a-fA-F0-9]{64}', args.sha256 or ''):
        raise ValueError('백업 파일 --archive와 별도로 보관한 --sha256을 지정하세요.')
    if (bool(args.compare_data_root) == bool(args.closure_history)
            or (args.closure_history is None) != (args.closure_sha256 is None)
            or args.closure_history and not re.fullmatch('[a-fA-F0-9]{64}', args.closure_sha256)):
        raise ValueError('중지한 최신 --compare-data-root 또는 --closure-history와 --closure-sha256이 필요합니다.')
    for path in (args.archive, args.compare_data_root, args.closure_history):
        if path is not None and path.absolute() != path.resolve(strict=True):
            raise ValueError('백업과 대조 경로에 심볼릭 링크나 상위 경로를 사용할 수 없습니다.')
    if not state.get('release_id') or not isinstance(state['release_id'], str):
        raise ValueError('복원 대상의 설치 버전 식별자가 없습니다.')
    data, pilot, lock = root / 'data', root / 'pilot.csv', root / 'run/supervisor.lock'
    if any((root / path).is_symlink() for path in ('run', 'data', 'pilot.csv', '.venv', '.venv/bin')):
        raise ValueError('설치 경로의 심볼릭 링크를 확인하세요.')
    with _exclusive_setup(root):
        if (not data.is_dir() or any(data.iterdir()) or os.path.lexists(lock)
                or os.path.lexists(root / 'run/control.sock') or status(root)['running']):
            raise ValueError('새 서버에 같은 경로로 설치한 직후 계정 생성과 서비스 시작 전에만 복원할 수 있습니다.')
        if pilot.read_bytes() != render_installation(profile, root / 'source', root)['pilot.csv'].encode():
            raise ValueError('설치 직후 설정과 다릅니다. 새 설치본에서 복원하세요.')
        # Take the same exclusive lock used by direct, systemd and launchd starts.
        with open(lock, 'xb', opener=lambda p, flags: os.open(p, flags, 0o600)) as guard:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                options = dict(archive=args.archive, target=data, sha256=args.sha256,
                               compare_data_root=args.compare_data_root, closure_history=args.closure_history,
                               closure_sha256=args.closure_sha256, installation_release=state['release_id'])
                if args.closure_history is not None or args.confirm_access_review is not None:
                    options['confirm_access_review'] = args.confirm_access_review
                reply = json.loads(execute([root / '.venv/bin/python', '-I', '-c', RESTORE_INSTALLATION,
                                            json.dumps(options, default=str)], capture=True, timeout=7200))
                if not reply['ok']:
                    raise ValueError(reply['code'] + ' · ' + reply['message'])
                return {**reply['result'], 'started': False}
            finally:
                if lock.exists() and os.path.samestat(lock.lstat(), os.fstat(guard.fileno())):
                    lock.unlink()


def status(root):
    from supervisor import control, supervisor_busy
    try:
        return control(root, 'status')
    except (OSError, ValueError):
        # During drain the control socket closes before the last worker exits.
        # Never report the installation as idle while that writer is active.
        if supervisor_busy(root):
            return {'running': True, 'control_unavailable': True}
        return {'running': False}


class _ResponseSizeError(ValueError):
    pass


def probe(url, *, tls_context=None):
    """Anonymous, bounded single-hop GET. Do not reuse or print login cookies."""
    parsed = urlsplit(url)
    if parsed.scheme == 'https':
        if tls_context is not None and (not tls_context.check_hostname or tls_context.verify_mode != ssl.CERT_REQUIRED):
            raise ValueError('HTTPS readiness requires certificate and hostname verification')
        connection = http.client.HTTPSConnection(parsed.hostname, parsed.port, timeout=5, context=tls_context)
    elif parsed.scheme == 'http' and parsed.hostname == '127.0.0.1':
        connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
    else:
        raise ValueError('readiness requires an HTTPS or internal loopback endpoint')
    try:
        connection.request('GET', parsed.path)
        response = connection.getresponse()
        if parsed.path.startswith('/app/_next/static/'):
            limit = 2 * 1024 * 1024
        else:
            limit = 512 * 1024 if parsed.path in {'/app', '/app/student'} else 65536
        body = response.read(limit + 1)
        declared = response.headers.get('Content-Length')
        if len(body) > limit or (declared is not None and declared != str(len(body))):
            raise _ResponseSizeError('health response too large or incomplete')
        return response.status, response.headers, body
    finally:
        connection.close()


def _login_cookie(headers, name, path, same_site):
    # Even the loopback backend is configured with the public HTTPS origin.
    cookies = SimpleCookie()
    for raw in headers.get_all('Set-Cookie', []):
        cookies.load(raw)
    item = cookies.get(name)
    return bool(item and item.value and item['path'] == path and not item['domain']
                and item['secure'] and item['httponly'] and item['samesite'].lower() == same_site
                and 'no-store' in headers.get('Cache-Control', '').lower())


_ASSET_PATH = re.compile(r'/app/_next/static/(?:[A-Za-z0-9_~-][A-Za-z0-9._~-]*/)*'
                         r'[A-Za-z0-9_~-][A-Za-z0-9._~-]*\.(js|css)')
_ASSET_MEDIA = {'js': {'text/javascript', 'application/javascript'}, 'css': {'text/css'}}
_ASSET_LIMIT = 32


class _PortalAssets(HTMLParser):
    """Collect the resources used by a production shell, never inline script text."""

    def __init__(self):
        super().__init__()
        self.paths = {}
        self.required = set()
        self.error = None

    def handle_starttag(self, tag, attrs):
        if self.error or tag not in {'script', 'link', 'base'}:
            return
        attributes = dict(attrs)
        if tag == 'base' and 'href' in attributes:
            self.error = 'unexpected_base'
            return
        relation = (attributes.get('rel') or '').lower().split()
        if tag == 'script' and 'src' in attributes:
            kind, key = 'js', 'src'
            self.required.add(kind)
        elif tag == 'link' and 'stylesheet' in relation:
            kind, key = 'css', 'href'
            self.required.add(kind)
        elif tag == 'link' and 'preload' in relation and attributes.get('as') in {'style', 'script'}:
            kind, key = ('js' if attributes['as'] == 'script' else 'css'), 'href'
        else:
            return
        path = attributes.get(key) or ''
        # Never follow an origin, a query, an encoded path or parent segments
        # supplied by a page received through a misconfigured reverse proxy.
        match = _ASSET_PATH.fullmatch(path) if len(path) <= 512 else None
        if not match or match[1] != kind or len(attributes) != len(attrs):
            self.error = kind + '_invalid_path'
        elif len(self.paths) >= _ASSET_LIMIT and path not in self.paths:
            self.error = 'too_many_assets'
        else:
            self.paths[path] = kind


def _asset_error(url, kind, tls_context):
    try:
        status, headers, body = probe(url, tls_context=tls_context)
    except _ResponseSizeError:
        return kind + '_size'
    except (OSError, ValueError, http.client.HTTPException):
        return kind + '_connection'
    if status != 200:
        return f'{kind}_http_{status}'
    if headers.get_content_type() not in _ASSET_MEDIA[kind]:
        return kind + '_content_type'
    content = body.removeprefix(b'\xef\xbb\xbf').lstrip()
    if not content:
        return kind + '_empty'
    if content.startswith(b'<'):
        return kind + '_html'
    return None


def _portal_asset_error(url, body, tls_context, cache):
    page = _PortalAssets()
    try:
        page.feed(body.decode('utf-8'))
        page.close()
    except (ValueError, AssertionError):
        return 'malformed_html'
    if page.error:
        return page.error
    for kind in _ASSET_MEDIA:
        if kind not in page.required:
            return kind + '_missing'
    # Keep shared chunks local to this one check, including failures. A later
    # check must observe a repaired installation or a changed build immediately.
    origin = urlsplit(url)._replace(path='', query='', fragment='').geturl()
    for path, kind in page.paths.items():
        asset = origin + path
        if asset not in cache:
            if len(cache) >= _ASSET_LIMIT:
                return 'too_many_assets'
            cache[asset] = _asset_error(asset, kind, tls_context)
        if cache[asset]:
            return cache[asset]
    return None


def _check_endpoint(name, url, *, api_origin=None, tls_context=None, asset_cache=None, asset_errors=None):
    try:
        code, headers, body = probe(url, tls_context=tls_context)
        if code != 200:
            return False
        if name in {'instructor_portal', 'student_portal'}:
            title = '학생 포털' if name == 'student_portal' else '교수자 포털'
            if headers.get_content_type() != 'text/html' or f'<title>{title} | Autograde</title>'.encode() not in body:
                return False
            error = _portal_asset_error(url, body, tls_context, {} if asset_cache is None else asset_cache)
            if error and asset_errors is not None:
                asset_errors[name] = error
            return not error
        if name == 'instructor_login':
            return (headers.get_content_type() == 'text/html' and b'action="/instructor/login"' in body
                    and all(b'name="' + field + b'"' in body for field in (b'csrf', b'username', b'password', b'factor'))
                    and _login_cookie(headers, 'autograde_instructor_session', '/', 'strict'))
        if headers.get_content_type() != 'application/json':
            return False
        data = json.loads(body)
        if not isinstance(data, dict):
            return False
        if name == 'next':
            return (data.get('ok') is True and data.get('service') == 'autograde-instructor-web'
                    and data.get('contract_version') == '1')
        if name == 'api_route':
            return data == {'status': 'ok', 'service': 'autograde-ide-api', 'contract_version': '1'}
        if name == 'student_bootstrap':
            result = data.get('result')
            return (data.get('ok') is True and isinstance(result, dict)
                    and result.get('authenticated') is False and result.get('student') is None
                    and result.get('courses') == [] and result.get('api_base_url') == api_origin
                    and isinstance(result.get('csrf'), str) and bool(result['csrf'])
                    and _login_cookie(headers, 'autograde_member_entry', '/student', 'lax'))
        return data.get('status') == 'ready'
    except (OSError, ValueError, RecursionError, CookieError, http.client.HTTPException):
        return False


def portal_readiness(next_origin, web_origin, api_origin, *, tls_context=None, asset_errors=None):
    """Check shell routing independently from the Python student session endpoint."""
    cache = {}
    return {name: _check_endpoint(name, url, api_origin=api_origin, tls_context=tls_context,
                                  asset_cache=cache, asset_errors=asset_errors)
            for name, url in (
                ('next', next_origin + '/app/healthz'),
                ('instructor_portal', next_origin + '/app'),
                ('student_portal', next_origin + '/app/student'),
                ('student_bootstrap', web_origin + '/student/api/bootstrap'),
            )}


def readiness(profile, *, external=False, tls_context=None, asset_errors=None):
    base = {'api': 'http://127.0.0.1:18080', 'web': 'http://127.0.0.1:18081'}
    if external:
        base = {'api': profile['api_url'], 'web': profile['web_url']}
    checks = {name: _check_endpoint(name, origin + '/readyz', tls_context=tls_context)
              for name, origin in base.items()}
    # The web listener also serves /readyz. Check the /v1 route separately
    # without issuing a student credential or creating a device authorization.
    checks['api_route'] = _check_endpoint('api_route', base['api'] + '/v1/healthz', tls_context=tls_context)
    checks.update(portal_readiness(profile['web_url'] if external else 'http://127.0.0.1:18082',
                                   base['web'], profile['api_url'], tls_context=tls_context, asset_errors=asset_errors))
    checks['instructor_login'] = _check_endpoint('instructor_login', base['web'] + '/instructor/login',
                                                tls_context=tls_context)
    return checks


def _check_listener_ports(ports):
    # Match the real POSIX listeners. A closed connection left in TIME_WAIT
    # must not block an immediate restart. Never enable SO_REUSEPORT.
    reservations = []
    try:
        for port in ports:
            sock = socket.socket()
            reservations.append(sock)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(('127.0.0.1', port))
            except OSError as exc:
                if exc.errno != errno.EADDRINUSE:
                    raise
                role = {18080: 'IDE API', 18081: '웹 서버', 18082: 'Next.js'}.get(port, '내부 서비스')
                raise OSError(exc.errno, f'{role}에 필요한 127.0.0.1:{port} 포트를 이미 사용 중입니다. '
                              '같은 장비에서 다른 설치 시험이나 수업 서버가 실행 중인지 확인하세요. '
                              '실행 중인 서비스는 중지하지 않았습니다.') from None
    finally:
        for sock in reservations:
            sock.close()


def start(profile, root, state):
    check_platform(profile)
    current = status(root)
    if current.get('control_unavailable'):
        raise RuntimeError('supervisor lock held during startup or shutdown; retry after status settles')
    if current['running']:
        if current.get('http_server', 'builtin-pilot') != profile.get('http_server', 'builtin-pilot'):
            raise RuntimeError('running supervisor uses a different http_server; review status before restarting')
        return {'status': 'already-running', 'checks': readiness(profile)}
    _check_listener_ports((18080, 18081, 18082))
    execute([root / '.venv/bin/python', '-I', '-c', PORTAL_CHECK, root / 'pilot.csv',
             profile.get('http_server', 'builtin-pilot')])
    with open(root / 'logs/supervisor.log', 'ab', opener=lambda p, f: os.open(p, f, 0o600)) as log:
        child = subprocess.Popen([str(root / '.venv/bin/python'), str(root / 'source/scripts/deploy/supervisor.py'),
            '--root', str(root)], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    deadline = time.monotonic() + 60
    while child.poll() is None and time.monotonic() < deadline:
        current = status(root)
        if current['running'] and not current.get('control_unavailable'):
            checks = readiness(profile)
            if all(checks.values()):
                return {'running': True, 'checks': checks, 'https_proxy': 'run proxy-start separately'}
        time.sleep(0.5)
    # Stop only the supervisor child created here, never a stale PID file.
    if child.poll() is None:
        child.terminate()
        child.wait(timeout=ASGI_STOP_TIMEOUT if profile.get('http_server') == 'uvicorn-asgi' else 30)
    raise RuntimeError('startup failed; inspect logs/portal.log, web.log and supervisor.log')


def stop(root, *, asgi=False):
    from supervisor import control, supervisor_busy
    current = status(root)
    if not current['running']:
        return {'running': False}
    if current.get('control_unavailable'):
        raise RuntimeError('supervisor lock held but control is unavailable; recheck status before restarting')
    observed = current.get('supports_stop_report') is True
    deadline = time.monotonic() + (ASGI_STOP_TIMEOUT if observed or asgi or current.get('http_server') == 'uvicorn-asgi' else 35)
    if observed:
        try:
            reply = control(root, 'stop-report', timeout=ASGI_STOP_TIMEOUT)
        except (OSError, ValueError) as exc:
            raise RuntimeError('종료 확인 응답을 받지 못했습니다. status와 logs/portal.log를 확인하세요.') from exc
    else:
        control(root, 'stop')
    while time.monotonic() < deadline:
        if not (root / 'run/control.sock').exists() and not supervisor_busy(root):
            if observed:
                outcome = reply.get('portal_shutdown') if isinstance(reply, dict) else None
                if outcome != 'clean':
                    message = {'timeout': '포털이 종료 유예 시간을 초과했습니다.',
                               'failed': '포털 프로세스가 비정상 종료됐습니다.'}.get(
                                   outcome if isinstance(outcome, str) else '', '포털 정상 종료를 확인할 수 없습니다.')
                    raise RuntimeError(message + ' 갱신 전 logs/portal.log와 마지막 제출·채점 상태를 확인하세요.')
                return {'running': False, 'proxy': 'unchanged', 'portal_shutdown': 'clean'}
            return {'running': False, 'proxy': 'unchanged'}
        time.sleep(0.25)
    raise RuntimeError('shutdown still in progress; no unrelated processes were terminated')


def proxy_start(profile, root, state):
    for key in ('tls_certificate', 'tls_key'):
        if not Path(profile[key]).is_file():
            raise ValueError('Provision the configured HTTPS certificate and key before proxy-start')
    if Path(profile['tls_key']).stat().st_mode & 0o077:
        raise ValueError('TLS private key must not be readable by other users (use mode 0600).')
    nginx = state['binaries']['nginx']
    prefix = ['-p', str(root) + '/', '-c', str(root / 'config/nginx.conf')]
    execute([nginx, '-t', *prefix], timeout=15)
    execute([nginx, *prefix], timeout=15)
    return {'proxy': 'started', 'web_url': profile['web_url'], 'api_url': profile['api_url']}


REMOTE_EXTRACT = r'''
import json,os,pathlib,subprocess,sys,tarfile
root=pathlib.Path(sys.argv[1]);root.mkdir(mode=0o700)
total=0;seen=set()
with tarfile.open(fileobj=sys.stdin.buffer,mode='r|') as archive:
 for member in archive:
  name=pathlib.PurePosixPath(member.name)
  if name.is_absolute() or '..' in name.parts or '\\' in member.name or member.name in seen or not member.isfile(): raise ValueError('unsafe release archive')
  if member.size<0 or member.size>64*1024*1024: raise ValueError('release member too large')
  total+=member.size
  if total>512*1024*1024: raise ValueError('release too large')
  seen.add(member.name);out=root.joinpath(*name.parts);out.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
  with open(out,'xb',opener=lambda p,f:os.open(p,f,0o600)) as stream:
   payload=archive.extractfile(member)
   while True:
    block=payload.read(1024*1024)
    if not block:break
    stream.write(block)
os.chmod(root/'source/scripts/deploy/ubuntu.sh',0o700)
raise SystemExit(subprocess.call(['python3',str(root/'source/scripts/deploy/deploy.py'),'install','--profile',str(root/'deployment.json'),'--source-root',str(root/'source')]))
'''


def cloud_deploy(profile, source):
    if profile['deployment'] != 'cloud':
        raise ValueError('cloud-deploy requires a cloud profile with an SSH target')
    ssh = shutil.which('ssh')
    if not ssh:
        raise ValueError('OpenSSH client is required')
    # Strict host verification: the operator enrolls a verified host key first.
    remote_stage = '/tmp/autograde-deploy-' + uuid.uuid4().hex
    remote_command = shlex.join(['python3', '-c', REMOTE_EXTRACT, remote_stage])
    with tempfile.TemporaryDirectory(prefix='autograde-deploy-') as temporary:
        stage = Path(temporary)
        copy_source(Path(source), stage / 'source')
        write_json(stage / 'deployment.json', profile)
        archive = stage / 'release.tar'
        with tarfile.open(archive, 'w') as tar:
            for path in sorted(stage.rglob('*')):
                if path.is_file() and path != archive:
                    tar.add(path, arcname=path.relative_to(stage).as_posix(), recursive=False)
        with archive.open('rb') as stream:
            result = subprocess.run([ssh, '-o', 'StrictHostKeyChecking=yes', '-o', 'BatchMode=yes',
                                     '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3',
                                     '-p', str(profile['ssh_port']),
                                     profile['ssh_target'], remote_command], stdin=stream)
        if result.returncode:
            raise RuntimeError('SSH deployment failed; the existing installation was not replaced. Check remote prerequisite output.')
    remote_entry = str(Path(profile['install_dir']) / 'source/scripts/deploy/deploy.py')
    remote_profile = str(Path(profile['install_dir']) / 'deployment.json')
    remote_commands = [shlex.join(['python3', remote_entry, 'init-admin', '--profile', remote_profile,
                                   '--username', 'owner', '--name', '기관 관리자'])]
    for command in ('start', 'proxy-start', 'check'):
        remote_commands.append(shlex.join((['sudo'] if command == 'proxy-start' else []) +
                                         ['python3', remote_entry, command, '--profile', remote_profile]))
    return {'installed_on': profile['ssh_target'], 'started': False,
            'remote_profile': str(Path(profile['install_dir']) / 'deployment.json'),
            'next_steps': ['SSH interactively as the service user', 'init-admin', 'start', 'proxy-start', 'check', 'MFA enrollment'],
            'remote_commands': remote_commands,
            'staging_directory': remote_stage}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Autograde institution / cloud deployment')
    parser.add_argument('command', choices=['plan', 'preflight', 'install', 'upgrade-plan', 'upgrade', 'rollback-plan', 'rollback', 'recover-upgrade', 'init-admin', 'start', 'stop', 'status', 'check', 'backup', 'restore', 'cloud-deploy', 'proxy-start'])
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--source-root', type=Path, default=SOURCE_ROOT)
    parser.add_argument('--username')
    parser.add_argument('--name')
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--backup', type=Path)
    parser.add_argument('--backup-sha256')
    parser.add_argument('--sha256')
    parser.add_argument('--compare-data-root', type=Path)
    parser.add_argument('--closure-history', type=Path)
    parser.add_argument('--closure-sha256')
    parser.add_argument('--confirm-access-review', metavar='SNAPSHOT_ID',
                        help='파기 이력만 있는 경우 별도 권한 검토를 마친 백업의 복원 시험 snapshot_id')
    args = parser.parse_args(argv)
    try:
        profile = load_profile(args.profile)
        if args.command != 'restore' and args.confirm_access_review is not None:
            raise ValueError('--confirm-access-review는 restore에서만 사용하세요.')
        if args.command not in {'upgrade', 'rollback'} and (args.backup or args.backup_sha256):
            raise ValueError('--backup 및 --backup-sha256은 upgrade와 rollback에서만 사용하세요.')
        if args.command in {'upgrade-plan', 'upgrade', 'rollback-plan', 'rollback', 'recover-upgrade'}:
            from upgrade_release import switch
            result = switch(profile, args, sys.modules[__name__])
        elif args.command == 'plan':
            result = {'deployment': profile['deployment'], 'target_platform': profile['platform'],
                      'installation': profile['install_dir'], 'web_url': profile['web_url'], 'api_url': profile['api_url'],
                      'runtime': 'isolated Docker / SQLite / personal instructor MFA', 'will_change': False,
                      'http_server': profile.get('http_server', 'builtin-pilot'),
                      'prerequisites': ['Python >=3.10 with venv', 'Node.js 24 (>=24.15.0) or 26, stable, and npm', 'Git', 'Linux Docker daemon with pinned runner image',
                                        'Nginx', 'DNS and HTTPS certificate', 'non-root installation owner'],
                      'network_changes': 'none; DNS records and proxy configuration are generated only'}
        elif args.command == 'preflight':
            _, checks = _probe_prerequisites(profile)
            result = {**checks, 'target_platform': profile['platform'], 'will_change': False,
                      'grader_executed': False, 'production_ready': False}
        elif args.command == 'install':
            result = install(profile, args.source_root)
        elif args.command == 'cloud-deploy':
            result = cloud_deploy(profile, args.source_root)
        else:
            root, state = installed(profile)
            if args.command == 'init-admin':
                check_platform(profile)
                if not args.username or not args.name:
                    raise ValueError('init-admin requires --username and --name; password is prompted privately')
                prefix = [root / '.venv/bin/python', '-m', 'autograde.instructor_identity_cli', '--config', root / 'pilot.csv']
                with _exclusive_setup(root):
                    if not (root / 'data/instructor-identities.sqlite3').exists():
                        execute([*prefix, 'init'])
                    execute([*prefix, 'create', '--username', args.username, '--name', args.name, '--role', 'admin'])
                result = {'account_created': True, 'next_step': 'start, then complete MFA on /instructor/login'}
            elif args.command == 'restore':
                result = restore_installation(profile, root, state, args)
            elif args.command == 'start':
                result = start(profile, root, state)
                if not all(result['checks'].values()):
                    print(json.dumps({'ok': False, 'result': result}, ensure_ascii=False))
                    return 2
            elif args.command == 'stop':
                result = stop(root, asgi=profile.get('http_server') == 'uvicorn-asgi')
            elif args.command == 'status':
                result = status(root)
            elif args.command == 'proxy-start':
                result = proxy_start(profile, root, state)
            elif args.command == 'backup':
                if args.destination is None:
                    raise ValueError('backup requires --destination outside the data directory')
                if status(root)['running']:
                    raise ValueError('stop the application and all data writers before backup')
                dest = args.destination.absolute()
                if (not dest.is_dir() or dest.resolve().is_relative_to(root / 'data')
                        or any(p.is_symlink() for p in (dest, *dest.parents))):
                    raise ValueError('백업 폴더를 먼저 만드세요. --destination에는 데이터 폴더 밖에 있는 실제 폴더를 지정하세요. 심볼릭 링크는 사용할 수 없습니다.')
                receipt = json.loads(execute([root / '.venv/bin/python', '-I', '-m', 'autograde.operations_cli',
                    'backup', '--config', root / 'pilot.csv', '--destination', dest, '--release-id', state['release_id']],
                    capture=True))
                result = {**receipt['result'], 'backup': 'completed'}
            else:
                errors = {'internal': {}, 'https': {}}
                result = {'internal': readiness(profile, asset_errors=errors['internal']),
                          'https': readiness(profile, external=True, asset_errors=errors['https']),
                          'production_ready': False}
                if any(errors.values()):
                    result['portal_asset_errors'] = {key: value for key, value in errors.items() if value}
                if result['internal'].get('api_route') is False:
                    result['api_route_guidance'] = '내부 18080 포트에서 IDE API가 실행 중인지, 설치된 서버가 /v1/healthz를 지원하는지 확인하세요.'
                elif result['https'].get('api_route') is False:
                    result['api_route_guidance'] = 'IDE API 주소와 인증서를 확인하세요. Nginx에서 /v1/ 경로를 유지해 127.0.0.1:18080으로 전달하세요.'
                print(json.dumps({'ok': all(result['internal'].values()) and all(result['https'].values()), 'result': result}, ensure_ascii=False))
                return 0 if all(result['internal'].values()) and all(result['https'].values()) else 2
        print(json.dumps({'ok': True, 'result': result}, ensure_ascii=False))
        return 0
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({'ok': False, 'error': type(exc).__name__, 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
