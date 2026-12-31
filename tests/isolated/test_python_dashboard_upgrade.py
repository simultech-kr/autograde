"""Forward-only dashboard, feedback and course readiness rollouts on a disposable schema-28 institution."""
from base64 import urlsafe_b64encode
from contextlib import closing, contextmanager
from dataclasses import replace
from hashlib import sha256
from html import unescape
import http.client
import io
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit
import zipfile

import pytest

from classroom_https import LOOPBACK, ROOT, _certificate, _ports
from institution_capacity import _connect, _login, enroll_one
from institution_guard import GuardError, check_ports, exclusive_rehearsal
from institution_web_capacity import _acknowledge, _grant, _overview, _publish_guidance, _PRIVATE
from recovered_python_class import _check_portal, _teacher
from test_python_institution_install import (
    _check_portal_practice, _check_release, _course, _extract_release, _init_account, _page_chunk, _proxy,
)

PREPARE = ROOT / "scripts/prepare_python_feedback_update.py"
PREPARE_READINESS = ROOT / "scripts/prepare_python_readiness_update.py"
SEAT = "seat-r10.49.13-r10.49.14"
BATCH = "batch-r10.49.14-r10.49.15"
FOLLOWUP = "followup-r10.49.15-r10.49.16"
GUIDED = "guided-r10.49.16-r10.49.17"
MAINTENANCE = "maintenance-r10.49.17-r10.49.18"
WEB_VENDOR = "web-vendor-r10.49.18-r10.49.19"
LEARNER = "learner-save-r10.49.19-r10.49.20"
OPENING = "first-course-r10.49.20-r10.49.21"
READINESS = "course-readiness-r10.49.21-r10.49.22"
DELIVERY = "student-delivery-r10.49.22-r10.49.23"
COHORT = "feedback-cohort-r10.49.23-r10.49.24"
BULK = "bulk-studio-r10.49.24-r10.49.25"
POINTS = {rev: f"points-r10.49.{rev}-r10.49.27" for rev in (25, 26)}
RECEIPT = "receipt-recovery-r10.49.27-r10.49.28"
PORTAL = "portal-r10.49.28-r10.49.29"
FEEDBACK = "feedback-r10.49.29-r10.49.30"
PRACTICE = "practice-r10.49.30-r10.49.31"
COACHING = "coaching-r10.49.31-r10.49.32"
BICYCLE = {f"bicycle-r10.49.{v}-r10.49.36": v for v in (32, 33, 34, 35)}
SEMESTER = {f"semester-r10.49.{v}-r10.49.37": v for v in range(32, 37)}
PUBLICATION = {f"publication-r10.49.{v}-r10.49.38": v for v in range(32, 38)}
PERFORMANCE = "performance-r10.49.38-r10.49.39"
TRANSFER = "transfer-r10.49.39-r10.49.40"
AUTOSAVE = "autosave-r10.49.40-r10.49.41"
SHARED_IP = "shared-ip-r10.49.41-r10.49.42"
WITH_HISTORY = (PERFORMANCE, TRANSFER, AUTOSAVE, SHARED_IP)
WITH_PUBLICATION = (*PUBLICATION, *WITH_HISTORY)
WITH_GRADEBOOK = (*SEMESTER, *WITH_PUBLICATION)
SOURCES = {**BICYCLE, **SEMESTER, **PUBLICATION, PERFORMANCE: 38, TRANSFER: 39, AUTOSAVE: 40, SHARED_IP: 41}
BICYCLE_INPUTS = {
    32: {"standard": "40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab",
         "google": "563e7ab99547f68d9a57d9320a06da6ade25074a849f60af1298ac585d29d5da"},
    33: {"standard": "6751b745b737d85be46f7a982f4589ea7228bcd7571d2dd7007f67e5b58e4d98",
         "google": "00913f22add0948de57e4cd3e84ca3d9a9fe887684aa17c22dee24d186e34e03"},
    34: {"standard": "02b8cb9ee6f32a3cd2b2f6141ba3c2f08e9ddcedf97fb3d7ec3738ef852b702c",
         "google": "7a8ad0250ce2dbe311a405d4b018cd8456d114246b80fb03ef1c121b1296b4d1"},
    35: {"standard": "12f2be9ab3bf1c73bab688c0d2dd525b95132989f02284f48f11989b2d41578d",
         "google": "bd0b44da68e82333d9cce7ae0f4e30cfdfa4688dcf149941773008c87b99048e"},
    36: {"standard": "66ca31be089478b4b0a36db47f71b83ae8431fcd62f36918d2d779edc5a39ebf",
         "google": "7a22c9cc2fa82b675193226d376016119d4cb93ddac70496a270c1cb707ec7ed"},
    37: {"standard": "90d2eaee62b5d16bfa2c718f9be7925098ce629c8b743e6ef0668ab7f16e5052",
         "google": "4467c4bfaa496bfadb0a7807e5fc04bc0751131f573bafc4a9f983c06e51475d"},
    38: {"standard": "7a59266df7b382fcc8ab3f2aaa212283d19287d41134e0ea68e1e4f7061f2980",
         "google": "738e9b4c1be1a10bdfa66395988d34dc5278823c114b8bd96dd87b9e7bc2ea36"},
    39: {"standard": "ceb3989d38660d1c12292c756984441da538c5e4cd1956d88f1d8dd83526e9c2",
         "google": "32603aa7cefae8275073ec8536ec934a440b3205563a7e2ca192518c539e4bba"},
    40: {"standard": "8efc0e02fbcc7f8d2e6ec9d1af6ab379ec689264e88e726f82e41d36be6ff8a8",
         "google": "4ad6b8227f8d76885852866edc0f2bdce85e190f781d2b0e92c8ce8c0b1e636b"},
    41: {"standard": "a0891d7c70b3b85a37158f2669fb0ec3394767e60473f670b08ffc9e6f8dc741",
         "google": "2305542b007fe8364c4b3e7f84928964204ac44833d0916096bd7c5b32f11e68"},
    42: {"standard": "e4bfc2f1e842cab9924b2c996986f4f122d73ea5d6263f2e98d7e12ffc2a999e",
         "google": "80143ae75a5498bdc3275f9410b32f4950b3371c2f22c4bfac61e00a73dd3544"},
}
WEB_RELEASES = {PRACTICE: 31, COACHING: 32, **dict.fromkeys(BICYCLE, 36),
                **dict.fromkeys(SEMESTER, 37), **dict.fromkeys(PUBLICATION, 38),
                PERFORMANCE: 39, TRANSFER: 40, AUTOSAVE: 41, SHARED_IP: 42}
WITH_COACHING = (COACHING, *SOURCES)
WITH_FEEDBACK = (FEEDBACK, *WEB_RELEASES)
WITH_POINTS = (*POINTS.values(), RECEIPT, PORTAL, *WITH_FEEDBACK)
WITH_BULK = (BULK, *WITH_POINTS)
WITH_COHORT = (COHORT, *WITH_BULK)
WITH_DELIVERY = (DELIVERY, *WITH_COHORT)
WITH_READINESS = (READINESS, *WITH_DELIVERY)
WITH_OPENING = (OPENING, *WITH_READINESS)
WITH_LEARNER = (LEARNER, *WITH_OPENING)
WITH_VENDOR = (WEB_VENDOR, *WITH_LEARNER)
PRIOR_GUIDED = (MAINTENANCE, *WITH_VENDOR)
WITH_GUIDED = (GUIDED, *PRIOR_GUIDED)
WITH_FOLLOWUP = (FOLLOWUP, *WITH_GUIDED)
WITH_BATCH = (BATCH, *WITH_FOLLOWUP)

# The expected editor is pinned independently of the two archives and of
# whatever the local source checkout happens to be serving.
READINESS_STUDIO = "cffc56ee4e36e614a577e4df1bead332e54d3424bed8f123ded084fb903fe070"
DELIVERY_STUDIO = "66b73c96258b0a0094057198cb92e9e432cd14ea5976ae855c34a7b04b8e6eb1"
BULK_STUDIO = "6d450864ebfd7f0884e3b273aa15fcc77147018bc320a74631974029fe42d153"
FEEDBACK_STUDIO = "feeab9d3a2fbc817c2d2d9c49e41ad54d173d7c0eb2c20134eee6978a7f3c768"
BICYCLE_STUDIO = "44cb995fb1b44dfe73623fe93d578c3ac5fba467000f891c0ae82c7396462ead"
POINTS_STUDIO = "705e8b818d8541c2a4399636d81049d145a91584a41c62839cece5e60eb5691d"
RECEIPT_COMPARATOR = "e9032b8737eb37eab29cdcf4023c6bbfaf0d0a4d83b7f49e7b0f9077a5d20d9d"
RECEIPT_INDEX = "1036a5ef5809ba3e01f33b878e176a2ce65589aec2c81800ae5d48c64cdb3192"


COMPARATORS = {
    COACHING: ("R10.49.32", "6702906f24f18bb098224a71cc49da1e9c8e6fe1dc2320cd66ba01dc91ff654c",
               "6f7ac1b594c5e2c7b030ebf62e571abd5b55a7d3b5a2f70bb477294667f023ce"),
    PRACTICE: ("R10.49.31", "55fb792ee2dbb2cbf4d905923201ce6d2b6c1094e0432831baa50c3c843c2ffc",
               "3a52600a6c1e34356812d14edac2b29f642b2884cf27a55f9a55cb863995a480"),
    FEEDBACK: ("R10.49.30", "3c19fada4b4882560519fe3b201d5366d236b250d7c9dafa842b161ce5ef5bee",
               "5230cd7d447bb13e87204add34ad93e98d508b9025a50e49f589e88ff393f1af"),
    RECEIPT: ("R10.49.28", RECEIPT_COMPARATOR, RECEIPT_INDEX),
    PORTAL: ("R10.49.29", "381753b47d278dc01dbcf91a12e0a33a321f0e70cc15e5d54313a5e4c75101ed",
             "ed53ab1b1119aa7d14e84b117e38c19d8dd304002deebc235e5b7ab89a270dad"),
}


