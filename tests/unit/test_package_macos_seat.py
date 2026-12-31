from hashlib import sha256
import json
import os

import pytest

from scripts.ide import package_macos_seat as kit

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Apple Silicon trial packer")


@pytest.fixture
def test_input(tmp_path):
    folder = tmp_path.resolve()
    source = folder / "trial.zip"
    source.write_bytes(b"opaque synthetic input; never executed")
    summary = folder / "summary.json"
    results = [dict(seat=seat, score=score, previous_best=best, receipt="private")
               for seat, score, best in (("A", 60, None), ("A", 100, 60), ("A", 60, 100),
                                        ("B", 100, None), ("A", 100, 100))]
    summary.write_text(json.dumps(dict(
        passed=True, synthetic=True, production_approved=False, scratch_removed=True,
        platform="macos", extension="0.5.40", students=2, clean_exits=3, interrupted_exits=1,
        empty_after_exit=4, terminal_checks=2, saved_dirty_editor=True, recovery_checks=2,
        starter_checks=4, no_duplicate_save=True, replacement_restore=True, deferred_restore=True,
        unique_receipts=5, mac_ide_sha256=sha256(source.read_bytes()).hexdigest(),
        mac_cdhash="c" * 64, scores=results, other="do-not-distribute")))
    return source, summary, folder / "handoff"


def _paired(test_input):
    _, summary, _ = test_input
    legacy = summary.parent / "legacy.json"
    record = json.loads(summary.read_text())
    record.update(extension="0.5.41")
    for file, mode in ((summary, "disabled"), (legacy, "legacy")):
        rows = [dict(session=i, workspace=folder, disabled_404=int(mode == "legacy"),
                     continued_ms=18000 if i == 1 else 0, command_ok=5 if i == 1 else 1)
                for i in (1, 2, 3, 4) for folder in (["starter", "restored"] if i >= 3 else ["starter"])]
        file.write_text(json.dumps(dict(record, classroom_polling=dict(mode=mode, scopes=rows))))
    return legacy


def test_mac_41_requires_both_policies_and_ships_only_student_help(test_input):
    source, summary, out = test_input
    legacy = _paired(test_input)
    with pytest.raises(ValueError):
        kit.package(source, summary, out)
    result = kit.package(source, summary, out, legacy)
    assert result["extension"] == "0.5.41"
    guide = (out / "START.html").read_text()
    assert "0.5.41" in guide and "0.5.40" not in guide and "직접 공유 시작" in guide
    assert sha256(guide.encode()).hexdigest() == "65a6a9979037793a540fbaef61917938d2dbcd4a2854aefc4a866c4daa4bd62f"
    checker = (out / "mac-check/check-ubuntu-classroom.mjs").read_bytes()
    assert sha256(checker).hexdigest() == "18e59bbe458f42ed1432db794d43d75bb1e24e622c72c5abebe04518588d7846"
    assert not list(out.glob("*.json"))


@pytest.fixture
def progress_input(test_input):
    source, summary, out = test_input
    legacy = _paired(test_input)
    folder = summary.parent / "progress"
    folder.mkdir()
    previous = summary.parent / "legacy"
    previous.mkdir()
    legacy = legacy.rename(previous / "summary.json")

    def capture(path, marker):
        raw = b"\x89PNG\r\n\x1a\n" + marker
        path.write_bytes(raw)
        return sha256(raw).hexdigest()

    progress = dict(synthetic=True, installed_wheel=True, installed_next=True, same_receipt=True,
                    hidden_while_pending=True, recovered_empty_seat=True, submissions=2,
                    current=100, previous_best=60, check_intervals_ms=[3000] * 20 + [15000] * 2,
                    captures={p: capture(folder / p, p.encode()) for p in ("slow.png", "waiting.png")})
    (folder / "observed.json").write_text(json.dumps(progress))
    for path, archive in ((summary, kit.INSTALLERS["standard", 2]), (legacy, kit.SERVERS["legacy"])):
        record = json.loads(path.read_text())
        record.update(extension="0.5.42", operator_zip="standard", archive_sha256=archive, tools_after_refresh=True)
        for i, row in enumerate(record["scores"], 1):
            name = f"score-{i}.png"
            row.update(capture=name, sha256=capture(path.parent / name, bytes([i])))
        if path == summary:
            record["grading_progress"] = progress
        path.write_text(json.dumps(record))
    return source, summary, out, legacy


