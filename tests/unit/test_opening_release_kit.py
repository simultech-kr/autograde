"""The local evaluation bundle includes only pinned editions and a private-data-free summary."""
import hashlib
import json
import runpy
from zipfile import ZipFile

import pytest

from scripts import build_python_opening_update as release


def test_readiness_preparer_recognizes_only_21_and_22(tmp_path):
    path = tmp_path / 'prepare.py'
    path.write_bytes(release.readiness_update.source())
    kit = runpy.run_path(str(path))
    assert kit['TARGETS'] == {22: release.readiness_update.READINESS}
    assert kit['TRANSITIONS'] == {22: 'course-readiness-r10.49.21-r10.49.22'}
    assert kit['MANIFESTS'] == {
        **{key: value for key, value in release.update.MANIFESTS.items() if value[1] == 21},
        **release.readiness_update.MANIFESTS,
    }
    assert sorted(kit['MANIFESTS'].values()) == [('google', 21), ('google', 22), ('standard', 21), ('standard', 22)]


def test_readiness_rejects_template_drift(tmp_path, monkeypatch):
    unrelated = tmp_path / 'generator.py'
    unrelated.write_bytes(release.readiness_update.TEMPLATE.read_bytes() + b'\n')
    monkeypatch.setattr(release.readiness_update, 'TEMPLATE', unrelated)
    with pytest.raises(ValueError, match='원본'):
        release.readiness_update.source()


def test_readiness_packages_only_matching_new_measurements(inputs, monkeypatch):
    output = inputs / 'readiness.zip'
    with pytest.raises(ValueError, match='SHA-256'):
        release.build(inputs, output, readiness=True)
    for edition in release.EDITIONS:
        kit = inputs / f'{edition}.tar.gz'
        payload = b'new-ready-' + kit.read_bytes()
        kit.write_bytes(payload)
        monkeypatch.setitem(release.readiness_update.READINESS, edition, hashlib.sha256(payload).hexdigest())
    with pytest.raises(ValueError, match='신규 설치'):
        release.build(inputs, output, readiness=True)
    for edition in release.EDITIONS:
        report = inputs / f'verify-{edition}.json'
        content = json.loads(report.read_bytes())
        content['kit_sha256'] = release.readiness_update.READINESS[edition]
        report.write_text(json.dumps(content))
    digest = release.build(inputs, output, readiness=True)
    assert digest == release.build(inputs, output, check=True, readiness=True)
    with ZipFile(output) as z:
        assert z.read('prepare.py') == release.readiness_update.source()
        assert 'R10.49.22' in z.read('README.md').decode()
        assert b'private-record' not in z.read('fresh-install.json')


