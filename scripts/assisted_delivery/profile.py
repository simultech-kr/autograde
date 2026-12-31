"""Bind the reviewed intake implementation to one release without changing older tools."""
from io import BytesIO
import json
from pathlib import Path

from scripts import build_gradebook_delivery as template
from scripts.build_web_maintenance import replace_once
from scripts.portal_update.connection_release import COMMITS as GUIDE_VERSIONS
from scripts.qa_files import _read, _require


def bind(kit, *, counts, catalog_pin, sums_pin, files, notes):
    """Keep the old CLI, output guard and receipt verifier in a per-release namespace."""
    profile = template._private(template, "463917be4e7f5a4338f36727974d9380a496fa0f3df57efd5b5b0565f9207c5f")
    engine, intake = profile._engine, profile.intake
    versions = kit.release.COMMITS
    editions = set(intake.EDITIONS)
    error = "인수 도구의 버전, 설치판별 파일 수와 갱신 자료가 일치하지 않습니다."
    _require(kit.LABEL == versions[2][:12] and versions[1] != versions[2]
             and counts.keys() == editions == kit.release.ARCHIVES.keys()
             and all(type(count) is int and count > 0 for count in counts.values())
             and files.keys() == {kit.NAME, "START.html", "Mac.html", "SHA256SUMS"}
             and files[kit.NAME] == kit.PIN, error)
    intake.RELEASE = kit.LABEL
    intake.REVIEW = "Autograde-Portal-Review-" + intake.RELEASE
    intake.PORTAL = Path(intake.REVIEW, "candidate", "portal")
    intake.MAINTENANCE = kit.FOLDER
    intake.ARCHIVE = kit.FOLDER + ".zip"
    intake.SERVER_PINS = dict(kit.release.ARCHIVES)
    intake.COUNTS = dict(counts)
    intake.CATALOG = profile.CATALOG = catalog_pin
    intake.FILES = profile.FILES = dict(files)
    profile.SUMS = sums_pin
    profile.kit = profile.maintenance.kit = kit
    profile.maintenance.pack = kit.pack
    profile.INSTALLERS = engine.INSTALLERS = dict(kit.release.INSTALLERS)
    profile.FOLDER = engine.FOLDER = "Autograde-Portal-Intake-" + intake.RELEASE

    # The standalone receiver and browser guide must use exactly the same counts
    # as the in-process supplier. Never import or execute modules from the ZIP.
    base_receiver = profile._receiver

    def receiver():
        text = base_receiver().decode()
        before = json.dumps(template.old.COUNTS)
        return replace_once(text, "COUNTS = " + before, "COUNTS = " + json.dumps(intake.COUNTS)).encode()

    def guide(tool_pin, manifest_pin):
        page = profile.guide.render(tool_pin, manifest_pin)
        for position, original in GUIDE_VERSIONS.items():
            page = page.replace(original[:12], versions[position][:12])
        for edition in intake.EDITIONS:
            old, new = template.old.COUNTS[edition], intake.COUNTS[edition]
            page = replace_once(page, f"파일 {old}개가 있어야", f"파일 {new}개가 있어야")
        _require(page.count(intake.ARCHIVE) == 4 and page.count(versions[1][:12]) == 3, error)
        return notes(page).encode()

    def catalog(media):
        raw = engine.catalog(media)
        # Verify both fresh-install trees before committing to the signed order.
        for edition in intake.EDITIONS:
            blob = _read(engine.artifact(media, intake.server(edition)), 16 << 20)
            _require(kit.digest(blob) == profile.INSTALLERS[edition, 2], error)
            entries = intake.installer_reader.verified_server(BytesIO(blob), edition, intake.SERVER_PINS[edition])
            metadata = json.loads(entries["RELEASE.json"])
            _require(len(entries) == intake.COUNTS[edition] and metadata["source_commit"] == versions[2]
                     and metadata["modified"] is False, error)
        return raw

    profile._receiver, profile._guide, profile.catalog = receiver, guide, catalog
    return profile
