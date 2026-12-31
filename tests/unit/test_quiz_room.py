"""Keep the instructor's first Python class and field measurements on the same build."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import runpy
from zipfile import ZipFile

import pytest

from scripts import build_draft_room as old, build_publication_room as publication
from scripts import build_quiz_room as current, field_briefing as viewer
from scripts.classroom_quiz_policy import QUIZ

helpers = runpy.run_path(str(Path(__file__).with_name("test_transfer_field_briefing.py")))
sample, policy, payload = helpers["sample"], helpers["check_policy"], helpers["payload"]
HERE = Path(current.__file__).parent


@pytest.mark.parametrize("pin,previous_hash", [
    ("a" * 64, "0f86d361e9f3e14edb9349420c12fd37f453657093facc9a33c205f0dd5736bd"),
    (None, "eceb2ccf0b3474ca01198dcdde146fa47285e6202c362dce5ba337953ce4d68d"),
])
def test_two_seat_prompt_preserves_older_release(pin, previous_hash):
    previous = publication.operator_page(release=old.RELEASE, direct_hash=pin)
    assert sha256(previous).hexdigest() == previous_hash
    page = publication.operator_page(release=current.RELEASE, direct_hash=pin)
    policy(page)
    assert current.VERSION == "R10.49.44" and old.VERSION.encode() not in page
    assert current.RELEASE.prior_name == old.NAME and current.RELEASE.prior_kits == old.KITS
    for text in ["최장 연속 통과", "최신 100점, 이전 최고 60점", "미제출", "로그아웃", "임시 서버가 종료됩니다",
                 *QUIZ.values(), "production_approved: false"]:
        assert text.encode() in page
    assert b"localStorage" not in page and b"sessionStorage" not in page
    assert b"Python-Class.html" in current.RELEASE.guide("room")
    assert not any(p.encode() in page for p in viewer.servers(41).values())


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_same_quiz_server_and_correct_cpu_at_all_three_entry_points(arch):
    field = publication.field
    assert field.RELEASES[44] == viewer.servers(44) == QUIZ
    assert current.KITS[arch] != old.KITS[arch]
    for direct in [True, False]:
        code = publication.command(direct=direct, release=current.RELEASE)
        assert current.KITS[arch].encode() in code and old.KITS[arch].encode() not in code
        assert b"autograde-test-44-" in code
    with ZipFile(BytesIO(field.preparation(44, arch=arch))) as kit:
        for key in ("classroom.py", "__main__.py"):
            content = kit.read(key)
            assert field.pack._literal(content, "SERVERS") == QUIZ
            assert field.pack._literal(content, "RUNNER") == publication.RUNNER
        page = kit.read("START.html")
    policy(page)
    config = payload(page, "config")
    assert config["servers"] == QUIZ and config["transfers"] == publication.room.BUNDLES[arch]
    assert config["ubuntu_bundle"] == f"ubuntu-{arch}.zip"
    assert payload(page, "examples") == [] and b"id=\"field-open\"" not in page


def test_bootstrap_distinct_from_delivery_and_prior_class(tmp_path):
    page = current.measurement_page([])
    assert payload(page, "examples") == [] and payload(page, "config")["servers"] == QUIZ
    assert old.VERSION.encode() not in page
    for options in ({}, {"bootstrap": True, "records": [tmp_path]}):
        with pytest.raises(ValueError, match="--bootstrap"):
            current.handoff(tmp_path, tmp_path, tmp_path / "unused", **options)
    with pytest.raises(ValueError, match="승인"):
        current.measurement_page([HERE / "distribution_inputs/classroom-4941/trial41"])
    assert not (tmp_path / "unused").exists()


@pytest.mark.parametrize("wrong", ["server", "workers", "arch", "edition", "duplicate", "truncated", "missing"])
def test_observed_trial_must_match_both_editions_and_two_worker_counts(tmp_path, monkeypatch, wrong):
    folders = [tmp_path.resolve() / workers for workers in ("four", "eight")]
    for index, folder in enumerate(folders):
        workers = (4, 8)[index]
        pins = []
        for edition in ("standard", "google"):
            change = index == 1 and edition == "google"
            record = sample("standard" if change and wrong == "edition" else edition,
                            4 if change and wrong == "workers" else workers,
                            arch="amd64" if change and wrong == "arch" else "arm64",
                            target=41 if change and wrong == "server" else 44)
            data = json.dumps(record).encode()
            pins.append(sha256(data).hexdigest())
            path = folder / edition / "report.json"
            path.parent.mkdir(parents=True)
            path.write_bytes(data[:-1] if change and wrong == "truncated" else data)
        monkeypatch.setitem(current.MEASUREMENTS, tuple(pins), workers)
    with pytest.raises(ValueError):
        current.measurement_page({"duplicate": folders * 2, "missing": folders[:1]}.get(wrong, folders))


def test_measured_and_operator_screens_are_distinct():
    from scripts import ubuntu_arm_field
    rows = [sample(edition, count, target=44)
            for count in (8, 4) for edition in ("google", "standard")]
    page = viewer.render(rows, target=44, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES)
    policy(page)
    assert b"R10.49.43" not in page and b"R10.49.41" not in page
    assert b'id="observations"' not in page and b'href="START.html#field"' in page
    assert b'<strong id="firstMax">' in page and b'<b id="first95">' in page
    assert payload(page, "examples") == [rows[3], rows[1], rows[2], rows[0]]
    for bad in ([rows[0], rows[0]], [rows[0], {**rows[-1], "python": "3.12.998"}]):
        with pytest.raises(ValueError):
            viewer.render(bad, target=44, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES)
    with pytest.raises(ValueError):
        viewer.render(rows, target=44, baseline=[sample(target=41)],
                      ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES)
