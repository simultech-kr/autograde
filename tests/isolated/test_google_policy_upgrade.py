r"""Offline SQLite compatibility only. No deployment, provider calls, tokens or ports.

Run from the repository with absolute paths to the original Google archives:

    .cache/asgi-acceptance/bin/python -IB -m pytest -q -p no:cacheprovider \
      tests/isolated/test_google_policy_upgrade.py \
      --upgrade-from-archive /path/R10.49.2/Autograde-Institution-Python.tar.gz \
      --candidate-archive /path/R10.49.3-u1/Autograde-Institution-Python.tar.gz
"""
from dataclasses import asdict
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile


# Match scripts/python_web_rehearsal.py's Google editions, never substitute a source checkout.
ARCHIVES = {
    "old": "066e2ee360423edc060240698ab7d200131c297e6673dd585b788fb30737cce2",
    "new": "2ba39df7ce17e706d025f47dd01efbaea6b601c4586a164f7b0bc89f7237785f",
}
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
WHEEL_HASHES = {
    "old": "5d6220f4dac74a40ff0ab3436ed9dac9300b4677725baed65edfe97853bf6ea9",
    "new": "599bcdd79779617acf4eafe13486e3c9f4970552fd4404a48139fe0f3c41cf52",
}


def _stage(path, edition, folder):
    assert path.is_absolute() and not path.is_symlink() and path.is_file()
    with path.open("rb") as stream:
        data = stream.read((16 << 20) + 1)
    assert sha256(data).hexdigest() == ARCHIVES[edition], f"Wrong {edition} Google archive"
    source = "Autograde-Institution-Python/source/"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as kit:
        manifest = json.load(kit.extractfile(source + ".autograde-source-manifest.json"))
        wheel = kit.extractfile(source + WHEEL).read()
    assert sha256(wheel).hexdigest() == manifest[WHEEL]
    (folder / (edition + ".whl")).write_bytes(wheel)


def _offline(event, args):
    if event.startswith("socket."):
        raise AssertionError("Network operations are forbidden in this rehearsal")


def _phase(phase):
    # Run each read/write cycle with a fresh module cache. The only application
    # code on sys.path must be the wheel actually shipped in this edition.
    sys.addaudithook(_offline)
    edition = "new" if phase == "upgrade" else "old"
    wheel = Path.cwd() / (edition + ".whl")
    if wheel.is_symlink() or sha256(wheel.read_bytes()).hexdigest() != WHEEL_HASHES[edition]:
        raise ValueError("Only the reviewed server wheel may be loaded")
    sys.path.insert(0, str(wheel))
    from autograde.google_membership import GoogleMembership, RegistrationError
    from autograde.institution_plugins import InstitutionPlugins
    from autograde.platform_state import PlatformConflict, PlatformStateStore

    state = PlatformStateStore(Path.cwd() / "synthetic.sqlite3")
    plugins = InstitutionPlugins(state, institution_id="example-campus", configured=True)
    members = GoogleMembership(state)
    course, key, email = "come2201", "0020260001", "learner@example.test"

    def sync():
        members.sync_classroom(course, "classroom-test", "Synthetic class",
                               [{"id": "roster-id", "email": email}], actor="teacher")

    def login(revision, subject="synthetic-subject"):
        return members.authenticate(sub=subject, email=email, email_verified=True,
                                    hd="example.test", expected_revision=revision)

    def expect_denied(status, action):
        try:
            action()
        except RegistrationError as exc:
            assert exc.status == status
        else:
            raise AssertionError("Unexpected membership permission")

    def fingerprint():
        # Compare exact audit timestamps and identity/enrollment rows across
        # processes. Never print the contents or even read password verifiers.
        with state._connection() as db:
            assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            rows = [list(map(tuple, db.execute(query))) for query in (
                "SELECT * FROM google_student_links", "SELECT * FROM google_classrooms",
                "SELECT * FROM google_roster_students", "SELECT * FROM google_classroom_students",
                "SELECT student_key,student_id,verified,active FROM student_accounts",
                "SELECT course_key,student_key,status FROM student_course_registrations",
            )]
        assert all(len(table) == 1 for table in rows)
        return sha256(json.dumps([asdict(plugins.snapshot()), asdict(plugins.flags()), rows],
                                 sort_keys=True).encode()).hexdigest()

    if phase == "original":
        plugins.update(google_login=True, classroom=True, revision=0, actor="first-admin", reauthorize=lambda: None)
        sync()
        preview = members.preview_csv(course, f"student_key,email\n{key},{email}\n".encode(), actor="teacher")
        members.apply_csv(course, preview["change_id"], actor="teacher")
        login(1)
    else:
        assert fingerprint() == sys.stdin.read(), "Previous installation state changed on open"
    if phase == "upgrade":
        assert plugins.flags().ids == ("identity.google_oidc", "integration.google_classroom")
        assert login(1)["student_key"] == key
        plugins.update(google_login=True, classroom=False, revision=1, actor="second-admin", reauthorize=lambda: None)

    revision = 1 if phase == "original" else 2
    selection = plugins.snapshot()
    assert selection.revision == revision and selection.google_students == selection.linked_courses == 1
    assert members.linked_courses([course]) == {"classroom-test": course}
    assert members.overview(course)["matched"] == 1
    account = login(revision)
    assert account["verified"] and account["student_key"] == key and account["login_provider"] == "google"
    assert {c["course_key"] for c in members.members.summary(account) if c["enrolled"]} == {course}
    expect_denied(403, lambda: login(revision, "different-subject"))
    if revision == 2:
        flags = plugins.flags()
        assert flags.ids == ("identity.google_oidc",) and (flags.login_generation, flags.classroom_generation) == (1, 2)
        assert [row["actor"] for row in selection.history] == ["second-admin", "first-admin", "system.install"]
        expect_denied(403, sync)
        expect_denied(409, lambda: login(1))
        try:
            plugins.update(google_login=True, classroom=True, revision=1, actor="stale-admin", reauthorize=lambda: None)
        except PlatformConflict:
            pass
        else:
            raise AssertionError("A stale administrator change was accepted")
    for name, module in sys.modules.copy().items():
        if name == "autograde" or name.startswith("autograde."):
            assert Path(module.__file__).is_relative_to(wheel), "Unexpected application import"
    print(fingerprint())


def test_google_policy_and_membership_across_wheels(request, tmp_path):
    previous = request.config.getoption("--upgrade-from-archive")
    candidate = request.config.getoption("--candidate-archive")
    if not previous or not candidate:
        import pytest
        pytest.skip("Requires both original Google installation archives")
    with tempfile.TemporaryDirectory(dir=tmp_path) as tmp:
        folder = Path(tmp)
        _stage(Path(previous), "old", folder)
        _stage(Path(candidate), "new", folder)
        previous_state = ""
        for phase in ("original", "upgrade", "rollback"):
            result = subprocess.run([sys.executable, "-IB", Path(__file__).resolve(), phase],
                                    cwd=folder, env={"HOME": tmp, "TMPDIR": tmp}, input=previous_state,
                                    text=True, capture_output=True, timeout=45)
            assert result.returncode == 0, (phase, result.stderr)
            current = result.stdout.strip()
            assert len(current) == 64 and len(bytes.fromhex(current)) == 32
            if phase == "rollback":
                assert current == previous_state
            previous_state = current


if __name__ == "__main__" and sys.argv[1:] in (["original"], ["upgrade"], ["rollback"]):
    _phase(sys.argv[1])
