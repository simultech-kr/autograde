"""The portal comparison reports source drift without opening or pruning unrelated materials."""
from hashlib import sha256
import json
import os

import pytest

if os.name != "posix":
    pytest.skip("The release comparison uses POSIX file checks.", allow_module_level=True)

from scripts.maintenance import portal_freshness as check


def sample(n):
    inputs = dict(build={"package.py": "a" * 64}, installation={"module.py": str(n) * 64})
    pin = sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return dict(installation_files=1, build_files=1, inputs=inputs, inputs_sha256=pin)


@pytest.fixture
def pair(tmp_path, monkeypatch):
    work = tmp_path.resolve()
    builder = check.candidate
    refs = {}
    for n, key in enumerate(("previous", "current"), 1):
        revision = str(n) * 40
        path = work / ("Autograde-Portal-Review-" + revision[:12]) / "candidate"
        manifest = dict(trial=True, production_approved=False, source_commit=revision)
        sums = {}
        for sub, names in (("source", builder.SOURCE), ("portal", builder.MEDIA)):
            target = path / sub
            target.mkdir(parents=True)
            for name in names:
                blob = {"inputs.json": sample(n), "release.json": manifest}.get(name, {"placeholder": name})
                (target / name).write_bytes(builder._json(blob))
            raw = builder._inventory(target, names)
            (target / "SHA256SUMS").write_bytes(raw)
            sums[sub] = sha256(raw).hexdigest()
        refs[key] = dict(source_commit=revision, inputs_sha256=sample(n)["inputs_sha256"],
                         candidate_sha256=sha256(builder._json(sums)).hexdigest())
    record = work / "test.json"
    record.write_bytes(builder._json(refs))
    monkeypatch.setattr(check, "REFERENCE", record)
    monkeypatch.setattr(check, "PIN", sha256(record.read_bytes()).hexdigest())
    monkeypatch.setattr(builder.source, "inspect", lambda _: (sample(2), {}))
    return work


def test_reviewed_pair_is_read_only_and_unrelated_entries_are_ignored(pair, capsys):
    (pair / "personal").mkdir()
    (pair / "personal/student.csv").write_text("private data")
    (pair / "Autograde-Portal-Review-ffffffffffff").symlink_to(pair / "personal")
    def tree():
        return {f: f.lstat() for f in pair.rglob("*")}
    before = tree()
    assert check.main(["--media", str(pair)]) == 0
    text = capsys.readouterr().out
    assert "검토판 222222222222  일치" in text and "복귀용 보존판 111111111111  불일치" in text
    assert "private" not in text and tree() == before


@pytest.mark.parametrize("section", ["installation", "build"])
@pytest.mark.parametrize("key", ["added", "changed", "removed"])
def test_source_drift_has_counts_and_no_file_names(pair, section, key, monkeypatch, capsys):
    working = sample(2)
    values = working["inputs"][section]
    if key == "added":
        values["confidential.py"] = "d" * 64
    elif key == "removed":
        values.clear()
    else:
        values[next(iter(values))] = "e" * 64
    monkeypatch.setattr(check.candidate.source, "inspect", lambda _: (working, {}))
    assert check.main(["--media", str(pair), "--json"]) == 1
    text = capsys.readouterr().out
    row = json.loads(text)
    assert row["versions"]["current"]["differences"][section][key] == 1
    assert not row["reviewed_inputs_match"] and not row["production_approved"]
    assert ".py" not in text


def test_rollback_match_does_not_select_an_older_release(pair, monkeypatch):
    monkeypatch.setattr(check.candidate.source, "inspect", lambda _: (sample(1), {}))
    row = check.check(pair)
    assert row["versions"]["previous"]["matches"] and not row["reviewed_inputs_match"]


@pytest.mark.parametrize("what", ["zip", "link", "receipt", "missing", "source_change", "archive_change"])
def test_missing_or_changed_evidence_never_names_a_fresh_candidate(pair, what, monkeypatch, capsys):
    folder = pair / "Autograde-Portal-Review-111111111111/candidate/portal"
    target = folder / "Autograde-Portal-standard.zip"
    if what == "receipt":
        check.REFERENCE.write_bytes(check.REFERENCE.read_bytes() + b" ")
    elif what == "missing":
        target.unlink()
    elif what == "zip":
        target.write_bytes(b"overwritten")
    elif what == "link":
        target.rename(pair / "copy")
        target.symlink_to(pair / "copy")
    else:
        def during(_):
            if during.called:
                if what == "archive_change":
                    target.write_bytes(b"changed")
                else:
                    return sample(1), {}
            during.called = True
            return sample(2), {}
        during.called = False
        monkeypatch.setattr(check.candidate.source, "inspect", during)
    assert check.main(["--media", str(pair), "--json"]) == 2
    row = json.loads(capsys.readouterr().out)
    assert row == {"error": "comparison_unavailable", "production_approved": False}


def test_release_family_is_independently_pinned():
    refs = check._references()
    assert refs["previous"]["source_commit"].startswith("3d1ca87cd4ba")
    assert refs["current"]["source_commit"].startswith("7e38d1d20d87")
