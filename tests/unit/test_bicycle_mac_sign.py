"""Signing guards without a Mac certificate, Apple account or external processes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import plistlib
import stat
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

if sys.version_info < (3, 11):
    pytest.skip("Packaging tools require Python 3.11+", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import bicycle_mac_sign as mac, bicycle_mac_payload as payload, bicycle_mac_records as records
finally:
    sys.path.pop(0)

TEAM = "TESTONLY01"
KEY = "A" * 40


@pytest.fixture(autouse=True)
def no_external_processes(monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", lambda *_a, **_k: pytest.fail("unexpected external process"))


def make(source, entries):
    with ZipFile(source, "w") as archive:
        for name, mode in entries:
            item = ZipInfo(name)
            item.create_system = 3
            item.external_attr = mode << 16
            archive.writestr(item, b"" if name.endswith("/") else b"synthetic")


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(payload, "RELEASES", (payload.RELEASES[0]._replace(files=2, directories=3),))
    monkeypatch.setattr(mac, "EXECUTABLES", {mac.LAUNCHER})
    root = tmp_path.resolve()
    folder = root / "extract"
    folder.mkdir()
    entries = [(mac.APP + suffix + "/", stat.S_IFDIR | 0o700)
               for suffix in ("", "/Contents", "/Contents/MacOS")]
    entries.extend([(mac.APP + "/" + mac.LAUNCHER, stat.S_IFREG | 0o700),
                    (mac.APP + "/Contents/Info.plist", stat.S_IFREG | 0o600)])
    return root / "app.zip", folder, entries


@pytest.mark.parametrize("ticket", [True, False])
def test_bounded_archive_only_accepts_the_requested_stage(fixture, ticket):
    archive, dest, entries = fixture
    if ticket:
        entries.append((mac.APP + "/" + mac.TICKET, stat.S_IFREG | 0o600))
    make(archive, entries)
    with pytest.raises(ValueError):
        mac.extract_candidate(archive, dest, stapled=not ticket)
    assert not list(dest.iterdir())
    app = mac.extract_candidate(archive, dest, stapled=ticket)
    assert (app / mac.LAUNCHER).read_bytes() == b"synthetic"
    assert (app / mac.TICKET).exists() == ticket
    with pytest.raises(ValueError):
        mac.extract_candidate(archive, dest, stapled=ticket)


def test_new_walkthrough_and_old_notary_ticket_have_same_count_but_cannot_swap(fixture, monkeypatch):
    archive, dest, entries = fixture
    old, = payload.RELEASES
    monkeypatch.setattr(payload, "RELEASES", (old, old._replace(files=old.files + 1)))
    for filename, stapled in ((mac.TICKET, False), ("Contents/Python-Class.html", True)):
        make(archive, entries + [(mac.APP + "/" + filename, stat.S_IFREG | 0o600)])
        with pytest.raises(ValueError, match="공증 티켓"):
            mac.extract_candidate(archive, dest, stapled=stapled)
        assert not list(dest.iterdir())


@pytest.mark.parametrize("release", payload.RELEASES, ids=lambda r: r.version)
def test_local_preview_zip_has_the_reviewed_identity_and_checkpoints(release):
    """Read only. Never execute any program or unpack user-controlled files."""
    prefix = "Autograde-Python-Mac-Classroom-" if release.version == "1.13.0" else "Autograde-Python-Bicycle-Mac-"
    folder = prefix + release.version.removesuffix(".0")
    root = Path(__file__).resolve().parents[3] / "output"
    alternate = os.environ.get("AUTOGRADE_TEST_MAC_RELEASES")
    if alternate and (Path(alternate) / folder).is_dir():
        root = Path(alternate)
    preview = root / folder
    if not preview.is_dir():
        pytest.skip("This Mac preview has not been built locally")
    package = preview / "Autograde-Python-Mac-Preview.zip"
    report = json.loads((preview / "CHECK.json").read_bytes())
    assert package.stat().st_size == report["size_bytes"] == release.size
    assert mac.fingerprint(package) == report["sha256"] == release.archive
    assert report["classroom_stages"] == mac.STAGES
    assert report.get("section_stages") == (list(release.section_stages) if release.section_stages else None)
    assert report.get("workbook_stages") == (list(release.workbook_stages) if release.workbook_stages else None)
    assert not report["production_approved"] and not report["notarized"]
    with ZipFile(package) as archive:
        prefix = mac.APP + "/"
        rows = mac._members(archive, False)
        material = ((row.filename.removeprefix(prefix).rstrip("/"), row.external_attr >> 16, archive.read(row))
                    for row in rows if row.filename != prefix)
        exact, normalized, targets = payload._fingerprints(material, records.RECORDS)
        assert (exact, normalized) == (release.original, release.payload)
        assert payload._pin(targets) == payload._TARGETS and len(targets) == mac.NATIVES
        info = plistlib.loads(archive.read(prefix + "Contents/Info.plist"))
        build = json.loads(archive.read(prefix + "Contents/Resources/Build.json"))
        assert info["CFBundleShortVersionString"] == report["version"] == release.version
        assert info["CFBundleVersion"] == report["build_number"] == release.build
        assert build["server"] == report["server"] == release.server
        assert build["faculty_sha256"] == report["faculty_sha256"]
        if release.version == "1.13.0":
            scope = json.loads(archive.read(prefix + "Contents/Resources/ClassroomRuntime.json"))
            assert report["compact"] == scope and scope["version"] == release.version
            assert scope["selected"]["files"] == 846 and scope["omitted"]["files"] == 4975
            assert scope["license_review_complete"] is scope["production_approved"] is False
        if release.version == "1.10.0" or release.workbook_stages:
            content = archive.read(prefix + "Contents/Resources/Python-Class.html")
            assert sha256(content).hexdigest() == build["classroom_tour_sha256"] == report["classroom_tour_sha256"]
        if release.workbook_stages:
            content = archive.read(prefix + "Contents/Resources/Faculty/Workbook-instructor.zip")
            assert sha256(content).hexdigest() == build["workbook_sha256"] == report["workbook_sha256"]


@pytest.mark.parametrize("failure", ["case", "up", "absolute", "backslash", "prefix", "suffix", "group",
                                    "alias", "fifo", "exec", "extra-parent", "script", "mode", "directory"])
def test_member_errors_leave_nothing_written(fixture, failure):
    archive, dest, entries = fixture
    name, mode = entries[-1]
    names = dict(case=entries[-2][0].lower(), up=mac.APP + "/Contents/../out",
                 absolute="/outside", backslash=mac.APP + "/Contents/x\\y",
                 script="Other.app/Contents/MacOS/Run")
    modes = dict(group=stat.S_IFREG | 0o620, alias=stat.S_IFLNK | 0o600, fifo=stat.S_IFIFO | 0o600,
                 exec=stat.S_IFREG | 0o700, mode=stat.S_IFREG | 0o4600)
    entries[-1] = (names.get(failure, name), modes.get(failure, mode))
    if failure == "extra-parent":
        entries[-1] = (mac.APP + "/Contents/Missing/File", mode)
    if failure == "directory":
        entries[0] = (entries[0][0], stat.S_IFLNK | 0o700)
    make(archive, entries)
    if failure == "prefix":
        archive.write_bytes(b"extra" + archive.read_bytes())
    if failure == "suffix":
        archive.write_bytes(archive.read_bytes() + b"extra")
    with pytest.raises(ValueError):
        mac.extract_candidate(archive, dest)
    assert not list(dest.iterdir())


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX-only release workflow")
@pytest.mark.parametrize("failure", ["length", "content", "link"])
def test_only_pinned_original_accepted(fixture, monkeypatch, failure):
    archive, dest, entries = fixture
    make(archive, entries)
    release = payload.RELEASES[0]._replace(size=archive.stat().st_size, archive=mac.fingerprint(archive))
    monkeypatch.setattr(payload, "RELEASES", (release,))
    if failure == "length":
        archive.write_bytes(b"other")
    elif failure == "content":
        archive.write_bytes(b"x" * archive.stat().st_size)
    else:
        alias = archive.parent / "alias.zip"
        alias.symlink_to(archive)
        archive = alias
    with pytest.raises(ValueError):
        mac._pinned_copy(archive, dest)


def test_only_node_has_jit_and_bundle_is_sealed_after_packages(monkeypatch, tmp_path):
    events = []
    monkeypatch.setattr(mac.signing, "sign_native", lambda path, ident, key, rights=None:
                        events.append((path, ident, key, plistlib.loads(rights.read_bytes()) if rights else {})))
    monkeypatch.setattr(records, "refresh", lambda app: events.append("RECORD"))
    names = [mac.NODE, mac.LAUNCHER, "test.so"]
    monkeypatch.setattr(mac, "NATIVES", len(names))
    mac._seal(tmp_path, names, KEY, tmp_path / "node.plist")
    assert events == [
        (tmp_path / mac.NODE, mac._identifier(mac.NODE), KEY, {"com.apple.security.cs.allow-jit": True}),
        (tmp_path / "test.so", mac._identifier("test.so"), KEY, {}),
        "RECORD", (tmp_path, mac.IDENTIFIER, KEY, {})]


@pytest.mark.parametrize("permission", ["get-task-allow", "cs.allow-unsigned-executable-memory",
                                        "cs.disable-executable-page-protection", "cs.disable-library-validation",
                                        "cs.allow-dyld-environment-variables"])
def test_packaged_node_must_shed_each_unnecessary_upstream_entitlement(permission):
    ident = mac._identifier(mac.NODE)
    details = f"Identifier={ident}\nCodeDirectory v=20500 flags=0x10002(adhoc,runtime)\nSignature=adhoc\n"
    rights = dict(mac.signing.JIT)
    mac.signing.check_policy(details, plistlib.dumps(rights), mac.NODE, None, ident, rights)
    rights["com.apple.security." + permission] = True
    with pytest.raises(ValueError, match="권한"):
        mac.signing.check_policy(details, plistlib.dumps(rights), mac.NODE, None, ident, mac.signing.JIT)


@pytest.mark.parametrize("team", ["", None, "team", " ABCDEF1234"])
def test_no_rehearsal_team_at_notary(team, tmp_path):
    with pytest.raises(ValueError, match="Team ID"):
        mac.verify_signed(tmp_path, team)


@pytest.mark.parametrize('protocol', [None, payload.SECTION_STAGES_19, payload.SECTION_STAGES_110])
def test_even_a_success_exit_requires_all_stages_in_order(tmp_path, monkeypatch, protocol):
    expected = list(protocol) if protocol else mac.STAGES
    other = mac.STAGES if protocol else list(payload.SECTION_STAGES_19)

    def run(argv, **kwargs):
        assert argv == [tmp_path / mac.LAUNCHER, "--sections-check" if protocol else "--check"]
        assert set(kwargs["env"]) == {"PATH", "TMPDIR", "HOME", "LANG"}
        return SimpleNamespace(returncode=code, stdout="\n".join(stages))
    monkeypatch.setattr(subprocess, "run", run)
    for code, stages in [(1, expected), (0, ["PASSED"]), (0, expected[:-1] + ["FAIL-GRADER"]),
                         (0, expected[-2:]), (0, expected + ["private user input"]), (0, other)]:
        with pytest.raises(ValueError) as failure:
            mac._classroom(tmp_path, section_stages=protocol)
        assert "private user input" not in str(failure.value)
    code, stages = 0, expected
    assert mac._classroom(tmp_path, section_stages=protocol) == stages


@pytest.mark.parametrize("release", payload.RELEASES, ids=lambda r: r.version)
def test_each_release_requires_its_own_lesson_trace(monkeypatch, tmp_path, release):
    quiz_runs = []
    def run(argv, **kwargs):
        if argv[1] == '-IBS':
            assert argv[0] == tmp_path / "Contents/Resources/Engine/Python/bin/python3"
            assert argv[2].name == "check_mac_quiz.py"
            quiz_runs.append(True)
            return SimpleNamespace(returncode=0, stdout=b"QUIZ_BROWSER_PASS")
        assert argv[1] in ('--check', '--sections-check', '--workbook-check')
        stages = {'--check': mac.STAGES, '--sections-check': section, '--workbook-check': workbook}[argv[1]]
        return SimpleNamespace(returncode=0, stdout='\n'.join(stages))
    monkeypatch.setattr(subprocess, 'run', run)
    early = ['ENGINE', 'FILES', 'PORTAL', 'BROWSER', 'CHECKCOPY', 'CHECKPUBLISH',
             'CHECKRETRY', 'CHECKRESULTS', 'CLEAN', 'PASSED']
    current = early[:6] + ['CHECKRESTORE'] + early[6:]
    expected = {'1.8.0': None, '1.9.0': early, '1.10.0': current, '1.11.0': current, '1.12.0': current, '1.13.0': current}[release.version]
    workbook = ('ENGINE FILES PORTAL BROWSER PREVIEW CHECKDRAFT CHECKGRADE CHECKRESULTS CLEAN PASSED'.split()
                if release.version in ('1.11.0', '1.12.0', '1.13.0') else None)
    for section in [early, current, early[:6] + ['PASSED'], current + ['CHECKRESTORE']]:
        if expected is None or expected == section:
            assert mac._lessons(tmp_path, release) == (mac.STAGES, expected, workbook)
        else:
            with pytest.raises(ValueError, match='점검 실패'):
                mac._lessons(tmp_path, release)
    assert len(quiz_runs) == (1 if release.version in ("1.12.0", "1.13.0") else 0)


def test_workbook_must_run_last_and_cannot_replay_a_previous_mode(monkeypatch, tmp_path):
    workbook = list(payload.WORKBOOK_STAGES_111)
    section = list(payload.SECTION_STAGES_110)
    release = payload.RELEASES[0]._replace(section_stages=tuple(section), workbook_stages=tuple(workbook))
    calls = []

    def run(argv, **kwargs):
        assert argv[0] == tmp_path / mac.LAUNCHER
        calls.append(argv[1])
        result = {"--check": mac.STAGES, "--sections-check": section, "--workbook-check": trace}[argv[1]]
        return SimpleNamespace(returncode=0, stdout="\n".join(result))

    monkeypatch.setattr(subprocess, "run", run)
    for trace in [section, mac.STAGES, workbook[:6] + workbook[7:], workbook[:-2] + ["PASSED"],
                  workbook[:5] + ["FAIL-CHECKDRAFT", "private output"]]:
        calls.clear()
        with pytest.raises(ValueError, match="점검 실패") as exc:
            mac._lessons(tmp_path, release)
        assert "private output" not in str(exc.value)
        assert calls == ["--check", "--sections-check", "--workbook-check"]
    with pytest.raises(ValueError, match="따로 점검"):
        mac._classroom(tmp_path, section_stages=tuple(section), workbook_stages=tuple(workbook))
    trace = workbook
    assert mac._lessons(tmp_path, release) == (mac.STAGES, section, workbook)


@pytest.mark.parametrize("output", [
    [*payload.SECTION_STAGES_19[:6], "FAIL-PRIVATE", *payload.SECTION_STAGES_19[6:]],
    [*payload.SECTION_STAGES_110[:7], "FAIL-CHECKRESTORE", "FAIL-PRIVATE"],
])
def test_missing_restore_check_is_actionable_without_disclosing_output(monkeypatch, tmp_path, output):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=0, stdout="\n".join(output)))
    with pytest.raises(ValueError, match="자동 저장.*CHECKRESTORE") as failure:
        mac._classroom(tmp_path, section_stages=payload.SECTION_STAGES_110)
    assert "PRIVATE" not in str(failure.value) and "CHECKRETRY" not in str(failure.value)


@pytest.mark.parametrize("new", payload.RELEASES[1:], ids=lambda r: r.version)
def test_zip_size_and_digest_from_different_releases_are_rejected(tmp_path, monkeypatch, new):
    archive, dest = tmp_path / 'synthetic.zip', tmp_path / 'stage'
    dest.mkdir()
    make(archive, [('sample', stat.S_IFREG | 0o600)])
    old = payload.RELEASES[0]
    monkeypatch.setattr(payload, 'RELEASES', (old._replace(size=archive.stat().st_size),
                                              new._replace(archive=mac.fingerprint(archive))))
    with pytest.raises(ValueError, match='검증값'):
        mac._pinned_copy(archive, dest)


@pytest.mark.parametrize("key", ["team", "identity", "output"])
def test_no_rehearsal_publication_or_credentials(tmp_path, key):
    with pytest.raises(ValueError, match="리허설"):
        mac.build(tmp_path / "unused", rehearsal=True, **{key: "anything"})


def test_publish_never_replaces_or_partially_writes_a_file(tmp_path):
    source, output = tmp_path / "source.zip", tmp_path / "target.zip"
    source.write_bytes(b"candidate")
    pin = sha256(b"candidate").hexdigest()
    with pytest.raises(ValueError):
        mac._publish(source, output, "0" * 64)
    assert not output.exists()
    mac._publish(source, output, pin)
    source.write_bytes(b"different")
    with pytest.raises(FileExistsError):
        mac._publish(source, output, mac.fingerprint(source))
    assert output.read_bytes() == b"candidate" and set(tmp_path.iterdir()) == {source, output}


@pytest.mark.parametrize("mode", ["success", "sign", "classroom", "verification", "drift", "rehearse", "mismatch"])
@pytest.mark.parametrize("release", payload.RELEASES, ids=lambda r: r.version)
def test_release_uses_the_relocated_copy_and_fails_closed(tmp_path, monkeypatch, mode, release):
    from scripts import build_bicycle_mac
    original = tmp_path / "original.zip"
    original.write_bytes(b"test fixture")
    dest = tmp_path / "output.zip"
    calls = []
    monkeypatch.setattr(mac.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(mac.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(mac.platform, "mac_ver", lambda: ("15.0",))
    monkeypatch.setattr(mac.sys, "version_info", (3, 12))
    monkeypatch.setattr(mac.os, "geteuid", lambda: 501, raising=False)
    monkeypatch.setattr(mac.signing, "_identity", lambda t,k: calls.append("identity"))
    monkeypatch.setattr(mac.signing, "_run", lambda *a: None)
    monkeypatch.setattr(mac, "_pinned_copy", lambda *_: (original, release))
    monkeypatch.setattr(mac, "extract_candidate", lambda archive,folder: folder / mac.APP)
    monkeypatch.setattr(payload, "identify", lambda *a, **kw: (release, [mac.NODE, mac.LAUNCHER]))
    def seal(*args):
        calls.append("seal")
        if mode == "sign":
            raise ValueError("failed to sign")

    def move(app, work):
        candidate = work / "candidate.zip"
        candidate.write_bytes(b"sealed")
        return candidate, work / "relocated"

    def verify(app, team):
        assert team == TEAM and app.name == "relocated"
        calls.append("verify")
        if mode == "verification" and calls.count("verify") > 1:
            return {"changed": True}
        return {"production_approved": False, "source_sha256": "wrong" if mode == "mismatch" else release.archive}

    def check(app, *, section_stages=None, workbook_stages=None):
        calls.append("workbook" if workbook_stages else "sections" if section_stages else "check")
        assert app.name == "relocated"
        # For 1.11, make the third check fail after the previous two succeeded.
        if mode == "classroom" and (not release.workbook_stages or workbook_stages):
            raise ValueError("failed to grade")
        if mode == "drift":
            (app.parent / "candidate.zip").write_bytes(b"changed")
        return list(workbook_stages or section_stages or mac.STAGES)
    monkeypatch.setattr(mac, "_seal", seal)
    monkeypatch.setattr(mac, "_pack_and_move", move)
    monkeypatch.setattr(mac, "verify_signed", verify)
    monkeypatch.setattr(mac, "_classroom", check)
    def check_quiz(resources, cwd, env):
        assert resources == cwd / "relocated" / "Contents/Resources"
        assert set(env) == {"HOME", "TMPDIR", "PATH", "LANG"}
        calls.append("quiz")
    monkeypatch.setattr(build_bicycle_mac, "_quiz_trial", check_quiz)
    monkeypatch.setattr(mac, "_inspect", lambda *_: dict(release.info(), signature="ad-hoc", production_approved=False))
    expected = list(release.section_stages) if release.section_stages else None
    workbook = list(release.workbook_stages) if release.workbook_stages else None
    monkeypatch.setattr(mac, "_exercise_node", lambda *_: (mac.STAGES, expected, workbook))
    if mode == "rehearse":
        result = mac.build(original, rehearsal=True)
        assert result["rehearsal"] and not result["full_signed_classroom"] and not result["exported"]
        assert result["node_workbook_stages"] == workbook
        assert result["node_quiz_browser_checked"] == (release.version in ("1.12.0", "1.13.0"))
        assert not dest.exists() and calls == ["seal"]
    elif mode == "success":
        result = mac.build(original, rehearsal=False, identity=KEY, team=TEAM, output=dest)
        assert result["full_signed_classroom"] and result["exported"] and not result["notarized"]
        assert calls == (["identity", "seal", "verify", "check"] + (["sections"] if expected else [])
                         + (["workbook"] if workbook else []) + (["quiz"] if release.quiz_classroom else []) + ["verify"])
        assert result["quiz_browser_checked"] == (release.version in ("1.12.0", "1.13.0"))
        assert result["section_stages"] == expected
        assert result["workbook_stages"] == workbook
        assert not result["production_approved"] and dest.read_bytes() == b"sealed"
    else:
        with pytest.raises(ValueError):
            mac.build(original, rehearsal=False, identity=KEY, team=TEAM, output=dest)
        assert not dest.exists()
        if mode == "classroom" and release.workbook_stages:
            assert calls[-3:] == ["check", "sections", "workbook"]
    assert original.read_bytes() == b"test fixture"


@pytest.mark.parametrize("release", payload.RELEASES, ids=lambda r: r.version)
@pytest.mark.parametrize("identity,tool", [(True,True), (True,False), (False,True), (False,False)])
def test_preflight_counts_only_valid_identities_and_never_leaks_keychain_labels(monkeypatch, identity, tool, tmp_path, release):
    def run(command, *args):
        if command == "/usr/bin/security":
            other = '1) ' + '0' * 40 + ' "Apple Development: Secret (ABCDEFGHI0)"\n'
            valid = '2) ' + KEY + ' "Developer ID Application: Private Name (' + TEAM + ')"\n'
            return SimpleNamespace(stdout=(other + (valid if identity else "")).encode())
        if command == "/usr/bin/xcrun":
            if not tool and args[-1] == "stapler":
                raise ValueError("missing tool")
            return SimpleNamespace(stdout=b"ok")
        assert command == "/usr/bin/codesign" and args[0] in ("--verify", "--display")
        return SimpleNamespace(stdout=plistlib.dumps({"com.apple.security.get-task-allow": True}))
    monkeypatch.setattr(mac, "_host", lambda: None)
    monkeypatch.setattr(mac, "_pinned_copy", lambda *_: (tmp_path / "app.zip", release))
    monkeypatch.setattr(mac, "extract_candidate", lambda *_: tmp_path)
    monkeypatch.setattr(payload, "identify", lambda *a, **kw: (release, [mac.NODE]))
    monkeypatch.setattr(mac.signing, "_run", run)
    report = mac.preflight(tmp_path / "source.zip")
    assert {key: report[key] for key in release.info()} == release.info()
    assert report["local_prerequisites_found"] == (identity and tool)
    assert report["developer_id_identities"] == int(identity)
    assert len(report["issues"]) == (not identity) + (not tool)
    assert not report["production_approved"] and not report["submitted"]
    for unsafe in ("Secret", "Private Name", KEY, TEAM):
        assert unsafe not in str(report)


def test_adhoc_notary_refusal_is_actionable(monkeypatch, tmp_path):
    def run(*args):
        return SimpleNamespace(stderr=b"Signature=adhoc\n")
    monkeypatch.setattr(mac.signing, "_run", run)
    with pytest.raises(ValueError, match="임시 서명.*Developer ID"):
        mac.verify_signed(tmp_path, TEAM)
