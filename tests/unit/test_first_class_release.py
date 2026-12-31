"""First-use evidence, release-specific offline instructions and signed catalog inputs."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import re

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu publication requires POSIX", allow_module_level=True)

from scripts import build_guided_delivery as guided, build_publication_handoff as delivery
from scripts import ubuntu_release as releases


TAG = releases.FIRST_CLASS
PROFILE = releases.resolve(TAG)


@pytest.mark.parametrize("field", ["candidate", "revision", "manifests", "archives", "servers",
                                   "installer", "operations", "verification", "evidence"])
def test_only_exact_reviewed_first_class_profile_is_accepted(field):
    value = getattr(PROFILE, field)

    def other(pin):
        return pin[:-1] + ("1" if pin[-1] == "0" else "0")

    if isinstance(value, str):
        altered = other(value)
    else:
        key = next(iter(value))
        altered = {**value, key: other(value[key])}
    with pytest.raises(ValueError):
        replace(PROFILE, **{field: altered}).check_evidence()


@pytest.mark.parametrize("name,key,bad", [
    ("candidate", "scratch_removed", False),
    ("landing", "external_requests", 1),
    ("landing", "purposes", ["fresh"]),
    ("landing", "downloads", 15),
    ("standard", "operator_zip", "google"),
    ("standard", "mfa_verified", False),
    ("standard", "premature_start_blocked", False),
    ("standard", "no_spurious_lock", False),
    ("standard", "first_admin", ["create", "ready"]),
    ("standard", "trial_downloads", 3),
    ("standard", "current", 100),
    ("google", "google_available", False),
    ("google", "roster_activated", 1),
    ("google", "private_column_hidden", False),
    ("google", "distinct_pdfs", 1),
    ("google", "drafts_hidden", False),
    ("google", "second_student_no_submission", False),
    ("google", "prior_best", 60),
    ("google", "trial_kit_sha256", "f" * 64),
])
def test_a_rehashed_failed_test_still_fails_the_release_gate(monkeypatch, name, key, bad):
    file = f"seat153/{name}.json"
    path = releases.ROOT / "docs/testing/assets" / file
    item = json.loads(path.read_bytes())
    assert item[key] != bad
    item[key] = bad
    raw = json.dumps(item).encode()
    read = releases._read
    monkeypatch.setattr(releases, "_read", lambda p, limit: raw if p == path else read(p, limit))
    changed = replace(PROFILE, evidence={**PROFILE.evidence, file: sha256(raw).hexdigest()})
    # Exercise the content checks even if someone updates the catalog hash as well.
    monkeypatch.setattr(releases, "PROFILES", {**releases.PROFILES, TAG: changed})
    with pytest.raises(ValueError):
        changed.check_evidence()


@pytest.mark.parametrize("edition", delivery.EDITIONS)
@pytest.mark.parametrize("arch", delivery.ARCHES)
def test_ubuntu_handout_explains_resume_before_admin_and_exact_class_exercise(edition, arch):
    pins = {
        f"Autograde-Portal-{edition}.zip": PROFILE.archives[edition],
        delivery.installer.NAME: PROFILE.installer,
        delivery.installer.RUNTIME.format(arch): delivery.installer.PINS[arch],
        PROFILE.kit + ".zip": PROFILE.operations,
    }
    page = delivery.render(edition, arch, pins, release=TAG).decode()
    commands = dict(re.findall(r'<code data-step="([^"]+)">([^<]+)</code>', page))
    order = list(commands)
    assert order.index("handover") < order.index("setup-status") < order.index("init-admin") < order.index("start")
    assert commands["setup-status"] == 'python3.12 -ESB scripts/deploy/deploy.py setup-status --profile "$profile"'
    assert ("check-google" in commands) == (edition == "google")
    assert all(name in page and digest in page for name, digest in pins.items())
    assert all(item in page for item in ("create", "resume", "ready", "restore-pending", "service-active",
        "모의 수업 준비 → 모두 받기", "roster.csv", "materials.zip", "grades.xlsx", "개인 확인 문구",
        "990001", "72점", "990002", "98점", "최신 60점", "이전 최고 100점", "미제출", "공용 좌석 교대"))
    assert "출석 열" not in page and "script-src 'none'" in page


def test_first_class_external_identity_accepts_exactly_the_two_new_manifests():
    raw = guided.identity(release=TAG)
    assert sha256(raw).hexdigest() == "31378e5d002249e4cd680d434a7ab1b9ba21d2564d36d592596ffe0b2058b895"
    namespace = {"__name__": "first_identity"}
    exec(compile(raw, "<first-class-installation-identity>", "exec"), namespace)
    assert namespace["_REVIEWED"] == {pin: (TAG, ed) for ed, pin in PROFILE.manifests.items()}


def test_real_classroom_media_matches_frozen_verification_files_without_writing_zips():
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Requires the sealed portal archives and both reviewed offline CPU runtimes")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    ops = delivery.ops
    inputs = (ops.reviewed(media, release=TAG), delivery.installer.build(release=TAG),
              ops.review.first._archive(ops.contents(release=TAG), PROFILE.kit + "/"))
    rows = []
    for arch in delivery.ARCHES:
        runtime = delivery.installer.runtime(media, arch)
        for edition in delivery.EDITIONS:
            rows.append(delivery._assemble(PROFILE, inputs, runtime, edition, arch, None))
        del runtime
    data = dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows)
    raw = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
    assert sha256(raw).hexdigest() == "6e6ffb50e05cf9dc517ffa20b2b1f7c787cc73cd8a5106ee2fa0e9d68c9203f4"
    delivery._approved_files(raw, PROFILE)
    with pytest.raises(ValueError):
        delivery._approved_files(raw.replace(b"standard", b"altered"), PROFILE)