@pytest.fixture
def pair_input(progress_input):
    source, summary, out, _ = progress_input
    pair = source.parent
    (pair / "disabled").mkdir()
    for entry in [summary, pair / "progress", *pair.glob("score-*.png")]:
        entry.rename(pair / "disabled" / entry.name)
    pin = kit._digest(source)
    (pair / "shared").mkdir()
    (pair / "shared/summary.json").write_text(json.dumps(dict(
        passed=True, synthetic=True, production_approved=False, scratch_removed=True, extension="0.5.42",
        extractions=1, mac_ide_sha256=pin, mac_cdhash="c" * 64)))
    (pair / "qa").mkdir()
    (pair / "qa/mac_graphical.json").write_text(json.dumps(dict(
        version="0.5.42", arch="arm64", signature="ad-hoc", archiveSha256=pin, loopback_launch=True,
        workspace_trust_control=True, concurrent_launch_blocked=True, normal_exit_cleanup=True,
        early_finish_blocked=True)))
    (pair / "qa/seat-rotation.json").write_text(json.dumps(dict(
        extension="0.5.42", platform="macOS", client="bundled-node", graphical=False, synthetic=True,
        students=2, clean_exits=2, fresh_claims=4, saved_versions_each=2, same_session_account_switch_blocked=True,
        duplicate_launch_blocked=True, interrupted_launcher_recovered=True, killed_client_cleaned=True,
        restored_latest_each=True, cold_material_downloads=4, export_preserved=True)))
    return source, pair, out


@pytest.mark.parametrize("case", ["valid", "cleanup", "cdhash", "double", "launch", "rotation"])
def test_pair_needs_complete_shared_trial_before_copy(pair_input, case):
    source, pair, out = pair_input
    if case == "valid":
        result = kit.package_pair(source, pair, out)
        assert "retired_app_bytes" not in result and (out / kit.ZIP).read_bytes() == source.read_bytes()
        return
    name, key, bad = {
        "cleanup": ("shared/summary.json", "scratch_removed", False),
        "cdhash": ("shared/summary.json", "mac_cdhash", "b" * 64),
        "double": ("shared/summary.json", "extractions", 2),
        "launch": ("qa/mac_graphical.json", "archiveSha256", "a" * 64),
        "rotation": ("qa/seat-rotation.json", "export_preserved", False),
    }[case]
    target = pair / name
    record = json.loads(target.read_bytes())
    record[key] = bad
    target.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        kit.package_pair(source, pair, out)
    assert not out.exists()


@pytest.mark.parametrize("busy", [False, True])
def test_only_retire_a_verified_staged_app_after_handoff(pair_input, monkeypatch, busy):
    source, pair, out = pair_input
    parent = pair / "build/ide-trials/trial"
    parent.mkdir(parents=True)
    source = source.rename(parent / kit.ZIP)
    (parent / kit.verified_builds.APP).mkdir()
    monkeypatch.setattr(kit, "ROOT", pair)

    def retire(root, archive, qa, pin):
        assert root == pair and archive == source and qa == parent / "qa"
        assert kit._digest(out / kit.ZIP) == pin and (out / "SHA256SUMS").exists()
        assert kit._report(qa / "mac_graphical.json") == kit._report(pair / "qa/mac_graphical.json")
        if busy:
            raise ValueError("busy")
        return 42

    monkeypatch.setattr(kit.verified_builds, "after_trial", retire)
    result = kit.package_pair(source, pair, out)
    if busy:
        assert result["cleanup_pending"] == "ValueError" and "retired_app_bytes" not in result
    else:
        assert result["retired_app_bytes"] == 42
    assert source.exists()


