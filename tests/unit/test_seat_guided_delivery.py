"""Keep the shared-seat handoff tied to the tested server, lesson and release only."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu delivery tooling", allow_module_level=True)

from scripts import build_guided_delivery as kit, ubuntu_release as releases
from scripts.portal_update import seat_release as update
from scripts.ubuntu_release import BOARD, COURSE, SEAT, resolve


def digest(raw):
    return sha256(raw).hexdigest()


def test_fresh_install_and_seat_update_deliver_the_same_reviewed_server():
    profile = resolve(SEAT)
    profile.check_evidence()
    assert SEAT == "2dd0e0b5835f" and profile.revision == update.COMMITS[2]
    assert profile.servers == update.ARCHIVES
    assert profile.archives == {ed: update.INSTALLERS[ed, 2] for ed in ("standard", "google")}
    assert {"seat148/candidate.json", "seat148/standard.json", "seat148/google.json"} <= profile.evidence.keys()


@pytest.mark.parametrize("key", ["revision", "candidate", "archives", "servers", "manifests", "evidence"])
def test_even_a_change_after_the_displayed_fingerprint_invalidates_the_release(key):
    profile = resolve(SEAT)
    value = getattr(profile, key)

    def altered(pin):
        return pin[:-1] + ("1" if pin[-1] == "0" else "0")

    if isinstance(value, str):
        changed = altered(value)
    else:
        name = "seat148/google.json" if key == "evidence" else "google"
        changed = {**value, name: altered(value[name])}
    with pytest.raises(ValueError):
        replace(profile, **{key: changed}).check_evidence()


@pytest.mark.parametrize("field,bad", [
    ("next_student_submissions", 1), ("next_logout_cleared", 0),
    ("current", 100), ("prior_best", 60), ("private_column_hidden", False),
    ("google_available", True), ("distinct_marks", 1), ("distinct_pdfs", 1),
    ("receipt_restored", False), ("production_approved", True), ("operator_zip", "google"),
])
def test_rehashing_a_failed_seat_check_cannot_authorize_delivery(monkeypatch, field, bad):
    profile = resolve(SEAT)
    name = "seat148/standard.json"
    path = releases.ROOT / "docs/testing/assets" / name
    record = json.loads(path.read_bytes())
    assert record[field] != bad
    record[field] = bad
    raw = json.dumps(record).encode()
    read = releases._read
    monkeypatch.setattr(releases, "_read", lambda file, limit: raw if file == path else read(file, limit))
    with pytest.raises(ValueError):
        replace(profile, evidence={**profile.evidence, name: digest(raw)}).check_evidence()


def test_installation_checker_knows_only_this_release_and_preserves_previous_tools():
    name = "Autograde-Installation-Info.py"
    source = kit.identity(release=SEAT)
    assert digest(source) == kit.SEAT_PINS[name]
    module = {"__name__": "seat_checker"}
    exec(compile(source, name, "exec"), module)
    assert module["_REVIEWED"] == {pin: (SEAT, ed) for ed, pin in resolve(SEAT).manifests.items()}
    assert digest(kit.identity(release=BOARD)) == kit.BOARD_PINS[name]
    assert digest(kit.identity()) == kit.PINS[name]


def payloads(edition, arch, release):
    profile = resolve(release)
    return {
        f"Autograde-Portal-{edition}.zip": profile.archives[edition],
        f"Autograde-Runtime-{arch}.zip": kit.installer.PINS[arch],
        "Autograde-Install.pyz": profile.installer,
        profile.kit + ".zip": profile.operations,
    }


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_shared_seat_lesson_and_operator_steps_are_specific_to_the_selected_kit(edition, arch):
    base = payloads(edition, arch, SEAT)
    pins = base | kit.SEAT_PINS
    original = kit.guided_handout.original.render(edition, arch, base, release=SEAT).decode()
    page = kit.guided_handout.render(edition, arch, pins, release=SEAT).decode()
    lesson = page.split('<section id="lesson"')[1]
    assert lesson == original.split('<section id="lesson"')[1]
    assert all(term in lesson for term in ("공용 좌석 교대", "다음 학생", "이전 최고점"))
    assert SEAT in page and resolve(SEAT).manifests[edition][:16] in page
    assert COURSE not in page and BOARD not in page and "운영 배포를 승인하지 않습니다" in page
    assert ('data-step="check-google"' in page) == (edition == "google")
    assert dict(re.findall(r"<dt>([^<]+)</dt><dd>([0-9a-f]{64})</dd>", page)) == pins
    older = payloads(edition, arch, BOARD) | kit.BOARD_PINS
    assert "공용 좌석 교대" not in kit.guided_handout.render(edition, arch, older, release=BOARD).decode()
    with pytest.raises(ValueError):
        kit.guided_handout.render(edition, arch, older, release=SEAT)


def test_actual_intake_binds_each_guide_and_host_check_to_the_reviewed_archives():
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Reviewed portal archives and independent classroom catalog required")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    files, tools = kit._reviewed(media, release=SEAT)
    assert digest(files["SHA256SUMS"]) == kit.SEAT_CATALOG_PIN
    for earlier in (BOARD, COURSE):
        assert earlier.encode() not in files["Receive.pyz"] + files["RECEIVE.html"] + tools
        assert all(pin.encode() not in files["Receive.pyz"] for pin in resolve(earlier).manifests.values())
    catalog = json.loads(files["delivery.json"])
    rows = catalog["artifacts"]
    assert catalog["production_approved"] is False
    assert len(rows) == 5 and {row["release"] for row in rows} == {SEAT}
    assert rows[-1]["name"] == f"Autograde-Tools-{SEAT}.zip" and rows[-1]["sha256"] == digest(tools)
    by_name = {row["name"]: (row["size"], row["sha256"]) for row in rows[:-1]}
    with ZipFile(BytesIO(tools)) as archive, ZipFile(BytesIO(files["Receive.pyz"])) as receiver:
        assert {name: digest(archive.read(name)) for name in kit.client.ADDONS} == kit.SEAT_PINS
        assert receiver.read("operations_identity.py") == kit.identity(release=SEAT)
        host = {"__name__": "seat_host"}
        exec(compile(archive.read("ubuntu_course_preflight.py"), "host", "exec"), host)
        assert host["RELEASE"] == SEAT
        assert host["KITS"] == {pair: by_name[f"Autograde-Classroom-{SEAT}-{choice}.zip"]
                                for choice, pair in kit.client.PROFILES.items()}
        for choice, (edition, arch) in kit.client.PROFILES.items():
            pins = payloads(edition, arch, SEAT) | kit.SEAT_PINS
            assert archive.read(f"START-{choice}.html") == kit.guided_handout.render(
                edition, arch, pins, release=SEAT)
