"""Build detached browser notice evidence for the immutable R10.49.24 faculty ZIP.

The two runtime pages and their notices came from R10.49.22-r2 unchanged.
Keep that historical inventory intact. Recheck the actual pages in this release
and bind the result to this ZIP, without running or copying any lesson code.
"""
from hashlib import sha256
from io import BytesIO
import json
from zipfile import BadZipFile, ZipFile

from . import build_cohort_portable as kit
from . import build_faculty_start as hub
from . import faculty_browser_evidence as browser


RELEASE = "R10.49.24"
BASE_RELEASE = "R10.49.22-r2"
NOTICES = "Browser-Notices.zip"
UNCHANGED = ("practice.html", "MAKE-LESSON.html", NOTICES, "opening.html", "walkthrough.html")
# These two entries were replaced by the new instructions and feedback link.
# Reconstruct only the previous file list, not the previous ZIP or its pages.
_BASE_REPLACED = {
    kit.README: "04e919c30e13285e169b0935400256b49a64c7e8d28db72d399d6d6c9393f73a",
    kit.START: "00276e15ef9b61027a8a2e03e262e2f39e5e8aa0b2a5dd4ba9b762276f49f5c4",
}
_BASE_MANIFEST_SHA256 = "475cb22bfec6083e2c7a35f2514709166a1e6f99acbf5dd4823f79295cc8086e"


def _digest(data):
    return sha256(data).hexdigest()


def _pages(raw):
    names = {*UNCHANGED, kit.START, kit.README, kit.SUMS, kit.GUIDE}
    try:
        with ZipFile(BytesIO(raw)) as archive:
            if (len(archive.infolist()) != len(names) or set(archive.namelist()) != names
                    or any(item.file_size > 20 << 20 for item in archive.infolist())):
                raise ValueError("교수자용 시연 ZIP의 파일 구성을 확인하세요.")
            pages = {name: archive.read(name) for name in names}
    except BadZipFile as exc:
        raise ValueError("교수자용 시연 ZIP을 읽을 수 없습니다.") from exc
    if pages.pop(kit.SUMS) != kit._manifest(pages) or _digest(pages[kit.GUIDE]) != kit.FEEDBACK:
        raise ValueError("시연 파일 목록과 이번 판의 피드백 자료를 확인하세요.")
    previous = {**_BASE_REPLACED, **{name: _digest(pages[name]) for name in UNCHANGED}}
    manifest = "".join(f"{previous[name]}  {name}\n" for name in sorted(previous)).encode()
    if _digest(manifest) != _BASE_MANIFEST_SHA256:
        raise ValueError("이전 판에서 유지한 브라우저 자료와 고지가 일치하지 않습니다.")
    return pages


def index_bytes(portable: bytes) -> bytes:
    """Validate the exact reviewed input before interpreting any archive contents."""
    if (type(portable) is not bytes or not 0 < len(portable) <= 24 << 20
            or _digest(portable) != hub.PORTABLE_SHA or kit.NAME != hub.PORTABLE):
        raise ValueError("검증된 R10.49.24 교수자용 시연 ZIP을 확인하세요.")
    pages = _pages(portable)
    # Recompute the 5 components and 14 notices using both independent HTML
    # payloads. The original notice ZIP is deterministic (stored, no deflate).
    regenerated = browser.evidence(pages, release=BASE_RELEASE)
    if regenerated != pages[NOTICES]:
        raise ValueError("두 HTML에서 다시 확인한 고지 내용이 보관된 원문과 다릅니다.")
    with ZipFile(BytesIO(regenerated)) as notices:
        original = notices.read("inventory.json")
    report = json.loads(original)
    if (report["release"] != BASE_RELEASE or len(report["notices"]) != 14
            or len(report["components"]) != 5 or len(report["pages"]) != 2):
        raise ValueError("브라우저 실행 자료의 출처와 고지 항목을 확인하세요.")
    basis = dict(
        release=report["release"], distribution=report["distribution"],
        distribution_sha256=kit.BASE, manifest_sha256=_BASE_MANIFEST_SHA256,
        unchanged_files=list(UNCHANGED), archive=NOTICES, archive_sha256=_digest(regenerated),
        inventory="inventory.json", inventory_sha256=_digest(original),
    )
    report.update(
        schema="autograde.cohort-notices.v1", release=RELEASE,
        distribution=kit.NAME, distribution_sha256=hub.PORTABLE_SHA, basis=basis,
        explanation="원본 고지 목록의 R10.49.22-r2는 자료를 처음 묶은 판입니다. "
                    "R10.49.24의 실습·출제 화면에서 실행 자료 5개와 고지 14건을 다시 대조했습니다.",
        status="pending", publisher_verified=False, license_review_complete=False,
        production_approved=False, full_sbom=False, independent_binary_versions_confirmed=False,
    )
    return (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
