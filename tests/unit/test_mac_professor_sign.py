"""Trust boundaries between the offline professor package and the setup app."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_sign as sign
finally:
    sys.path.pop(0)


def archive(*members):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for name, value in members:
            z.writestr(name, value)
    return stream.getvalue()


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def package(tmp_path, monkeypatch):
    pyz = b"reviewed content"
    setup = archive((sign.setup.APP + "/Contents/Resources/Trial.pyz", pyz))
    raw = archive((f"mac/Autograde-Python-Classroom-Setup-{sign.LIVE}-arm64.zip", setup),
                  ("START.html", b"teaching materials"), ("../never-write", b"no"))
    path = tmp_path / "professor.zip"
    path.write_bytes(raw)
    monkeypatch.setattr(sign, "LESSON_SIZE", len(raw))
    monkeypatch.setattr(sign, "LESSON_PIN", digest(raw))
    monkeypatch.setattr(sign, "SETUP_PIN", digest(setup))
    monkeypatch.setattr(sign, "INSTALLER_PIN", digest(pyz))
    return path


@pytest.mark.parametrize("fail", [False, True])
def test_lesson_stages_only_the_reviewed_installer_and_cleans_up(package, monkeypatch, fail):
    staged = []
    original = package.read_bytes()

    def build(path, pin, output, *, rehearsal):
        staged.append(path)
        assert list(path.parent.iterdir()) == [path]
        assert path.read_bytes() == b"reviewed content"
        assert digest(path.read_bytes()) == pin and rehearsal
        if fail:
            raise ValueError("failed signing")
        return {"mode": "rehearsal"}

    monkeypatch.setattr(sign, "build", build)
    args = (package, sign.LESSON_PIN, package.with_suffix(".json"))
    if fail:
        with pytest.raises(ValueError, match="failed signing"):
            sign.build_from_lesson(*args, rehearsal=True)
    else:
        assert sign.build_from_lesson(*args, rehearsal=True)["mode"] == "rehearsal"
    assert staged and not staged[0].parent.exists()
    assert package.read_bytes() == original and list(package.parent.iterdir()) == [package]


@pytest.mark.parametrize("error", ["pin", "size", "lesson", "setup", "payload"])
def test_each_layer_must_be_pinned_before_build(package, monkeypatch, error):
    monkeypatch.setattr(sign, "build", lambda *a, **kw: pytest.fail("unreviewed build"))
    pin = sign.LESSON_PIN
    if error == "size":
        package.write_bytes(package.read_bytes()[:-1])
    elif error == "lesson":
        package.write_bytes(package.read_bytes().replace(b"teaching", b"modified"))
    elif error == "pin":
        pin = "0" * 64
    else:
        monkeypatch.setattr(sign, "SETUP_PIN" if error == "setup" else "INSTALLER_PIN", "0" * 64)
    with pytest.raises(ValueError, match="검증값|SHA-256"):
        sign.build_from_lesson(package, pin, package.with_suffix(".json"), rehearsal=True)


def test_duplicate_installers_cannot_be_selected_by_zip_order():
    with pytest.warns(UserWarning, match="Duplicate"):
        data = archive(("a", b"x"), ("a", b"y"))
    with pytest.raises(ValueError, match="설치 파일"):
        sign._pinned_member(data, "a", digest(b"y"))


def test_live_finder_uses_isolated_source_and_rejects_unknown_versions():
    old = sign.setup.VERSION
    with sign._finder(sign.LIVE) as live:
        assert live.VERSION == "10.49.7" and old != live.VERSION
        assert sign._entry("a" * 64, live) != sign._entry("a" * 64)
        assert live.HERE.is_dir()
    assert not live.HERE.exists() and sign.setup.VERSION == old
    with pytest.raises(ValueError, match="지원하지"):
        with sign._finder("0.0.1"):
            pytest.fail("unexpected release")


def preserved(*, native=b"a", record=b"index", module=b"read", extra=False, mode=0o755,
              notice=b"original", executable=True):
    filename = "wheels/test.whl"
    library = ZipInfo("lib.dylib")
    library.external_attr = mode << 16
    members = [(library, native), ("test.dist-info/RECORD", record), ("helper.py", module)]
    if extra:
        members.append(("extra.txt", b"text"))
    wheel = archive(*members)
    index = {filename: [digest(wheel), False], "NOTICE": [digest(notice), False],
             "bin/python": [digest(native), executable]}
    with ZipFile(BytesIO(archive((filename, wheel)))) as z:
        return sign._preserved_digest(z, index, {filename + "!lib.dylib", "bin/python"})


def test_signature_changes_do_not_mask_document_code_or_permission_changes():
    original = preserved()
    assert preserved(native=b"signed", record=b"regenerated") == original
    for change in [dict(module=b"write"), dict(mode=0o600), dict(executable=False),
                   dict(extra=True), dict(notice=b"changed")]:
        assert preserved(**change) != original


def test_cli_requires_one_source_and_rejects_identity_for_rehearsal(package):
    args = ["rehearse", "--professor-zip", str(package), "--sha256", sign.LESSON_PIN,
            "--output", str(package.with_suffix(".json"))]
    for flags in (["--installer", "other.pyz"], ["--identity", "00" * 20]):
        with pytest.raises(SystemExit) as exc:
            sign.main(args + flags)
        assert exc.value.code == 2


@pytest.mark.parametrize("release,build", [("10.49.8", "1049.8"), ("10.49.14", "1049.14")])
def test_mac_archive_uses_its_own_reviewed_chain(tmp_path, monkeypatch, release, build):
    payload = b"resume"
    setup = archive((sign.setup.APP + "/Contents/Resources/Trial.pyz", payload))
    path = tmp_path / "mock.zip"
    path.write_bytes(archive((f"mac/Autograde-Python-Classroom-Setup-{release}-arm64.zip", setup)))
    approved = sign.reviewed_lessons()
    current = approved[release]
    assert current.preserved != approved[sign.LIVE].preserved
    with sign._finder(release) as app:
        assert app.VERSION == release and app.BUILD == build
    monkeypatch.setattr(sign, "reviewed_lessons", lambda: approved)
    monkeypatch.setattr(sign, "build", lambda *args, **kwargs: pytest.fail("unreviewed payload"))
    pin = digest(path.read_bytes())
    approved[release] = current._replace(size=path.stat().st_size, professor=pin, setup=digest(setup))
    with pytest.raises(ValueError, match="SHA-256"):
        sign.build_from_lesson(path, pin, tmp_path / "out.json", rehearsal=True)
    approved[release] = approved[release]._replace(payload=digest(payload))
    monkeypatch.setattr(sign, "build", lambda file, pin, out, **opts: (file.read_bytes(), pin))
    assert sign.build_from_lesson(path, pin, tmp_path / "out.json", rehearsal=True) == (payload, digest(payload))