def _receipt_comparator(stage, transition):
    """Optionally compare the installed payload against independent fresh-install pins."""
    arg = os.environ.get("AUTOGRADE_TEST_RECEIPT_COMPARATOR")
    if arg is None:
        return None
    path = Path(arg)
    if (transition not in COMPARATORS or not path.is_absolute() or path.resolve() != path
            or not path.is_file() or path.stat().st_size > 2 << 20):
        raise pytest.UsageError("Use the matching .28 through .32 installation verifier and its absolute path")
    raw = path.read_bytes()
    version, pin, _ = COMPARATORS[transition]
    if sha256(raw).hexdigest() != pin:
        raise pytest.UsageError(f"The {version} installation verifier does not match its independent pin")
    # Execute only the bytes verified above, never a mutable path in the deployment.
    trial = stage / "Autograde-Compare.pyz"
    with trial.open("xb") as stream:
        stream.write(raw)
    return trial


def _compare_receipt(tool, root, edition, candidate, phase, transition):
    version, _, index = COMPARATORS[transition]
    result = tool.parent / f"verify-{phase}"
    proc = subprocess.run([sys.executable, "-ISB", tool, "--root", root, "--edition", edition,
                           "--output", result], cwd=tool.parent, capture_output=True, timeout=180)
    assert proc.returncode in (0, 1), proc.stderr.decode()
    data = (result / "report.json").read_bytes()
    report = json.loads(data)
    groups = report["groups"]
    assert report["release"] == version and report["kit_sha256"] == sha256(candidate.read_bytes()).hexdigest()
    assert report["scope"] == edition + ("/macos-arm64" if sys.platform == "darwin" else "/ubuntu-amd64")
    assert report["report_sha256"] == index and len(report["review"]) == 32
    assert report["production_approved"] is report["license_review_complete"] is False
    assert set(groups) == {"source", ".venv/lib/python3.12/site-packages", "source/web/node_modules"}
    if proc.returncode or not report["passed"]:
        pytest.fail("Upgraded payload differs from fresh installation · " + json.dumps(groups), pytrace=False)
    counts = {key: value["counts"]["matched"] for key, value in groups.items()}
    assert min(counts.values()) > 0 and all(entry["container_verified"] for entry in report["review"])
    print(f"{version} installation comparison · {edition} · {phase} · {counts}", flush=True)
    return data


def _comparison_output():
    """Opt in to retaining only the successful, anonymous installation comparison."""
    value = os.environ.get("AUTOGRADE_TEST_COMPARISON_OUTPUT")
    if value is None:
        return None
    if not os.environ.get("AUTOGRADE_TEST_RECEIPT_COMPARATOR"):
        raise pytest.UsageError("AUTOGRADE_TEST_COMPARISON_OUTPUT requires AUTOGRADE_TEST_RECEIPT_COMPARATOR")
    output = Path(value)
    if (not output.is_absolute() or not output.parent.is_dir() or output.parent.resolve() != output.parent
            or os.path.lexists(output)):
        raise pytest.UsageError("Use a new absolute comparison directory below a real parent")
    return output


def _verified_comparison(tool, edition, transition, upgraded, restored):
    """Strict equality excludes extra fields, student data, absolute paths and failure details."""
    from scripts import build_school_intake as intake

    if restored != upgraded:
        pytest.fail("Restored and upgraded installation reports differ", pytrace=False)
    raw = tool.read_bytes()
    if sha256(raw).hexdigest() != COMPARATORS[transition][1]:
        pytest.fail("Installation verifier changed during the trial", pytrace=False)
    target = "macos-arm64" if sys.platform == "darwin" else "ubuntu-amd64"
    ref = intake.inspector.reference(io.BytesIO(raw), edition, target)
    if upgraded != intake.sample(ref):
        pytest.fail("Only a clean, complete installation comparison may be saved", pytrace=False)
    return upgraded


