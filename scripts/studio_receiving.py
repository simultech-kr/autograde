"""Release-specific inputs to build_cohort_receiving.py --bulk.

Bind the new single-page editor and three institution packages. Keep the prior
signed verification logic and the .24 release's reproducible files unchanged.
"""
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

from scripts import build_studio_readiness as readiness, build_studio_restore as restore

RELEASE = "R10.49.25"
EDITOR = "Autograde-Python-Studio.zip"
INSTITUTION = f"Autograde-Python-Institution-{RELEASE}.zip"
COMPARE = f"Autograde-Compare-{RELEASE}.zip"
TOOL = f"Autograde-Verify-{RELEASE}.zip"
BASE = f"operations/{RELEASE}"
EDITOR_PIN = "9f7d56ca1e983578f4a96adf28b8f1d0c9599cc43c8a61bdc77dea089c841a9f"
PACKAGES = {
    EDITOR: ("instructor", "python-tests", 18653969, EDITOR_PIN),
    INSTITUTION: ("institution", BASE, 19780195, "89a347d4b937a7f292e4f4bfdfaf78141c4bd303c1f0874c58db9678947d78e1"),
    COMPARE: ("institution", BASE, 1529969, "bf54f44873714cc31e3aaf40d385a41c6df855e77be70191bac23d20afc96797"),
    readiness.NAME: ("institution", BASE, 487522, readiness.KIT_PIN),
}


def _adapt(text, *changes):
    for old, new, count in changes:
        if text.count(old) != count:
            raise ValueError("기존 수령 도구의 버전과 구성을 확인하세요.")
        text = text.replace(old, new)
    if "R10.49.24" in text or "Python-Portable" in text or "Python-Cohort" in text:
        raise ValueError("이전 판의 수령 자료가 포함되어 있습니다.")
    return text


def screen(template):
    return _adapt(template, ("R10.49.24", RELEASE, 2),
                  ("name.startsWith('Autograde-Python-Portable') ? '교수자용 시연'",
                   f"name === '{EDITOR}' ? '교수자용 편집기'", 1))


def cli(source):
    # Keep the old signature path and its strict role checks byte-for-byte
    # except for the reviewed release and two package names.
    return _adapt(source.decode(), ("R10.49.24", RELEASE, 2),
                  ('f"Autograde-Python-Portable-{RELEASE}.zip"', f'"{EDITOR}"', 1),
                  ("Autograde-Python-Cohort-", "Autograde-Python-Institution-", 1)).encode()


def _guide(source):
    marker = "학교가 별도로 검수한 이 도구와 Python 3.12"
    demo = """**서명 없는 내부 시연**에서 파일 내용만 대조하려면 해당 수령 대상의 ZIP만 `artifacts/`에 모으세요. 아래 예시는 검증 도구 폴더와 `artifacts/`가 같은 위치에 있을 때 사용합니다.

```bash
python3.12 -ISB verification/Autograde-Verify.pyz --contents-only --audience institution --directory artifacts
```

교수자는 `--audience instructor`를 사용합니다. 내용이 일치해도 발행자는 확인되지 않으며 수령 기록이 생성되지 않습니다. 서명이 있는 배포의 검증에 실패했을 때 이 방식으로 대신하지 마세요.

**서명을 포함해 확인하는 경우** """ + marker
    note, = (line for line in source.decode().splitlines() if line.startswith("- `portable-notices.json`"))
    return _adapt(source.decode(),
                  ("Autograde-Python-Portable-R10.49.24.zip", EDITOR, 1),
                  ("R10.49.24", RELEASE, 6), ("Autograde-Python-Cohort-", "Autograde-Python-Institution-", 1),
                  ("`START.html`", "`00-START-HERE.txt`를 읽고 `MAKE-LESSON.html`", 1),
                  (marker, demo, 1),
                  ("check_cohort_restore.py", restore.NAME, 2),
                  (note, "- `studio-notices.json`에는 편집기 한 화면에서 확인한 실행 자료 5개와 고지 14건이 있습니다. "
                   "편집기 ZIP의 `Browser-Notices.zip`에 표시된 `studio-batch-1`은 이 편집기의 고지 목록 버전입니다. "
                   "이 기록은 재배포 권한 승인서가 아닙니다.", 1)).encode()


def index_bytes(editor):
    """Check the exact archive before opening it, then regenerate its single-page notice evidence."""
    from scripts.build_cohort_portable import _manifest
    from scripts.faculty_browser_evidence import studio_evidence

    if type(editor) is not bytes or sha256(editor).hexdigest() != EDITOR_PIN:
        raise ValueError("검토한 교수자 편집기 ZIP을 확인하세요.")
    with ZipFile(BytesIO(editor)) as archive:
        names = ["00-START-HERE.txt", "Browser-Notices.zip", "MAKE-LESSON.html", "SHA256SUMS"]
        if sorted(archive.namelist()) != names:
            raise ValueError("편집기 ZIP의 파일 구성을 확인하세요.")
        pages = {name: archive.read(name) for name in names}
    if pages.pop("SHA256SUMS") != _manifest(pages):
        raise ValueError("편집기 내부 파일의 지문을 확인하세요.")
    notices = studio_evidence(pages["MAKE-LESSON.html"])
    if notices != pages["Browser-Notices.zip"]:
        raise ValueError("교수자 편집기와 동봉한 실행 자료의 고지가 다릅니다.")
    with ZipFile(BytesIO(notices)) as archive:
        original = archive.read("inventory.json")
    report = json.loads(original)
    if (report["distribution"] != EDITOR or report["release"] != "studio-batch-1"
            or len(report["pages"]) != 1 or len(report["components"]) != 5 or len(report["notices"]) != 14):
        raise ValueError("교수자 편집기의 실행 자료와 고지 항목을 확인하세요.")
    basis = dict(release=report["release"], archive="Browser-Notices.zip", archive_sha256=sha256(notices).hexdigest(),
                 inventory="inventory.json", inventory_sha256=sha256(original).hexdigest())
    report.update(schema="autograde.cohort-notices.v1", release=RELEASE, distribution_sha256=EDITOR_PIN,
                  basis=basis, status="pending", publisher_verified=False, production_approved=False,
                  license_review_complete=False)
    return (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def extras(guide, editor):
    return {restore.NAME: restore.render(), "studio-notices.json": index_bytes(editor), "README.md": _guide(guide)}