@pytest.fixture()
def inputs(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for edition in release.EDITIONS:
        data = edition.encode()
        pin = hashlib.sha256(data).hexdigest()
        monkeypatch.setitem(release.update.OPENING, edition, pin)
        (root / f"{edition}.tar.gz").write_bytes(data)
        cap = dict(students=20, workers=8, web_submissions=40, portal_results=40, previous_verified=20,
                   verified_logouts=20, improved=10, regressed=10, practice_downloads=20, ide_claims=0,
                   cross_student_denials=1, first_visible_seconds={"p95": 10}, final_visible_seconds={"p95": 10},
                   restore=dict(verified_latest=20, stale_denied=1, other_student_denied=1),
                   guidance=dict(acknowledged=20, retained=20, other_student_denied=1))
        raw = dict(schema="autograde.institution-rehearsal.v1", synthetic=True, production_approved=False,
                   os="Darwin", arch="arm64", image_platform="linux/arm64", kit_sha256=pin, runner_sha256=release.RUNNER,
                   passed=True, internal_note="private-record", runs=[dict(scenario="fresh", passed=True,
                   checks={k: True for k in release.REQUIRED}, web_capacity=cap)])
        (root / f"verify-{edition}.json").write_text(json.dumps(raw))
    return root


def test_verified_bundle_is_reproducible_and_does_not_overwrite(inputs):
    path = inputs / "delivery.zip"
    digest = release.build(inputs, path)
    assert digest == release.build(inputs, path, check=True) == release.build(inputs, inputs / "second.zip")
    with pytest.raises(FileExistsError):
        release.build(inputs, path)
    with ZipFile(path) as package:
        assert package.testzip() is None
        assert b"private-record" not in package.read("fresh-install.json")
        assert all(not row["production_approved"] for row in json.loads(package.read("fresh-install.json")))
        for line in package.read("SHA256SUMS").decode().splitlines():
            expected, name = line.split("  ")
            assert hashlib.sha256(package.read(name)).hexdigest() == expected
    with ZipFile(path, "a") as package:
        package.writestr("extra", "unexpected file")
    with pytest.raises(ValueError):
        release.build(inputs, path, check=True)


@pytest.mark.parametrize("part", ["kit", "edition", "checks", "missing", "restore", "time", "live"])
def test_stops_before_writing_on_wrong_or_incomplete_evidence(inputs, part):
    path = inputs / "delivery.zip"
    source = inputs / "verify-google.json"
    report = json.loads(source.read_text())
    run = report["runs"][0]
    if part == "kit":
        (inputs / "google.tar.gz").write_bytes(b"changed")
    if part == "edition":
        report["kit_sha256"] = release.update.OPENING["standard"]
    if part == "checks":
        run["checks"]["scores"] = False
    if part == "missing":
        del run["checks"]["scores"]
    if part == "restore":
        run["web_capacity"]["restore"]["verified_latest"] = 19
    if part == "time":
        run["web_capacity"]["first_visible_seconds"]["p95"] = float("nan")
    if part == "live":
        report["synthetic"] = False
    source.write_text(json.dumps(report))
    with pytest.raises(ValueError):
        release.build(inputs, path)
    assert not path.exists()


def test_rehearsal_evidence_is_private_repeatable_and_separate_from_prior_kits(inputs, monkeypatch):
    from scripts import build_python_trial_evidence as trial

    dest = inputs / 'review'
    with pytest.raises(ValueError, match='SHA-256'):
        trial.build(inputs, dest)
    assert not dest.exists()
    monkeypatch.setattr(trial, 'KITS', release.update.OPENING)
    trial.build(inputs, dest)
    trial.build(inputs, dest, check=True)
    assert set(p.name for p in dest.iterdir()) == {
        'README.md', 'fresh-install.json', 'SHA256SUMS', 'standard.tar.gz', 'google.tar.gz',
    }
    data = (dest / 'fresh-install.json').read_bytes()
    record = json.loads(data)
    assert record['production_approved'] is False and b'private-record' not in data
    assert [r['edition'] for r in record['runs']] == ['standard', 'google']
    assert all(r['latest_answers_restored'] == 20 for r in record['runs'])
    with pytest.raises(FileExistsError):
        trial.build(inputs, dest)
    (dest / 'google.tar.gz').write_bytes(b'changed')
    with pytest.raises(ValueError, match='내용'):
        trial.build(inputs, dest, check=True)
    (dest / 'unexpected.json').write_text('extra')
    with pytest.raises(ValueError, match='목록'):
        trial.build(inputs, dest, check=True)


def test_rehearsal_does_not_write_before_validating_both_editions(inputs, monkeypatch):
    from scripts import build_python_trial_evidence as trial

    monkeypatch.setattr(trial, 'KITS', release.update.OPENING)
    (inputs / 'verify-google.json').write_bytes((inputs / 'verify-standard.json').read_bytes())
    with pytest.raises(ValueError, match='신규 설치'):
        trial.build(inputs, inputs / 'review')
    assert not (inputs / 'review').exists()


def test_delivery_plan_pins_one_predecessor_and_keeps_old_prepare_intact(tmp_path):
    module = release.readiness_update
    path = tmp_path / 'delivery.py'
    path.write_bytes(module.source(delivery=True))
    tool = runpy.run_path(str(path))
    assert tool['MANIFESTS'] == module.MANIFESTS | module.DELIVERY_MANIFESTS
    assert sorted(tool['MANIFESTS'].values()) == [(name, version) for name in ('google', 'standard')
                                                 for version in (22, 23)]
    assert tool['TARGETS'] == {23: module.DELIVERY}
    assert tool['TRANSITIONS'] == {23: 'student-delivery-r10.49.22-r10.49.23'}
    assert b'R10.49.22~' in path.read_bytes()
    assert b'R10.49.23' not in module.source()


def test_delivery_kit_is_separate_from_trial_and_readiness(inputs, monkeypatch):
    dest = inputs / 'delivery.zip'
    with pytest.raises(ValueError, match='한 개'):
        release.build(inputs, dest, readiness=True, delivery=True)
    with pytest.raises(ValueError, match='SHA-256'):
        release.build(inputs, dest, delivery=True)
    assert not dest.exists()
    monkeypatch.setattr(release.readiness_update, 'DELIVERY', release.update.OPENING)
    assert release.build(inputs, dest, delivery=True) == release.build(inputs, dest, delivery=True, check=True)
    with ZipFile(dest) as z:
        assert z.read('prepare.py') == release.readiness_update.source(delivery=True)
        assert b'private-record' not in z.read('fresh-install.json')
        guide = z.read('README.md').decode()
        for term in ('Python 배포 점검', '배포 전 파일 확인', 'R10.49.22', 'R10.49.23', 'backup', 'restore'):
            assert term in guide


def test_cohort_release_addresses_only_previous_edition_and_never_mixes_bundles(inputs, monkeypatch):
    module = release.readiness_update
    path = inputs / 'cohort.py'
    path.write_bytes(module.source(cohort=True))
    tool = runpy.run_path(str(path))
    assert tool['MANIFESTS'] == module.DELIVERY_MANIFESTS | module.COHORT_MANIFESTS
    assert sorted(tool['MANIFESTS'].values()) == [(name, version) for name in ('google', 'standard')
                                                 for version in (23, 24)]
    assert tool['TARGETS'] == {24: module.COHORT}
    assert tool['TRANSITIONS'] == {24: 'feedback-cohort-r10.49.23-r10.49.24'}
    assert b'R10.49.23~' in path.read_bytes()
    for sha in (*module.COHORT_MANIFESTS, *module.COHORT.values()):
        assert len(bytes.fromhex(sha)) == 32 and sha.encode() not in module.source(delivery=True)
    dest = inputs / 'cohort.zip'
    for extra in ({'delivery': True}, {'readiness': True}):
        with pytest.raises(ValueError, match='한 개'):
            release.build(inputs, dest, cohort=True, **extra)
    with pytest.raises(ValueError, match='한 개'):
        module.source(cohort=True, delivery=True)
    with pytest.raises(ValueError, match='SHA-256'):
        release.build(inputs, dest, cohort=True)
    assert not dest.exists()
    monkeypatch.setattr(module, 'COHORT', release.update.OPENING)
    assert release.build(inputs, dest, cohort=True) == release.build(inputs, dest, cohort=True, check=True)
    with ZipFile(dest) as z:
        assert z.read('prepare.py') == module.source(cohort=True)
        assert b'private-record' not in z.read('fresh-install.json')
        for text in ('내가 보낸 공통 피드백', 'R10.49.23', 'R10.49.24', 'backup', 'restore', '기존'):
            assert text in z.read('README.md').decode()


def test_bulk_editor_installer_matches_its_reports_and_only_the_previous_server(inputs, monkeypatch):
    module = release.readiness_update
    dest = inputs / 'institution.zip'
    for other in ('readiness', 'delivery', 'cohort'):
        with pytest.raises(ValueError, match='한 개'):
            release.build(inputs, dest, bulk=True, **{other: True})
    with pytest.raises(ValueError, match='SHA-256'):
        release.build(inputs, dest, bulk=True)
    assert not dest.exists()
    monkeypatch.setattr(module, 'BULK', release.update.OPENING)
    assert release.build(inputs, dest, bulk=True) == release.build(inputs, dest, bulk=True, check=True)
    with ZipFile(dest) as z:
        assert set(z.namelist()) == {
            'README.md', 'prepare.py', 'fresh-install.json', 'SHA256SUMS',
            'standard/Autograde-Institution-Python.tar.gz', 'google/Autograde-Institution-Python.tar.gz'}
        assert z.read('SHA256SUMS').decode().splitlines() == [
            f'{hashlib.sha256(z.read(name)).hexdigest()}  {name}'
            for name in sorted(set(z.namelist()) - {'SHA256SUMS'})]
        assert b'private-record' not in z.read('fresh-install.json')
        for text in ('교수자 확인', '비공개 4개', '120점', 'R10.49.24', 'R10.49.25', 'backup', 'restore'):
            assert text in z.read('README.md').decode()
        tool = runpy.run_path(z.extract('prepare.py', inputs))
        assert tool['MANIFESTS'] == module.COHORT_MANIFESTS | module.BULK_MANIFESTS
        assert tool['TARGETS'] == {25: module.BULK}
        assert tool['TRANSITIONS'] == {25: module.BULK_TRANSITION}
    (inputs / 'verify-google.json').write_bytes((inputs / 'verify-standard.json').read_bytes())
    with pytest.raises(ValueError, match='신규 설치'):
        release.build(inputs, dest, bulk=True, check=True)