@pytest.mark.parametrize("mode", ["disabled", "legacy"])
def test_no_handoff_if_restoration_menu_collapsed(progress_input, mode):
    source, summary, out, legacy = progress_input
    path = summary if mode == "disabled" else legacy
    record = json.loads(path.read_text())
    record["tools_after_refresh"] = False
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        kit.package(source, summary, out, legacy)
    assert not out.exists()


def test_mac_42_checks_both_trials_but_never_ships_observations(progress_input):
    source, summary, out, legacy = progress_input
    with pytest.raises(ValueError):
        kit.package(source, summary, out)
    assert not out.exists()
    result = kit.package(source, summary, out, legacy)
    assert result["extension"] == "0.5.42"
    guide = (out / "START.html").read_text()
    for label in ("0.5.42", "점수 미확정", "이전 제출 중 최고점", "3초에서 15초", "결과 다시 확인"):
        assert label in guide
    assert "0.5.41" not in guide and "0.5.40" not in guide
    assert not list(out.rglob("*.png")) and not list(out.rglob("*.json"))
    assert "'0.5.42'" in (out / "mac-check/check-ubuntu-classroom.mjs").read_text()


@pytest.mark.parametrize("key,bad", [
    ("installed_wheel", 1), ("installed_next", False), ("same_receipt", False), ("submissions", 3),
    ("previous_best", 100), ("current", 60), ("recovered_empty_seat", False), ("private", 1),
    ("hidden_while_pending", False), ("check_intervals_ms", [3000] * 29 + [15000]),
    ("check_intervals_ms", [3000] * 19 + [15000, 15000]),
    ("check_intervals_ms", [3000] * 9 + [9000] * 6 + [15000, 15000]),
    ("check_intervals_ms", [3000] * 20 + [True, 15000, 15000]),
])
def test_mac_42_refuses_unverified_progress_even_if_records_match(progress_input, key, bad):
    _, summary, out, _ = progress_input
    record = json.loads(summary.read_text())
    progress = record["grading_progress"]
    progress[key] = bad
    summary.write_text(json.dumps(record))
    (summary.parent / "progress/observed.json").write_text(json.dumps(progress))
    with pytest.raises(ValueError):
        kit.package(*progress_input)
    assert not out.exists()


@pytest.mark.parametrize("case", ["changed", "linked", "same", "divergent", "path", "incorrect-server",
                                  "old-version", "legacy-progress", "legacy-server", "legacy-score", "missing"])
def test_mac_42_requires_separate_matched_evidence(progress_input, case):
    _, summary, out, legacy = progress_input
    folder = summary.parent / "progress"
    path = legacy if case.startswith("legacy") or case == "old-version" else summary
    record = json.loads(path.read_text())
    if case == "linked":
        (folder / "slow.png").rename(folder / "other")
        (folder / "slow.png").symlink_to(folder / "other")
    elif case == "changed":
        (folder / "waiting.png").write_bytes(b"wrong")
    elif case == "same":
        (folder / "slow.png").write_bytes((folder / "waiting.png").read_bytes())
        progress = record["grading_progress"]
        progress["captures"]["slow.png"] = progress["captures"]["waiting.png"]
        (folder / "observed.json").write_text(json.dumps(progress))
    elif case == "divergent":
        record["grading_progress"]["check_intervals_ms"][0] = 3001
    elif case == "path":
        record["scores"][0]["capture"] = "../score-1.png"
    elif case == "legacy-progress":
        record["grading_progress"] = json.loads((folder / "observed.json").read_text())
    elif case == "old-version":
        record["extension"] = "0.5.41"
    elif case == "legacy-score":
        (legacy.parent / "score-5.png").write_bytes(b"other")
    elif case == "missing":
        del record["grading_progress"]
    else:
        record["archive_sha256"] = kit.SERVERS["disabled"]
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        kit.package(*progress_input)
    assert not out.exists()


@pytest.mark.parametrize("key,bad", [
    ("continued_ms", 16999), ("disabled_404", 2), ("command_ok", 0), ("session", True),
    ("command_ok", 1), ("workspace", "restored"), ("disabled_404", True),
])
def test_invalid_counts_block_new_handoff(test_input, key, bad):
    legacy = _paired(test_input)
    record = json.loads(legacy.read_text())
    record["classroom_polling"]["scopes"][0][key] = bad
    legacy.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        kit.package(*test_input, legacy)
    assert not test_input[2].exists()