def _save_comparison(output, report):
    """Never reuse a destination, including one created while the exercise ran."""
    if output.parent.resolve(strict=True) != output.parent:
        raise pytest.UsageError("Comparison directory parent changed")
    output.mkdir(mode=0o700)
    with os.fdopen(os.open(output / "report.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                           0o600), "wb") as stream:
        stream.write(report)


def _transition(original, target):
    # Select the reviewed pair before running either installer. The caller
    # must also provide both digests independently of the downloaded bytes.
    pins = runpy.run_path(str(PREPARE))
    for old, new, name in (("PACKAGES", "DASHBOARD", "dashboard-r10.49.12-r10.49.13"),
                           ("DASHBOARD", "SEAT", SEAT), ("SEAT", "BATCH", BATCH),
                           ("BATCH", "FOLLOWUP", FOLLOWUP), ("FOLLOWUP", "GUIDED", GUIDED),
                           ("GUIDED", "MAINTENANCE", MAINTENANCE),
                           ("MAINTENANCE", "WEB_VENDOR", WEB_VENDOR),
                           ("WEB_VENDOR", "LEARNER", LEARNER), ("LEARNER", "OPENING", OPENING)):
        for edition in ("standard", "google"):
            if (original and target and pins[old][edition] == original
                    and pins.get(new, {}).get(edition) == target):
                return name, edition
    recent = runpy.run_path(str(PREPARE_READINESS))
    for edition in ("standard", "google"):
        if original == pins["OPENING"][edition] and recent["READINESS"][edition] == target:
            return READINESS, edition
        if original == recent["READINESS"][edition] and recent["DELIVERY"][edition] == target:
            return DELIVERY, edition
        if original == recent["DELIVERY"][edition] and recent["COHORT"][edition] == target:
            return COHORT, edition
        if original == recent["COHORT"][edition] and target and recent["BULK"][edition] == target:
            return BULK, edition
    from scripts import build_classroom_update as classroom
    for edition in ("standard", "google"):
        for name, version in SOURCES.items():
            if original == BICYCLE_INPUTS[version][edition] and target == BICYCLE_INPUTS[WEB_RELEASES[name]][edition]:
                return name, edition
        if original == classroom.PRACTICE[edition] and target == classroom.TARGETS[32][edition]:
            return COACHING, edition
        if original == classroom.FEEDBACK[edition] and target == classroom.PRACTICE[edition]:
            return PRACTICE, edition
        if original == classroom.PORTAL[edition] and target == classroom.FEEDBACK[edition]:
            return FEEDBACK, edition
        if original == classroom.RECEIPT[edition] and target == classroom.PORTAL[edition]:
            return PORTAL, edition
        if original == classroom.CURRENT[edition] and target == classroom.RECEIPT[edition]:
            return RECEIPT, edition
        for rev, name in POINTS.items():
            if original == classroom.PRIOR[rev][edition] and target == classroom.CURRENT[edition]:
                return name, edition
    raise pytest.UsageError("Use a reviewed same-edition forward release pair up to R10.49.42")


def _stage_maintenance(maintenance, candidate, transition, edition):
    """Exercise a supplied update kit only after matching its CLI to the reviewed builder."""
    from scripts import build_classroom_update as classroom

    version = {**WEB_RELEASES, FEEDBACK: 30, PORTAL: 29}.get(transition, 28)
    if transition == SHARED_IP:
        from scripts import build_shared_ip_update
        build_shared_ip_update.install_tool(maintenance)
    elif transition == AUTOSAVE:
        from scripts import build_practice_update
        build_practice_update.install_tool(maintenance)
    elif transition == TRANSFER:
        from scripts import build_transfer_update
        build_transfer_update.install_tool(maintenance)
    else:
        classroom.install_tool(maintenance, target=version)
    bundle = candidate.absolute().parent.parent
    if transition in SOURCES:
        assert candidate.parent.name == "server" and (bundle / "maintain.py").is_file()
    if transition in WITH_COACHING and candidate.parent.name == "server" and os.path.lexists(bundle / "maintain.py"):
        for reference in maintenance.rglob("*.py"):
            member = bundle / reference.relative_to(maintenance)
            digest = sha256(reference.read_bytes()).hexdigest()
            reference.write_bytes(classroom.checked(member, digest))
        print("Upgrade kit · extracted maintenance programs matched the reviewed release", flush=True)
    (maintenance / "server").mkdir()
    shutil.copyfile(candidate, maintenance / "server" / f"{edition}.tar.gz")
    if transition in SEMESTER and edition == "google":
        standard = classroom.checked(candidate.parent / "standard.tar.gz",
                                     BICYCLE_INPUTS[37]["standard"], 16 << 20)
        (maintenance / "server/standard.tar.gz").write_bytes(standard)


def _vendor_files(directory, expected):
    assert directory.resolve(strict=True) == directory
    assert {p.name for p in directory.iterdir()} == set(expected)
    for name, digest in expected.items():
        path = directory / name
        assert path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1, name
        assert sha256(path.read_bytes()).hexdigest() == digest, name


def _installed_vendor(root, *, updated):
    # Use the independent rebuild reference rather than reading expected hashes
    # from the installation under test. A reinstalled upstream Next also has a
    # working semver module, so a successful require() alone is insufficient.
    reference = runpy.run_path(str(ROOT / "scripts/next_semver_rebuild.py"))
    expected = reference["UPDATED" if updated else "ORIGINAL"]
    source = root / "source"
    bundle = source / "scripts/deploy/web_vendor/semver"
    if updated:
        _vendor_files(bundle, expected)
    else:
        assert not os.path.lexists(bundle)
    web = source / "web"
    module = web / "node_modules/next/dist/compiled/semver"
    _vendor_files(module, expected)
    node = json.loads((root / "installation.json").read_bytes())["binaries"]["node"]
    script = """
        const resolved = require.resolve("next/dist/compiled/semver");
        const semver = require(resolved);
        if (!semver.satisfies("7.8.6", "^7.8.6") || semver.satisfies("7.3.2", "^7.8.6")) process.exit(1);
        process.stdout.write(resolved);
    """
    resolved = subprocess.check_output([node, "-e", script], cwd=web, env={"PATH": os.defpath},
                                       timeout=20, text=True)
    assert resolved == str(module / "index.js")


def _guided_assets(root, portal, *, enabled, practice=None, coaching=None):
    """Confirm the live HTTPS page serves the new student code even after a data restore."""
    chunk = _page_chunk(root, portal, student=True)
    for feature in (b"practice-editor-guidance", b"practice-editor-compare", "복습하러 가기".encode()):
        assert (feature in chunk) is enabled
    if practice is not None:
        for feature in (b"practice-difference", b"practice-editor-first-failure", b"web-submission-resume",
                        "마지막 줄바꿈 수가 다릅니다".encode(), "다른 .py 파일 선택".encode()):
            assert (feature in chunk) is practice, feature
        print("HTTPS · student public differences, first error and review confirmation",
              "present" if practice else "absent on prior release", flush=True)
    if coaching is not None:
        assert (b"practice-save-status" in chunk) is coaching


def _coaching(teacher, api_route, *, pending=None):
    """Classify the pre-upgrade answer, then remove it when a new submission succeeds."""
    data = teacher.request(api_route + "&case_filter=mismatch%3A3")
    case, = (item for item in data["case_insights"]["cases"] if item["index"] == 3)
    assert case["failed"] == data["total"] == len(data["rows"]) == int(pending is not None)
    if pending is not None:
        assert case["failure_reasons"] == dict(mismatch=1, runtime=0, timeout=0, overflow=0, unknown=0)
        row, = data["rows"]
        assert (row["student_key"], row["submission_id"], row["score"]) == ("990003", pending, 60)
    else:
        assert "failure_reasons" not in case
        assert case["resolved"] == 3
    assert _PRIVATE not in json.dumps(data)
    print("HTTPS · test 3 output mismatch filter ·", data["total"], "remaining", flush=True)


def _assignment_files(teacher, trial):
    """Compare the registered student files and private tests, not a successful HTTP status alone."""
    base = f"/courses/{trial.course}/instructor/assignments/{trial.assignment}/downloads"
    files = {}
    for kind, expected in (("delivery", {"README.md", "main.py"}),
                           ("grading", {"solution/main.py", "negative/main.py", "tests.json"})):
        with zipfile.ZipFile(io.BytesIO(teacher.request(f"{base}/{kind}.zip"))) as archive:
            assert sorted(archive.namelist()) == sorted(expected)
            for name in expected:
                content = archive.read(name)
                assert content
                files[kind, name] = sha256(content).digest()
    return files


def _replace_roster(demo, teacher, trial):
    """Leave three listed and three connected on .21, with only two students in both groups."""
    web = teacher.server
    origin = urlsplit(web.public_base_url)
    path = f"/courses/{trial.course}/instructor/registrations/roster"
    csrf = demo["field"](teacher.request(path.removesuffix("/roster")), "csrf")
    boundary = secrets.token_hex(24)
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = (f'{part}"csrf"\r\n\r\n{csrf}\r\n{part}"mode"\r\n\r\nreplace\r\n'
            f'{part}"file"; filename="roster.csv"\r\nContent-Type: text/csv\r\n\r\n'
            f'student_key\n990001\n990002\n990004\r\n--{boundary}--\r\n').encode()
    with closing(http.client.HTTPSConnection(origin.hostname, origin.port, timeout=30,
                                             context=web.demo_tls_context)) as connection:
        connection.request("POST", path, body, {"Origin": web.public_base_url, "Cookie": teacher.cookie,
                                                "Content-Type": f"multipart/form-data; boundary={boundary}"})
        with connection.getresponse() as response:
            assert response.status == 200, response.status
            preview = response.read()
    # Failed form checks must not print the CSRF or confirmation fields.
    if "<dt>허용 명단 제외</dt><dd>1명</dd>".encode() not in preview:
        pytest.fail("Expected one removal in the roster preview")
    applied = teacher.request(path + "/confirm", form=dict(
        csrf=csrf, confirm="yes", change_id=demo["field"](preview, "change_id")))
    if "추가 1명 · 허용 명단 제외 1명 · 수강 연결 0명".encode() not in applied:
        pytest.fail("Expected one addition, one removal and no new enrollment")


def _opening_class(teacher, portal, trial, expected, *, readiness=False):
    base = f"/courses/{trial.course}/instructor"
    home = teacher.request(base).decode()
    panel = home.split('data-testid="course-start">', 1)[1].split("</section>", 1)[0]
    assert "등록 3명" in panel and "이용 가능 3명" in panel
    assert f'/app/student?course_key={trial.course}' in panel and 'data-course-invitation' in panel
    if readiness:
        assert 'data-testid="course-connections"' in panel and "현재 명단 3명 중 2명 이용 가능" in panel
        for status, student in (("listed_waiting", "990004"), ("outside_ready", "990003")):
            path = f"{base}/students?status={status}"
            if f'href="{path}"' not in panel or student in panel:
                pytest.fail(f"Expected an aggregate link without student details for {status}")
            listing = teacher.request(path).decode()
            if ("검색 결과 1명" not in listing or f"<strong>{student}</strong>" not in listing
                    or f'<option value="{status}" selected>' not in listing):
                pytest.fail(f"Expected one student in the {status} group")
    assert _assignment_files(teacher, trial) == expected
    _check_portal(portal, f"/student/api/course/{trial.course}", trial.assignment,
                  (trial.final, 100, trial.final_digest), (trial.first, 60))


def _browser_readiness(teacher, portal, trial, *, enabled):
    """Compare the instructor overview with the student's current assignment permissions."""
    base = f"/courses/{trial.course}/instructor"
    scope = f"/student/api/course/{trial.course}/assignments/{trial.assignment}"
    home = teacher.request(base).decode()
    (_, panel), = re.findall(r'<(section|p) [^>]*data-testid="python-readiness">(.*?)</\1>', home, re.S)
    if enabled:
        assert "과제 1개에서 연습 ZIP 배포와 웹 공식 제출이 모두 허용" in panel
        assert "#browser-setup" not in panel
        _overview(portal, scope, trial.course, "990001", trial.assignment)
    else:
        assert "준비 완료 0개 · 설정 확인 1개" in panel and "IDE 제출만 가능" in panel
        assert f'href="{base}/assignments/{trial.assignment}#browser-setup"' in panel
        item, = portal.request(scope)["result"]["overview"]["assignments"]
        assert item["assignment_id"] == trial.assignment
        assert not item.get("practice_zip") and "web_submission_revision" not in item


def _bulk_modal(editor):
    """Open the actual authorized response offline, without the administrator's session."""
    from playwright.sync_api import expect, sync_playwright
    from check_faculty_start import studio

    errors = []
    with TemporaryDirectory(prefix="ag-studio-") as tmp:
        html = Path(tmp).resolve() / "MAKE-LESSON.html"
        with html.open("xb") as stream:
            stream.write(editor)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, \
                browser.new_context(locale="ko-KR", offline=True, service_workers="block") as ctx:
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
            page = ctx.new_page()
            page.goto(html.as_uri())
            studio(page)
            if sha256(editor).hexdigest() in (POINTS_STUDIO, FEEDBACK_STUDIO, BICYCLE_STUDIO):
                task = page.locator("#task")
                initial = task.input_value()
                page.locator("#cases [name=weight]").first.fill("40")
                expect(task).to_have_value(initial)
                expect(page.locator("#bad")).to_contain_text("총점 120점")
                for selector in ("#download", "#preview", "#studio-check", "#student-export"):
                    expect(page.locator(selector)).to_be_disabled()
                page.locator("#score-fix").click()
                expect(task).not_to_have_value(initial)
                expect(page.locator("#bad")).to_be_hidden()
                expect(page.locator("#total")).to_have_text("120점")
                expect(page.locator("#approve")).not_to_be_checked()
                print("Offline Chrome · score mismatch blocked export until instructor correction", flush=True)
            assert not errors
    print("Offline Chrome · authenticated bulk studio · 100 → 120 preview and cancellation", flush=True)


def _delivery_check(demo, teacher, student, trial, *, updated, bulk=False, points=False, feedback=False, bicycle=False):
    # Exercise the installed HTTP handlers and exact editor received over TLS.
    # Don't include account cookies, page source, or the private ZIP in failures.
    path = f"/courses/{trial.course}/instructor/assignments"
    link = path + "?review=delivery"
    catalog = teacher.request(path)
    if ("Python 배포 점검".encode() in catalog) != updated:
        pytest.fail("Incorrect assignment catalog version")
    form = teacher.request(path + "/import")
    if ("3 채점 기준 → 여러 테스트 추가".encode() in form) != bulk:
        pytest.fail("Incorrect instructor editor instructions")
    endpoint = path + "/tools/python-editor"
    fields = dict(csrf=demo["field"](form, "csrf"), private_copy="yes", studio="yes")
    if bulk:
        student.request(endpoint, form=dict(fields, csrf="student-only"), expected=(401, 403))
        teacher.request(endpoint, form=dict(fields, private_copy="no"), expected=(400,))
    editor = teacher.request(endpoint, form=fields)
    expected = (BICYCLE_STUDIO if bicycle else FEEDBACK_STUDIO if feedback else POINTS_STUDIO if points else BULK_STUDIO if bulk
                else DELIVERY_STUDIO if updated else READINESS_STUDIO)
    if feedback:
        assert b'function feedbackExample(' in editor
        assert b'pair-open' in editor and "저장한 ZIP 두 개 대조".encode() in editor
    if sha256(editor).hexdigest() != expected or (b'id="bulk-dialog"' in editor) != bulk:
        pytest.fail("Incorrect installed instructor editor")
    if updated:
        if student.request(link, expected=(303,)) != "/instructor/login":
            pytest.fail("The catalog review is for instructors only")
        body = teacher.request(link).decode()
        if ("현재 페이지에서 1개 점검 · 검토 필요 0개 · 확인 불가 0개" not in body
                or "자동 점검에서 발견된 항목 없음" not in body or 'id="delivery-review"' not in body):
            pytest.fail("Existing assignment could not be reviewed after upgrade")
        assert _PRIVATE not in body
        print("HTTPS · verified student handout check, instructor editor and student denial", flush=True)
    if bulk:
        _bulk_modal(editor)


def _saved_assignment(portal, trial, previous=None, *, shared=False, prior_points=False, draft=None):
    """The upgraded view must preserve the accepted exercise and report its actual grading policy."""
    scope = f"/student/api/course/{trial.course}/assignments/{trial.assignment}"
    overview = portal.request(scope)["result"]["overview"]
    item, = overview["assignments"]
    assert item["assignment_id"] == trial.assignment and item["has_submission"]
    if shared:
        # Explicitly granted after the first post-upgrade test, before backup.
        assert item.pop("practice_zip") is True
        assert re.fullmatch("[0-9a-f]{64}", item.pop("web_submission_revision"))
        if draft is not None:
            assert item.pop("practice_draft") == draft
    else:
        assert "practice_zip" not in item and "web_submission_revision" not in item
    if previous is None and not prior_points:
        assert "result_policy" not in item and "max_score" not in item
        return overview
    assert item.pop("result_policy") == "immediate" and item.pop("max_score") == 100
    if previous is None:
        return overview
    assert overview == previous
    print("HTTPS · original assignment, student attempts and visible grading policy verified", flush=True)


def _private_draft(portal, trial, *, expected=None, peer=False):
    """A student's private source must survive the upgrade and real restore, never cross seats."""
    scope = f"/student/api/course/{trial.course}/assignments/{trial.assignment}"
    view = portal.request(scope)["result"]
    item, = view["overview"]["assignments"]
    encoded = urlsafe_b64encode("# 연습용 임시본\nprint(72519)\n".encode()).decode().rstrip("=")
    assert encoded not in json.dumps(view)
    if peer:
        assert view["student_key"] != "990001" and item["practice_draft"] is None
        return
    assert view["student_key"] == "990001" and item["practice_draft"] == expected
    fields = dict(csrf=view["csrf"], revision=item["web_submission_revision"])
    path = scope + "/practice-draft"
    if expected is None:
        saved = portal.request(path, form=dict(fields, action="save", source=encoded, version="none"))["result"]
        assert "source" not in saved
        expected = saved["practice_draft"]
    result = portal.request(path, form=dict(fields, action="restore", version=expected["version"]))["result"]
    assert result["practice_draft"] == expected and result["source"] == encoded
    print("HTTPS · student private draft revision and exact source verified", flush=True)
    return expected


def _grant_browser(demo, teacher, portal, trial):
    _browser_readiness(teacher, portal, trial, enabled=False)
    assignment = f"/courses/{trial.course}/instructor/assignments/{trial.assignment}"
    for action in ("practice-sharing", "web-submission"):
        _grant(demo, teacher, assignment, action)
    _browser_readiness(teacher, portal, trial, enabled=True)


def _interrupt_practice_upgrade(maintenance, edition, root, env, snapshot, cli, after, *, version, cut_power, start):
    """Exercise the staged tool only in a disposable installation, before commit."""
    assert root.parent.name.startswith("ag-setup-") and root.name == "server"
    original = {name: (root / name).stat() for name in ("source", ".venv")}
    record = (root / "installation.json").read_bytes()
    # Use the same staged maintenance code and the exact pinned source archive
    # as a normal upgrade. Do not alter a shipped installer or a user's config.
    stage = runpy.run_path(str(maintenance / "maintain.py"))["stage"]
    inject = """
import sys, os, pathlib
sys.path.insert(0, sys.argv.pop(1))
import deploy, upgrade_release
""" + ("""
move = upgrade_release._move
base = pathlib.Path(sys.argv[sys.argv.index("--profile") + 1]).parent
def interrupt(src, dst):
    move(src, dst)
    if src == base / "source":
        os._exit(86)
upgrade_release._move = interrupt
""" if cut_power else """
probe = upgrade_release._check_next
def missing_css(tool, web, node):
    sheets = list((web / ".next/static").rglob("*.css"))
    assert sheets
    for sheet in sheets:
        sheet.rename(sheet.with_suffix(".missing"))
    try:
        probe(tool, web, node)
    finally:
        for sheet in sheets:
            sheet.with_suffix(".missing").rename(sheet)
upgrade_release._check_next = missing_css
""") + """
raise SystemExit(deploy.main())
"""
    with TemporaryDirectory(dir=root.parent) as tmp:
        tool, source, target = stage(maintenance, edition, Path(tmp))
        assert target == version
        result = subprocess.run([sys.executable, "-ISB", "-c", inject, tool.parent,
                                 "upgrade", "--profile", root / "deployment.json", "--source-root", source,
                                 "--backup", snapshot["archive"], "--backup-sha256", snapshot["sha256"]],
                                cwd=tmp, env=env, capture_output=True, timeout=600)
    if cut_power:
        assert result.returncode == 86
        assert not os.path.lexists(root / "source") and (root / ".venv").is_dir()
        assert json.loads((root / "installation.json").read_bytes())["status"] == "switching"
        assert (root / "run/upgrade.json").is_file()
        for action in ("upgrade-plan", "upgrade"):
            cli(after, action, reject="recover-upgrade")
        recovered = cli(after, "recover-upgrade")
        assert recovered["status"] == "previous-restored" and recovered["started"] is False
        assert recovered["release"] == json.loads(record)["release_id"]
        assert recovered["installed_version"] == recovered["inspected_version"] == f"R10.49.{start}"
        assert cli(after, "recover-upgrade")["status"] == "no-pending-upgrade"
        print("Practice upgrade · process exited between renames · external recovery verified twice", flush=True)
    else:
        assert result.returncode == 1
        reply = json.loads(result.stderr.splitlines()[-1])
        assert reply["ok"] is False and "css_http_404" in reply["message"], reply.get("message")
        assert "기존 버전을 복구했습니다" in reply["message"]
        print("Practice upgrade · missing CSS at live Next.js probe · previous runtime and record restored", flush=True)
    assert not os.path.lexists(root / "run/upgrade.json")
    assert (root / "installation.json").read_bytes() == record
    for name, prior in original.items():
        assert os.path.samestat((root / name).stat(), prior)


def test_python_dashboard_forward_release(request, isolated_image):
    prior = request.config.getoption("--upgrade-from-archive")
    candidate = request.config.getoption("--candidate-archive")
    if not prior or not candidate:
        pytest.skip("Supply both trusted, same-edition Python institution archives")
    original = request.config.getoption("--upgrade-from-sha256")
    target = request.config.getoption("--candidate-sha256")
    transition, edition = _transition(original, target)
    if transition in (SEAT, *WITH_BULK) and request.config.getoption("--python-editor-browser") != "chrome":
        raise pytest.UsageError("Use --python-editor-browser chrome for the installed seat or bulk editor rollout")
    if sys.version_info[:2] != (3, 12) or request.config.getoption("--isolated-grading-runtime") != "docker":
        pytest.skip("The institutional trial uses Docker and Python 3.12")
    if not __debug__ or os.geteuid() == 0 or sys.platform not in {"darwin", "linux"}:
        raise pytest.UsageError("Use a non-root Mac or Linux disposable testing environment")
    try:
        with exclusive_rehearsal(), TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as scratch:
            stage = Path(scratch).resolve()
            before = _extract_release(Path(prior), original, stage / "previous")
            after = _extract_release(Path(candidate), target, stage / "current")
            retained = _exercise(stage, before, after, isolated_image, Path(candidate), transition, edition)
        # Nothing leaves the private stage until cleanup and lease release both succeed.
        if retained is not None:
            _save_comparison(*retained)
    except GuardError as exc:
        pytest.fail(f"{exc.code} · {exc}", pytrace=False)


def _exercise(stage, before, after, image, candidate, transition, edition):
    output = _comparison_output()
    comparator = _receipt_comparator(stage, transition)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV", "PIP_"))
           or k in {"PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_CERT", "PIP_CLIENT_CERT"}}
    env.pop("AUTOGRADE_TEST_COMPARISON_OUTPUT", None)
    env.pop("AUTOGRADE_TEST_RECEIPT_COMPARATOR", None)
    env.update(NEXT_TELEMETRY_DISABLED="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               PIP_CONFIG_FILE=os.devnull, SSL_CERT_FILE=str(stage / "ca.pem"))
    # Share validation with the 20-student feedback test, including the file
    # URI exported by prepare_offline_classroom.py activate.
    try:
        runpy.run_path(str(ROOT / "scripts/feedback_check.py"))["_wheelhouse"](env)
    except (OSError, ValueError) as exc:
        raise pytest.UsageError("Use a single absolute local wheelhouse directory or file URI") from exc
    points = transition in WITH_POINTS
    draft = None
    root = stage / "server"
    maintenance = stage / "maintenance"
    tls = _certificate(stage)
    ports = _ports(2)
    web, api = [SimpleNamespace(public_base_url=f"https://{LOOPBACK}:{port}", demo_tls_context=tls)
                for port in ports]
    platform = "macos" if sys.platform == "darwin" else "ubuntu"
    values = json.loads((before / f"config/deployment/institution-{platform}.example.json").read_text())
    values.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                  runner_image=image, web_url=web.public_base_url, api_url=api.public_base_url,
                  allowed_cidrs=["127.0.0.1/32"])
    google_setup = transition in (POINTS[26], RECEIPT, PORTAL, *WITH_FEEDBACK) and edition == "google"
    if google_setup:
        values["google_client_enabled"] = True
    profile = stage / "trial.json"
    profile.write_text(json.dumps(values))
    backups = stage / "backups"
    backups.mkdir(mode=0o700)

    def cli(source, action, *extra, reject=None):
        if points and action in {"upgrade-plan", "upgrade", "rollback-plan", "recover-upgrade"}:
            command = [sys.executable, "-ISB", maintenance / "maintain.py", "--root", root, action, *extra]
        else:
            command = [sys.executable, "-B", source / "scripts/deploy/deploy.py", action, "--profile", profile,
                       *extra]
        outcome = subprocess.run(command, cwd=source, env=env, capture_output=True, timeout=600)
        reply = json.loads((outcome.stdout if not outcome.returncode else outcome.stderr).splitlines()[-1])
        if reject:
            assert outcome.returncode and not reply["ok"] and reject in reply["message"], reply.get("message")
            return
        assert outcome.returncode == 0 and reply["ok"], reply.get("message")
        return reply["result"]

    # A maintenance upgrade crosses two pinned npm trees. Install the
    # predecessor with its verified cache and switch to the candidate cache
    # before upgrade-plan. Do not merge the caches or fall back to the network.
    prior_cache = env.pop("AUTOGRADE_TEST_PREVIOUS_NPM_CACHE", "")
    if prior_cache:
        path = Path(prior_cache)
        if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_dir():
            raise pytest.UsageError("Use an absolute original offline npm cache directory")
        active_cache = env["npm_config_cache"]
        env.update(npm_config_cache=prior_cache, npm_config_offline="true")
    assert cli(before, "install")["status"] == "installed"
    if transition in WITH_VENDOR:
        _installed_vendor(root, updated=transition in WITH_LEARNER)
    if prior_cache:
        env["npm_config_cache"] = active_cache
    profile = root / "deployment.json"
    prepare = stage / "prepare.py"
    if points:
        _stage_maintenance(maintenance, candidate, transition, edition)
    elif transition in WITH_READINESS:
        generate = runpy.run_path(str(PREPARE_READINESS))["source"]
        prepare.write_bytes(generate(bulk=transition == BULK, cohort=transition == COHORT,
                                     delivery=transition == DELIVERY))
    else:
        shutil.copyfile(PREPARE, prepare)
    if google_setup:
        cli(after, "upgrade-plan", reject="google-oauth.local.json")
        with os.fdopen(os.open(root / "google-oauth.local.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
            json.dump({"web": {"client_id": "offline", "client_secret": secrets.token_urlsafe(32),
                               "redirect_uris": [web.public_base_url + "/auth/google/callback"]}}, out)
        assert cli(before, "check-google")["network_checked"] is False
        print("Local OAuth configuration · missing file blocked · synthetic client verified offline", flush=True)
    initial = cli(after, "upgrade-plan", *(() if points else ("--source-root", after)))
    assert initial["compatibility"]["edition"] == edition
    assert initial["compatibility"]["reviewed_transition"] == transition
    assert initial["current_release"] != initial["target_release"]
    if transition == SEAT or transition in WITH_BATCH:
        # Browser-only changes retain the earlier server payload. All
        # transitions must identify the full, distinct browser bundles.
        proof = initial["compatibility"]
        same_wheel = transition in (SEAT, GUIDED, RECEIPT, PRACTICE)
        assert (proof["storage_sha256"] == proof["target_sha256"]) == same_wheel
        assert proof["source_manifest_sha256"] != proof["target_manifest_sha256"]
    if not points:
        (stage / edition).mkdir()
        shutil.copyfile(candidate, stage / edition / "Autograde-Institution-Python.tar.gz")
        assert b"upgrade-available" in subprocess.check_output(
            [sys.executable, "-ISB", prepare, "--root", root, "--prepare", stage / "prepared"],
            cwd=stage, env=env, timeout=360)
        after = stage / "prepared/Autograde-Institution-Python/source"
    password = secrets.token_urlsafe(28)
    _init_account([sys.executable, "-B", before / "scripts/deploy/deploy.py", "init-admin", "--profile",
                   profile, "--username", "owner", "--name", "시험 관리자"], env, password)
    conf = root / "config/nginx.conf"
    text = re.sub(r"^user [^\n]+;\n", "", conf.read_text(), flags=re.MULTILINE)
    for port in ports:
        text = text.replace(f"listen {port} ssl;", f"listen 127.0.0.1:{port} ssl;")
    assert re.findall(r"^\s*listen\s+([^;]+);", text, flags=re.M) == [f"127.0.0.1:{p} ssl" for p in ports]
    conf.write_text(text)

    @contextmanager
    def running(source):
        check_ports()
        try:
            assert all(cli(source, "start")["checks"].values())
            assert conf.read_text() == text
            with _proxy(root, conf, env, web):
                checks = cli(source, "check")
                for key in ("internal", "https"):
                    assert len(checks[key]) == 8 and all(checks[key].values())
                yield
        finally:
            assert not cli(source, "stop")["running"]

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    student = "990001"
    with running(before):
        trial = _course(before, root, env, web, api, password, image)
        teacher, _ = _teacher(demo, trial, web)
        if transition in WITH_OPENING:
            prior_files = _assignment_files(teacher, trial)
        message = _PRIVATE + secrets.token_hex(12)
        _publish_guidance(demo, teacher, trial.course, student, trial.final, 0, message)
        portal, _ = _login(demo, web, student, trial.pin)
        base = f"/student/api/course/{trial.course}"
        csrf = portal.request(base)["result"]["csrf"]
        confirmed = _acknowledge(SimpleNamespace(portal=portal, course_csrf=csrf), trial.course, trial.final, 1)
        note = confirmed["instructor_guidance"]
        assert note["acknowledged_at"] and note["message"] == message
        detail = base + "/submissions/" + trial.final
        published = portal.request(detail)["result"]
        assert published["result"]["score"] == 100
        if transition in WITH_BATCH:
            capabilities = teacher.request("/instructor/api/v1/bootstrap")["capabilities"]
            assert ("results.guidance.batch" in capabilities) == (transition in WITH_FOLLOWUP)
            assert ("results.guidance.followup" in capabilities) == (transition in WITH_GUIDED)
            previous = base + "/submissions/" + trial.first
            original = portal.request(previous)["result"]
            assert (original["result"]["score"], original["result"]["source_sha256"]) == (60, trial.first_digest)
            assert published["result"]["source_sha256"] == trial.final_digest
            recipients = _prior_submissions(demo, before, stage, teacher, trial, web, api)
            if transition in WITH_FOLLOWUP:
                # Both notes and the first corrected submission predate the upgrade.
                api_route = f"/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}"
                _batch_feedback(demo, teacher, trial, web, recipients, api_route, cohort=transition in WITH_BULK)
                retries = {"990002": _retry(demo, before, stage, trial, web, api, recipients, "990002")}
                if transition in WITH_GUIDED:
                    _guided_assets(root, portal, enabled=transition in PRIOR_GUIDED,
                                   practice=transition != PRACTICE if transition in WEB_RELEASES else None,
                                   coaching=transition in SOURCES if transition in WITH_COACHING else None)
                    if transition == COACHING:
                        summary = teacher.request(api_route)["case_insights"]
                        third, = (item for item in summary["cases"] if item["index"] == 3)
                        assert third["failed"] == 1 and "failure_reasons" not in third
                    _followup(teacher, trial, recipients, retries, note, saved_group=transition in WITH_BULK)
        if transition in WITH_READINESS:
            _replace_roster(demo, teacher, trial)
            if transition in WITH_DELIVERY:
                _opening_class(teacher, portal, trial, prior_files, readiness=True)
                prior_points = transition in (RECEIPT, PORTAL, *WITH_FEEDBACK)
                _delivery_check(demo, teacher, portal, trial, updated=transition in WITH_COHORT, bulk=points,
                                points=prior_points, feedback=transition in WEB_RELEASES,
                                bicycle=SOURCES.get(transition, 0) >= 33)
                if points:
                    saved_assignment = _saved_assignment(portal, trial, prior_points=prior_points)
                if SOURCES.get(transition, 0) >= 33:
                    _grant_browser(demo, teacher, portal, trial)
                    draft = _private_draft(portal, trial)
        if transition in WITH_GRADEBOOK:
            import semester_gradebook_retention as retained
            marks = retained.publish_before_upgrade(demo, teacher, portal, trial.course,
                                                    preview_required=SOURCES[transition] >= 37)
            if transition in WITH_HISTORY:
                pending = retained.preview_scores(demo, teacher, trial.course)
                prior_export = retained.latest_work(teacher, trial, before, recipients, retries)
        args = () if points else ("--source-root", after)
        plan = cli(after, "upgrade-plan", *args)
        assert plan["status"] == "upgrade-available" and not plan["compatibility"]["migration_required"]
        assert plan["compatibility"]["reviewed_transition"] == transition
        assert plan["target_release"] == initial["target_release"]
    snapshot = cli(before, "backup", "--destination", backups)
    recovery = [root / ".venv/bin/python", "-IB"]
    if transition in SEMESTER:
        recovery.append(maintenance / "restore-checked.py")
    else:
        recovery.extend(["-m", "autograde.operations_cli"])

    def rehearse_original(phase):
        rehearsal = json.loads(subprocess.check_output([
            *recovery, "rehearse-restore", snapshot["archive"], "--sha256", snapshot["sha256"],
            "--compare-data-root", root / "data"], env=env, cwd=root, timeout=120))
        assert rehearsal["ok"] and rehearsal["result"]["offline_checks_passed"]
        assert rehearsal["result"]["checks"]["submission_history_compared"]
        if transition in WITH_PUBLICATION:
            assert rehearsal["result"]["snapshot_id"] == snapshot["snapshot_id"]
            assert not rehearsal["result"]["restored"] and not rehearsal["result"]["services_started"]
            if phase == "post-switch":
                assert rehearsal["result"]["checks"]["identity_history_compared"]
                assert not rehearsal["result"]["access_review_required"]
        print(f"Checked restore · {phase} rehearsal matched the stopped course", flush=True)

    if transition in WITH_GRADEBOOK:
        rehearse_original("pre-switch")

    def fingerprints():
        return {name: sha256((root / name).read_bytes()).digest()
                for name in ("data/state.sqlite3", "pilot.csv", "deployment.json", "config/nginx.conf",
                             *(("google-oauth.local.json",) if google_setup else ()))}

    saved = fingerprints()
    # The offline verifier must see committed main DB pages, never a live WAL.
    database = root / "data/state.sqlite3"
    for suffix in ("-journal", "-wal"):
        sidecar = database.with_name(database.name + suffix)
        assert not sidecar.exists() or sidecar.stat().st_size == 0, (suffix, sidecar.stat().st_size)
    switch = (*args, "--backup", snapshot["archive"], "--backup-sha256")
    cli(after, "upgrade", *switch, "0"*64, reject="backup_mismatch")
    assert fingerprints() == saved
    if transition in WITH_VENDOR:
        _installed_vendor(root, updated=transition in WITH_LEARNER)
    if transition in WEB_RELEASES:
        version = WEB_RELEASES[transition]
        start = SOURCES.get(transition, version - 1)
        assert plan["installed_version"] == plan["inspected_version"] == f"R10.49.{start}"
        assert plan["requested_version"] == f"R10.49.{version}"
        for cut_power in (True, False):
            _interrupt_practice_upgrade(maintenance, edition, root, env, snapshot, cli, after,
                                        version=version, cut_power=cut_power, start=start)
            assert fingerprints() == saved
            _check_release(root, before, plan["current_release"], env)
    result = cli(after, "upgrade", *switch, snapshot["sha256"])
    assert result["status"] == "upgraded" and result["target_release"] == plan["target_release"]
    assert result["schema_verification"] == dict(verified=True, from_schema=28, to_schema=28, data_changed=False)
    assert not result["started"] and not result["rollback_supported"]
    assert fingerprints() == saved
    if transition in WEB_RELEASES:
        assert result["inspected_version"] == f"R10.49.{start}"
        assert result["installed_version"] == result["requested_version"] == f"R10.49.{version}"
        _check_release(root, after, plan["target_release"], env)
    if transition in WITH_PUBLICATION:
        rehearse_original("post-switch")
        assert fingerprints() == saved
    if transition in WITH_VENDOR:
        _installed_vendor(root, updated=True)
    # A second application with no backup must stop before building, moving
    # the active source, writing a new release record or touching the DB.
    if google_setup:
        assert cli(after, "check-google")["network_checked"] is False
        print("Local OAuth configuration preserved · no external Google calls", flush=True)
    active = (root / "source").stat()
    record = sha256((root / "installation.json").read_bytes()).digest()
    for operation in ("upgrade-plan", "upgrade"):
        same = cli(after, operation, *args)
        assert same["status"] == "up-to-date"
        assert same["current_release"] == same["target_release"] == plan["target_release"]
        assert same["will_change"] is same["started"] is same["backup_required"] is False
        assert "reviewed_transition" not in same["compatibility"]
        assert os.path.samestat(active, (root / "source").stat())
        assert sha256((root / "installation.json").read_bytes()).digest() == record
        assert fingerprints() == saved
    if not points:
        assert b"up-to-date" in subprocess.check_output(
            [sys.executable, "-ISB", prepare, "--root", root], cwd=stage, env=env, timeout=360)
    cli(after, "rollback-plan", reject="복귀 불가")
    if comparator:
        compared = _compare_receipt(comparator, root, edition, candidate, "upgraded", transition)
        assert fingerprints() == saved
    with running(after):
        if transition in WITH_VENDOR:
            _installed_vendor(root, updated=True)
            print("Upgraded HTTPS · packaged and loaded Next.js semver 7.8.6 after repeat upgrade", flush=True)
        teacher, _ = _teacher(demo, trial, web)
        portal, _ = _login(demo, web, student, trial.pin)
        assert portal.request(detail)["result"] == published
        if transition in (TRANSFER, AUTOSAVE, SHARED_IP):
            root_url = f"/courses/{trial.course}/instructor/assignments"
            assert root_url + "/from-course" in teacher.request(root_url + "/import").decode()
            selection = teacher.request(root_url + "/from-course").decode()
            assert "다른 수업에서 가져오기" in selection and "원본 수업 선택" in selection
            assert "/assignments/import" in selection and "정답 코드 등록됨" not in selection
            print("Transfer · HTTPS instructor import and course picker available", flush=True)
        route = f"/courses/{trial.course}/instructor/submissions"
        listing = teacher.request(route + "?legacy=1&assignment_id=" + trial.assignment).decode()
        assert f'data-guidance="confirmed" href="{route}/{trial.final}#submission-guidance"' in listing
        assert message not in listing
        api_route = f"/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}"
        dashboard = teacher.request(api_route)
        current = next(row for row in dashboard["rows"] if row["student_key"] == student)
        if transition in WITH_GRADEBOOK:
            retained.verify_after_upgrade(teacher, portal, trial.course, marks, restored=False)
            if transition in WITH_HISTORY:
                earlier_review = retained.review_again(demo, teacher, portal, trial.course, pending, marks)
                assert retained.latest_work(teacher, trial, before, recipients, retries) == prior_export
            elif transition in WITH_PUBLICATION:
                earlier_review = retained.preview_scores(demo, teacher, trial.course)
        assert current["instructor_guidance"]["acknowledged_at"] == note["acknowledged_at"]
        assert current["score"] == 100 and current["previous_best"]["score"] == 60
        if transition in WITH_OPENING:
            _opening_class(teacher, portal, trial, prior_files, readiness=transition in WITH_READINESS)
            if transition in WITH_DELIVERY:
                _delivery_check(demo, teacher, portal, trial, updated=True, bulk=transition in WITH_BULK,
                                points=points, feedback=transition in WITH_FEEDBACK, bicycle=transition in SOURCES)
                if points:
                    _saved_assignment(portal, trial, saved_assignment, shared=draft is not None, draft=draft)
            print("Upgraded HTTPS · roster, invitation, assignment, grading material and scores verified", flush=True)
        if transition in WITH_LEARNER and draft is None:
            # Verify the new executable shell and the original public exercise via
            # both authorized download paths, then withdraw the temporary grant.
            code = after / "src/autograde/workshops/python_bicycle/instructor"
            _check_portal_practice(demo, root, teacher, portal, trial.course, trial.assignment, code,
                                   "learner-save")
            assert portal.request(detail)["result"] == published
        if transition in WITH_READINESS:
            if draft is None:
                _grant_browser(demo, teacher, portal, trial)
            else:
                _browser_readiness(teacher, portal, trial, enabled=True)
            if transition in SOURCES:
                draft = _private_draft(portal, trial, expected=draft)
            print("Upgraded HTTPS · two roster groups and browser permission changes verified", flush=True)
        watched = teacher.request(api_route + "&progress_only=1")
        assert watched["guidance_version"] == dashboard["guidance_version"]
        assert message not in json.dumps(dashboard)
        if transition == SEAT:
            _seat_portal(stage, web, trial, student, message)
        if transition == BATCH:
            assert portal.request(previous)["result"] == original
            _batch_feedback(demo, teacher, trial, web, recipients, api_route)
            # The older individual comment and its acknowledgement are untouched.
            assert portal.request(detail)["result"] == published
        if transition in WITH_FOLLOWUP:
            if transition in WITH_GUIDED:
                _guided_assets(root, portal, enabled=True, practice=True if transition in WEB_RELEASES else None,
                               coaching=True if transition in WITH_COACHING else None)
            if transition in WITH_COACHING:
                _coaching(teacher, api_route, pending=recipients["990003"][2]["submission_id"])
            trial = replace(trial, counter=int(time.time()) // 30)
            assert portal.request(previous)["result"] == original
            _followup(teacher, trial, recipients, retries, note, saved_group=transition in WITH_BULK)
            retries["990003"] = _retry(demo, after, stage, trial, web, api, recipients, "990003")
            if transition in WITH_COACHING:
                _coaching(teacher, api_route)
            _followup(teacher, trial, recipients, retries, note, saved_group=transition in WITH_BULK)
            assert portal.request(detail)["result"] == published
            print("Upgraded HTTPS · two private notes · +40 before and after upgrade · exact code comparisons",
                  flush=True)
            if transition in WITH_PUBLICATION:
                totals = retained.publish_scores(demo, teacher, portal, trial.course, marks, earlier_review)
            if transition in WITH_HISTORY:
                final_export = retained.latest_work(teacher, trial, before, recipients, retries)
                assert final_export != prior_export
    restored = cli(after, "backup", "--destination", backups)
    if transition in WITH_HISTORY:
        assert restored["snapshot_id"] != snapshot["snapshot_id"]
        stale = subprocess.run([
            *recovery, "rehearse-restore", snapshot["archive"], "--sha256", snapshot["sha256"],
            "--compare-data-root", root / "data"], env=env, cwd=root, timeout=120, capture_output=True)
        assert stale.returncode == 1 and not stale.stderr
        assert json.loads(stale.stdout)["error"] == "student_publication_mismatch"
        print("Offline restore · pre-switch snapshot rejected after grading and publication changed", flush=True)
    comparison = json.loads(subprocess.check_output([
        *recovery, "rehearse-restore",
        restored["archive"], "--sha256", restored["sha256"], "--compare-data-root", root / "data"],
        env=env, cwd=root, timeout=120))
    assert comparison["ok"] and comparison["result"]["offline_checks_passed"]
    if transition in WITH_BATCH:
        # A real restore requires the original absolute path. Only move the
        # stopped, synthetic data tree within this test's TemporaryDirectory.
        data = root / "data"
        assert stage.name.startswith("ag-setup-") and data.resolve(strict=True) == stage / "server/data"
        reference = data.rename(stage / "before-restore")
        activated = json.loads(subprocess.check_output([
            *recovery, "restore",
            restored["archive"], "--sha256", restored["sha256"], "--compare-data-root", reference,
            "--target", data], env=env, cwd=root, timeout=120))
        assert activated["ok"] and activated["result"]["restored"]
        assert activated["result"]["snapshot_id"] == comparison["result"]["snapshot_id"]
        assert activated["result"]["checks"]["identity_history_compared"]
        with running(after):
            if transition in WITH_VENDOR:
                _installed_vendor(root, updated=True)
                print("Restored HTTPS · packaged and loaded Next.js semver 7.8.6 after data restore", flush=True)
            portal, _ = _login(demo, web, student, trial.pin)
            if transition in WITH_GUIDED:
                _guided_assets(root, portal, enabled=True, practice=True if transition in WEB_RELEASES else None,
                               coaching=True if transition in WITH_COACHING else None)
                print("Restored HTTPS · same storage, new editor feedback, input comparison and review entry", flush=True)
            assert portal.request(previous)["result"] == original
            assert portal.request(detail)["result"] == published
            original_student = portal
            if draft:
                _private_draft(portal, trial, expected=draft)
            for key, (pin, path, expected) in recipients.items():
                portal, _ = _login(demo, web, key, pin)
                if transition in SEMESTER:
                    retained.verify_student(portal, trial.course, key, marks["publication_id"])
                if transition in WITH_PUBLICATION:
                    retained.verify_merged(portal, trial.course, key, totals)
                if draft:
                    _private_draft(portal, trial, peer=True)
                assert portal.request(path)["result"] == expected
                portal.request(detail, expected=(404,))
                if transition in WITH_FOLLOWUP:
                    latest = retries[key]
                    assert portal.request(base + "/submissions/" + latest["submission_id"])["result"] == latest
                    other = retries["990003" if key == "990002" else "990002"]
                    portal.request(base + "/submissions/" + other["submission_id"], expected=(404,))
            if transition in WITH_FOLLOWUP:
                teacher, _ = _teacher(demo, trial, web)
                if transition in SEMESTER:
                    retained.verify_after_upgrade(teacher, original_student, trial.course, marks, restored=True)
                if transition in WITH_PUBLICATION:
                    retained.verify_merged(original_student, trial.course, student, totals)
                    retained.verify_notes(teacher, trial.course, totals)
                    if transition in WITH_HISTORY:
                        assert retained.latest_work(teacher, trial, before, recipients, retries) == final_export
                    print("Restored HTTPS · all three grade rows, original zero vs blank, private notes and merged scores",
                          flush=True)
                if transition in WITH_COACHING:
                    _coaching(teacher, api_route)
                _followup(teacher, trial, recipients, retries, note, saved_group=transition in WITH_BULK)
                if transition in WITH_OPENING:
                    _opening_class(teacher, original_student, trial, prior_files, readiness=transition in WITH_READINESS)
                    if transition in WITH_DELIVERY:
                        _delivery_check(demo, teacher, original_student, trial, updated=True,
                                        bulk=transition in WITH_BULK, points=points,
                                        feedback=transition in WITH_FEEDBACK, bicycle=transition in SOURCES)
                        if points:
                            _saved_assignment(original_student, trial, saved_assignment, shared=True, draft=draft)
                    if transition in WITH_READINESS:
                        _browser_readiness(teacher, original_student, trial, enabled=True)
                        print("Restored HTTPS · both roster groups and browser permissions verified", flush=True)
                    print("Restored HTTPS · roster, invitation, assignment, grading material and scores verified",
                          flush=True)
                print("Restored HTTPS · both corrected submissions and their linked comparisons verified", flush=True)
                if transition in WITH_COHORT:
                    _cohort_after_restore(demo, after, stage, teacher, trial, web, api, recipients, retries, api_route)
        print("Restored HTTPS · four original submissions, individual note and two batch acknowledgements intact",
              flush=True)
    if comparator:
        restored = _compare_receipt(comparator, root, edition, candidate, "restored", transition)
        if restored != compared:
            pytest.fail("Restored and upgraded installation reports differ", pytrace=False)
    print(f"{transition} · {edition} · unchanged DB · repeat no-op · MFA · 60 → 100 · confirmed feedback · backup")
    if output is not None:
        return output, _verified_comparison(comparator, edition, transition, compared, restored)


def _followup(teacher, trial, recipients, retries, personal, *, saved_group=False):
    from test_python_batch_capacity import _followup_page

    assert "results.guidance.followup" in teacher.request("/instructor/api/v1/bootstrap")["capabilities"]
    expected = {"990001": (trial.final, personal["acknowledged_at"], None)}
    for key, (_, _, record) in recipients.items():
        expected[key] = (record["submission_id"], record["instructor_guidance"]["acknowledged_at"],
                         retries.get(key, {}).get("submission_id"))
    _followup_page(teacher, trial, expected)
    _followup_page(teacher, trial, {key: value for key, value in expected.items() if not value[2]}, "waiting")
    _followup_page(teacher, trial, {}, "unconfirmed")
    if saved_group:
        _saved_group(teacher, trial, recipients, retries)


def _saved_group(teacher, trial, recipients, retries):
    """A fresh login must recover the original .24 group without a stale session URL."""
    route = f"/courses/{trial.course}/instructor/submissions"
    history = route + "/guidance-followup?" + urlencode(dict(assignment_id=trial.assignment, view="groups"))
    listing = teacher.request(history).decode()
    links = re.findall(r'href="([^"]+)" data-testid="followup-reopen"', listing)
    if len(links) != 1 or "테스트 3 · 실패 · 2명 변화 보기" not in listing or _PRIVATE in listing:
        pytest.fail("Missing saved pre-upgrade feedback group")
    target = _group_url(links[0], route, trial)
    body = teacher.request(target).decode()
    rows = re.findall(r'<article [^>]*data-testid="followup-row"[^>]*>.*?</article>', body, re.S)
    if len(rows) != len(recipients) or _PRIVATE in body:
        pytest.fail("Unexpected restored feedback recipients")
    for key, (_, _, original) in recipients.items():
        focus = "passed" if key in retries else "waiting"
        first = original["submission_id"]
        required = [f'<h4>{key}</h4>', f'data-focus="{focus}"',
                    f'href="{route}/{first}#submission-guidance"',
                    f'datetime="{original["instructor_guidance"]["acknowledged_at"]}"']
        if key in retries:
            required.append(f'href="{route}/{retries[key]["submission_id"]}/compare/{first}"')
        if not any(all(text in row for text in required) for row in rows):
            pytest.fail("The saved group must compare the original note with its recipient's latest submission")
    print("HTTPS · recovered original cohort and recipient-specific comparisons", flush=True)


def _retry(demo, source, stage, trial, web, api, recipients, key, *, best=None):
    from autograde.platform_bundle import BundleStore

    pin, path, original = recipients[key]
    workshop = source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (workshop / "starter/main.py").read_bytes()}
    solution = (workshop / "instructor/solution.py").read_bytes()
    seat = _connect(demo, starter, web, api, trial.course, key, pin, trial.assignment)
    try:
        assert seat.portal.request(path)["result"] == original
        sid, result = demo["submit"](seat.client, trial.assignment, BundleStore(stage / "batch-client"),
                                     solution + f"\n# retry {key}\n".encode())
        assert result["score"] == 100
        previous = original if best is None else best
        assert result["previous_best"]["submission_id"] == previous["submission_id"]
        assert result["previous_best"]["score"] == previous["result"]["score"]
        latest = seat.portal.request(f"/student/api/course/{trial.course}/submissions/{sid}")["result"]
        assert (latest["student_key"], latest["submission_id"]) == (key, sid)
        assert latest["result"]["score"] == 100 and latest["result"]["source_sha256"] == result["source_sha256"]
        assert "instructor_guidance" not in latest and _PRIVATE not in json.dumps(latest)
        assert seat.portal.request(path)["result"] == original
        return latest
    finally:
        seat.client.request("/v1/sessions/current", method="DELETE", expected=(204,))
        seat.portal.request("/student/api/logout", form=dict(csrf=seat.csrf))


def _prior_submissions(demo, source, stage, teacher, trial, web, api, *, existing=None):
    """Grade two independent wrong answers, optionally reusing restored students."""
    from autograde.platform_bundle import BundleStore

    workshop = source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (workshop / "starter/main.py").read_bytes()}
    partial = (workshop / "instructor/partial.py").read_bytes()
    bundles = BundleStore(stage / "batch-client")
    records = {}
    for number, key in enumerate(("990002", "990003"), 1):
        pin = existing[key][0] if existing is not None else enroll_one(demo, teacher, trial.course, key)
        seat = _connect(demo, starter, web, api, trial.course, key, pin, trial.assignment)
        try:
            label = "repeat" if existing is not None else "sample"
            sid, grade = demo["submit"](seat.client, trial.assignment, bundles,
                                        partial + f"\n# {label} {number}\n".encode())
            path = f"/student/api/course/{trial.course}/submissions/{sid}"
            detail = seat.portal.request(path)["result"]
            assert detail["student_key"] == key and detail["assignment_id"] == trial.assignment
            assert detail["result"]["score"] == grade["score"] == 60
            assert detail["result"]["source_sha256"] == grade["source_sha256"]
            assert "instructor_guidance" not in detail
            records[key] = (pin, path, detail)
        finally:
            seat.client.request("/v1/sessions/current", method="DELETE", expected=(204,))
            seat.portal.request("/student/api/logout", form=dict(csrf=seat.csrf))
    return records


def _batch_feedback(demo, teacher, trial, web, records, api_route, *, cohort=False):
    """Publish via the installed .15 HTTPS review form, then confirm as each owner."""
    assert "results.guidance.batch" in teacher.request("/instructor/api/v1/bootstrap")["capabilities"]
    path = f"/courses/{trial.course}/instructor/submissions/guidance-batch"
    scope = dict(assignment_id=trial.assignment, case_filter="failed:3")
    compose = teacher.request(path + "?" + urlencode(scope))
    picks = dict(re.findall(r'name="(pick_[0-9]+)" value="(bsub_[A-Za-z0-9_-]+)"', compose.decode()))
    assert len(picks) == 2 and set(picks.values()) == {row["submission_id"] for _, _, row in records.values()}
    if cohort:
        reviews = re.findall(r'<a [^>]*href="([^"]+)"[^>]*data-testid="batch-answer"', compose.decode())
        assert sorted(reviews) == sorted(path.removesuffix("/guidance-batch") + "/" + sid for sid in picks.values())
        assert all(b"main.py" in teacher.request(link) for link in reviews)
    message = "31분과 41분의 요금을 비교하세요. " + _PRIVATE + secrets.token_hex(12)
    review = teacher.request(path, form=dict(scope, **picks, csrf=demo["field"](compose, "csrf"),
                                             action="preview", message=message))
    assert b'data-testid="batch-publish"' in review and message.encode() in review
    fields = {name: demo["field"](review, name) for name in ("csrf", "ticket", "message", *scope, *picks)}
    assert fields["message"] == message
    seats = {}
    for key, (pin, detail, expected) in records.items():
        portal, _ = _login(demo, web, key, pin)
        assert portal.request(detail)["result"] == expected  # Preview never writes.
        csrf = portal.request(f"/student/api/course/{trial.course}")["result"]["csrf"]
        seats[key] = SimpleNamespace(portal=portal, course_csrf=csrf)

    fields["action"] = "publish"
    done = teacher.request(path, form=fields, expected=(303,))
    if not done.startswith(path + "?"):
        pytest.fail("The publication did not redirect to a same-course confirmation")
    completion_page = teacher.request(done)
    if "2명에게 개별 공개".encode() not in completion_page:
        pytest.fail("The publication did not confirm exactly two recipients")
    for key, seat in seats.items():
        pin, detail, expected = records[key]
        for other, (_, other_path, _) in records.items():
            if other != key:
                seat.portal.request(other_path, expected=(404,))
        current = seat.portal.request(detail)["result"]
        note = current.pop("instructor_guidance")
        assert current == expected and note["message"] == message
        assert note["revision"] == 1 and note["acknowledged_at"] is None
        receipt = _acknowledge(seat, trial.course, expected["submission_id"], 1)
        confirmed = receipt["instructor_guidance"]
        assert confirmed["acknowledged_at"] and confirmed == dict(note, acknowledged_at=confirmed["acknowledged_at"])
        records[key] = pin, detail, dict(expected, instructor_guidance=confirmed)
    teacher.request(path, form=fields, expected=(409,))
    results = teacher.request(api_route)
    assert _PRIVATE not in json.dumps(results)
    for key, (_, detail, expected) in records.items():
        assert seats[key].portal.request(detail)["result"] == expected
        row, = [row for row in results["rows"] if row["student_key"] == key]
        assert row["instructor_guidance"]["acknowledged_at"] == expected["instructor_guidance"]["acknowledged_at"]
    print("Upgraded HTTPS · batch preview, two private acknowledgements, cross-student denial and retry", flush=True)
    if cohort:
        return _cohort_link(completion_page, path, trial)


def _cohort_link(receipt, path, trial):
    links = re.findall(r'data-testid="batch-followup"[^>]*href="([^"]+)"', receipt.decode())
    if len(links) != 1:
        pytest.fail("Missing the exact group on the post-upgrade completion page")
    return _group_url(links[0], path.removesuffix("/guidance-batch"), trial)


def _group_url(link, route, trial):
    target = unescape(link)
    parts = urlsplit(target)
    params = parse_qs(parts.query, keep_blank_values=True)
    if (parts.scheme or parts.netloc or parts.fragment
            or parts.path != route + "/guidance-followup"
            or set(params) != {"assignment_id", "batch"} or params["assignment_id"] != [trial.assignment]
            or len(params["batch"]) != 1 or not params["batch"][0]):
        pytest.fail("Expected a bounded same-course feedback link")
    return target


def _cohort_after_restore(demo, source, stage, teacher, trial, web, api, recipients, retries, api_route):
    """Distinguish new receipts from old comments on the same restored assignment."""
    records = _prior_submissions(demo, source, stage, teacher, trial, web, api, existing=recipients)
    for key, (_, _, current) in records.items():
        assert current["submission_id"] not in (recipients[key][2]["submission_id"], retries[key]["submission_id"])
    link = _batch_feedback(demo, teacher, trial, web, records, api_route, cohort=True)
    student, _ = _login(demo, web, "990002", records["990002"][0])
    if student.request(link, expected=(303,)) != "/instructor/login":
        pytest.fail("A recipient cannot open the instructor-only group")
    route = f"/courses/{trial.course}/instructor/submissions"

    def check(expected, view=None):
        body = teacher.request(link + ("&view=" + view if view else "")).decode()
        if ('data-testid="batch-followup-summary"' not in body or _PRIVATE in body
                or "<h4>990001</h4>" in body or "extra_minutes" in body):
            pytest.fail("Unexpected group content after restore")
        rows = re.findall(r'<article [^>]*data-testid="followup-row"[^>]*>.*?</article>', body, re.S)
        if len(rows) != len(expected):
            pytest.fail("Unexpected number of recipients in the selected group")
        for key, focus in expected.items():
            matches = [row for row in rows if f"<h4>{key}</h4>" in row]
            current = records[key][2]
            if len(matches) != 1 or not all(value in matches[0] for value in (
                    f'data-focus="{focus}"', f'href="{route}/{current["submission_id"]}#submission-guidance"',
                    f'datetime="{current["instructor_guidance"]["acknowledged_at"]}"')):
                pytest.fail("The group must anchor each student to the new note and exact receipt")
        return rows

    check({"990002": "waiting", "990003": "waiting"})
    check({}, "passed")
    latest = _retry(demo, source, stage, trial, web, api, records, "990002", best=retries["990002"])
    check({"990002": "passed", "990003": "waiting"})
    check({"990003": "waiting"}, "waiting")
    passed, = check({"990002": "passed"}, "passed")
    base = records["990002"][2]["submission_id"]
    compare = f'{route}/{latest["submission_id"]}/compare/{base}'
    if (f'href="{compare}"' not in passed or "#3 · 60점 → #4 · 100점" not in passed or "+40점" not in passed
            or "테스트 3 · 통과" not in passed or b"extra_minutes % 10" not in teacher.request(compare)):
        pytest.fail("The comparison must use attempts three and four of the new recipient")
    old = recipients["990002"]
    # _retry logs the seat out. Verify both older feedback receipts and the
    # latest result from a newly authenticated student's browser.
    student, csrf = _login(demo, web, "990002", records["990002"][0])
    try:
        assert student.request(old[1])["result"] == old[2]
        current = records["990002"]
        assert student.request(current[1])["result"] == current[2]
    finally:
        student.request("/student/api/logout", form=dict(csrf=csrf))
    print("Restored HTTPS · new group only · test 3 passed by one · one waiting · exact versions 3 → 4", flush=True)


def _seat_portal(stage, web, trial, student, message):
    """A live .14 bundle must mask the tab that still displays pre-upgrade feedback."""
    from playwright.sync_api import expect, sync_playwright
    from python_web_classroom import _seat_login
    from seat_browser import certificate_flag

    origin = web.public_base_url
    flag = certificate_flag(SimpleNamespace(ca_path=stage / "ca.pem"), origin)
    url = f"{origin}/app/student?course_key={trial.course}&view=scores&assignment={trial.assignment}"
    report = f"/student/api/course/{trial.course}/submissions/{trial.final}"
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", args=[flag]) as browser:
        with browser.new_context(locale="ko-KR", service_workers="block") as ctx:
            ctx.set_default_timeout(20_000)
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda r: r.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            first = ctx.new_page()
            assert first.goto(url).ok
            with first.expect_response(origin + "/student/api/privacy/dismiss") as dismissal:
                _seat_login(first, student, trial.pin)
            assert dismissal.value.ok
            item = first.locator(f'article[data-score-assignment="{trial.assignment}"]')
            expect(item.locator("dd").nth(0)).to_have_text("100 / 100점")
            expect(item.locator("dd").nth(1)).to_have_text("60 / 100점")
            panel = item.locator('[data-guidance="current"]')
            expect(panel).to_contain_text("확인한 교수자 피드백")
            panel.locator("[data-guidance-open]").click()
            note = panel.locator("[data-guidance-message]")
            expect(note).to_be_visible()
            assert note.evaluate("(el, expected) => el.textContent === expected", message)
            expect(panel.locator("[data-guidance-ack]")).to_have_count(0)

            other = ctx.new_page()
            assert other.goto(url).ok
            expect(other.locator("article[data-score-assignment]")).to_be_visible()
            with other.expect_response(origin + "/student/api/logout") as result:
                other.get_by_role("button", name="로그아웃", exact=True).click()
            assert result.value.ok and result.value.json()["result"]["authenticated"] is False
            expect(other.locator("form input[name=student_key]")).to_be_visible()
            first.bring_to_front()
            expect(first.get_by_test_id("logout-other-session-ended")).to_be_visible()
            expect(item).to_have_count(0)
            assert first.evaluate("async path => (await fetch(path)).status", report) == 401
            assert not errors
    print("Installed Chrome · existing student grades and feedback restored · both tabs signed out", flush=True)
