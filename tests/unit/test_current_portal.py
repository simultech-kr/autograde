"""The latest portal check cannot trust a timestamp, a single edition, or a drifted source tree."""
from hashlib import sha256
import json
import sys
import pytest

if sys.platform not in {"linux", "darwin"}:
    pytest.skip("POSIX packaging checks", allow_module_level=True)

from scripts.maintenance import current_portal as app
from test_portal_freshness import sample


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    media = tmp_path.resolve()
    record = media / "package.json"
    source_id = "2" * 40
    portal = media / ("Autograde-Portal-Review-" + source_id[:12]) / "candidate/portal"
    portal.mkdir(parents=True)
    editions = {name: {"server_sha256": name} for name in ("standard", "google")}
    (portal / "release.json").write_text(json.dumps({"editions": editions}))
    installers = {}
    for name in editions:
        file = portal / f"Autograde-Portal-{name}.zip"
        file.write_bytes(name.encode())
        installers[name] = sha256(name.encode()).hexdigest()
    record.write_text(json.dumps(dict(source_commit=source_id, candidate_sha256="1"*64,
                                      passed=True, scratch_removed=True, production_approved=False,
                                      installers=installers)))
    monkeypatch.setattr(app, "RECORD", record)
    monkeypatch.setattr(app, "PIN", sha256(record.read_bytes()).hexdigest())
    monkeypatch.setattr(app.review, "_load", lambda m, ref: sample(2))
    monkeypatch.setattr(app.review.candidate.source, "inspect", lambda _: (sample(2), {}))
    monkeypatch.setattr(app.review.candidate, "verify", lambda *args: None)
    def verify(data, name, digest):
        assert data.read().decode() == digest == name
        return name
    monkeypatch.setattr(app.packages, "verified_server", verify)
    monkeypatch.setattr(app.packages, "compare", lambda name, _: {"checked": name})
    return media, portal


def test_current_both_editions(fixture):
    info = app.check(fixture[0])
    assert info["reviewed_inputs_match"] and not info["production_approved"]
    assert info["editions"] == {k: {"checked": k} for k in ("google", "standard")}
    assert app.main(["--media", str(fixture[0])]) == 0


def test_drift_does_not_authorize_deletion(fixture, monkeypatch, capsys):
    monkeypatch.setattr(app.review.candidate.source, "inspect", lambda _: (sample(1), {}))
    assert app.main(["--media", str(fixture[0]), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["differences"]["installation"]["changed"] == 1
    assert len(list(fixture[1].glob("*.zip"))) == 2


@pytest.mark.parametrize("case", ["standard", "google", "receipt", "link", "race", "wheel", "recheck"])
def test_unavailable_never_marks_a_match(fixture, case, monkeypatch, capsys):
    media, portal = fixture
    if case in ("standard", "google"):
        (portal / f"Autograde-Portal-{case}.zip").write_bytes(b"changed")
    elif case == "receipt":
        app.RECORD.write_bytes(b"other")
    elif case == "link":
        file = portal / "Autograde-Portal-google.zip"
        file.unlink()
        file.symlink_to(portal / "Autograde-Portal-standard.zip")
    elif case == "race":
        data = iter((sample(2), sample(1)))
        monkeypatch.setattr(app.review.candidate.source, "inspect", lambda _: (next(data), {}))
    else:
        def refuse(*unused):
            raise ValueError("private")
        if case == "wheel":
            monkeypatch.setattr(app.packages, "compare", refuse)
        else:
            monkeypatch.setattr(app.review.candidate, "verify", refuse)
    assert app.main(["--media", str(media), "--json"]) == 2
    assert json.loads(capsys.readouterr().out) == {"error": "comparison_unavailable", "production_approved": False}