@pytest.mark.parametrize("case", ["wrong-zip", "wrong-identity", "missing-restore", "disabled-probe", "same-mode"])
def test_cannot_pair_unrelated_or_partial_mac_results(test_input, case):
    legacy = _paired(test_input)
    summary = test_input[1]
    record = json.loads(summary.read_text())
    if case == "wrong-zip":
        record["mac_ide_sha256"] = "0" * 64
    elif case == "wrong-identity":
        record["mac_cdhash"] = "0" * 64
    elif case == "missing-restore":
        record["classroom_polling"]["scopes"].pop()
    elif case == "disabled-probe":
        record["classroom_polling"]["scopes"][2]["disabled_404"] = 1
    else:
        legacy = summary
    summary.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        kit.package(*test_input, legacy)
    assert not test_input[2].exists()


def test_repeatable_offline_handoff_only_contains_delivery_files(test_input):
    source, summary, out = test_input
    record = kit.package(source, summary, out)
    assert sha256((out / "START.html").read_bytes()).hexdigest() == (
        "63b4b6b558163e02a5dab783a50d418efa9696fc656c7828d79a2635ec24b7ac")
    second = out.with_name("another")
    assert kit.package(source, summary, second) == record
    assert record["production_approved"] is False
    names = {kit.ZIP, "START.html", "mac-check/ad-hoc-demo.cdhash", *("mac-check/" + f for f in kit.TOOLS)}
    assert {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} == names | {"SHA256SUMS"}
    assert (out / kit.ZIP).read_bytes() == source.read_bytes()
    assert (out / "mac-check/ad-hoc-demo.cdhash").read_text() == "c" * 64 + "\n"
    assert os.access(out / "mac-check/check-macos-classroom.command", os.X_OK)
    for line in (out / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert sha256((out / name).read_bytes()).hexdigest() == digest
        names.remove(name)
    assert not names
    assert b"do-not-distribute" not in (out / "START.html").read_bytes()
    with pytest.raises(FileExistsError):
        kit.package(source, summary, out)


@pytest.mark.parametrize(("field", "replacement"), [
    ("passed", 1), ("production_approved", True), ("scratch_removed", False),
    ("students", 1), ("clean_exits", 1), ("interrupted_exits", 0), ("empty_after_exit", 3),
    ("saved_dirty_editor", False), ("no_duplicate_save", False), ("deferred_restore", False),
    ("replacement_restore", False), ("extension", "0.5.38"), ("mac_cdhash", "../other"),
    ("mac_ide_sha256", "0" * 64), ("unique_receipts", 4), ("scores", []), ("scores", [None] * 5),
])
def test_missing_or_unrelated_results_refused_before_output(test_input, field, replacement):
    source, summary, out = test_input
    summary.write_text(json.dumps({**json.loads(summary.read_text()), field: replacement}))
    with pytest.raises(ValueError):
        kit.package(source, summary, out)
    assert not out.exists()


def test_student_b_cannot_inherit_previous_score(test_input):
    source, summary, out = test_input
    details = json.loads(summary.read_text())
    details["scores"][3]["previous_best"] = 100
    summary.write_text(json.dumps(details))
    with pytest.raises(ValueError):
        kit.package(source, summary, out)
    assert not out.exists()


@pytest.mark.parametrize("case", ["input", "receipt", "parent", "changed"])
def test_links_and_replaced_zip_refused(test_input, case):
    source, summary, out = test_input
    alias = out.with_name("alias")
    if case == "changed":
        source.write_bytes(b"different")
    elif case == "parent":
        alias.symlink_to(out.parent, target_is_directory=True)
        out = alias / "handoff"
    elif case == "input":
        alias.symlink_to(source)
        source = alias
    else:
        alias.symlink_to(summary)
        summary = alias
    with pytest.raises(ValueError):
        kit.package(source, summary, out)
    assert not out.exists()
