"""Version-scoped review intake, independent of any local recipient or key."""
import csv
from dataclasses import replace
from hashlib import sha256
import json
import os
import subprocess

import pytest

from scripts.portal_followup import review_handoff as cli

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institutional reviewer tooling requires POSIX")
FINGERPRINT = "SHA256:" + "A" * 43


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """Keep the actual index, evidence, scope and receipt validators in the loop."""
    root = tmp_path.resolve()
    media = root / "synthetic"
    specs = {}
    for number in (58, 59):
        board = cli.responses.for_number(number)
        kit = media / ("Autograde-Sources-" + board.version)
        kit.mkdir(parents=True)
        (kit / "memo.txt").write_text(board.version)
        keys = [f"{edition}/{platform}" for edition in ("standard", "google")
                for platform in ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")]
        cases, technical = [], []
        for i in range(43):
            name = f"component-{i:04d}"
            cases.append(dict(id=name, title=(" @formula" if not i else "same-name"), version="1",
                              sha256=digest(name.encode()), archive_sha256=None, archive_scope="server",
                              update=i < 2, targets=keys, basis={"path": "src/fixed"},
                              worklist={"team": "검토", "path": "memo.txt"},
                              remaining=board.version if i == 1 else "고정 질문"))
            technical.append(dict(id=name, summary=board.version if i == 2 else "고정 근거",
                                  remaining="확인 필요", sources=[], checks=["검사"]))
        scope = sorted([c["id"], c["sha256"], sorted(c["targets"]), c["update"]] for c in cases)
        monkeypatch.setitem(cli.responses._SUPPORTED, board.version, replace(board, scope=digest(
            json.dumps(scope, separators=(",", ":")).encode())))
        profiles = []
        for key in [*keys, "update"]:
            file = board.release.UPDATE if key == "update" else f"Autograde-Server-{board.version}-{key.replace('/', '-')}.zip"
            profiles.append(dict(key=key, file=file, sha256=board.release.DELIVERIES[file],
                                 cases=[r["id"] for r in cases if key != "update" or r["update"]]))
        index = cli.responses._encode(dict(release=board.version, review_sha256=board.review_sha256,
            cases=cases, profiles=profiles, packages=[dict(member="source.tgz", sha256="1" * 64)],
            files={"memo.txt": digest((kit / "memo.txt").read_bytes())}, **cli.responses.FLAGS))
        (kit / "index.json").write_bytes(index)
        evidence = root / ("qa-" + board.version)
        (evidence / "web").mkdir(parents=True)
        report = cli.responses._encode(dict(release=board.version, index_sha256=digest(index), cases=technical))
        (evidence / "web/report.json").write_bytes(report)
        specs[number] = (board.version, digest(index), evidence, None, {"web": (43, digest(report))})
    monkeypatch.setattr(cli.sources, "index_pin", lambda n: specs[n][1])
    monkeypatch.setattr(cli.provenance, "inputs", specs.__getitem__)
    return media


def export(media, profile="all", output="handoff"):
    target = media.parent / output
    cli.main(["compare", "--previous", "58", "--release", "59", "--media", str(media),
              "--profile", profile, "--output", str(target)])
    return target


def read(sheet):
    with sheet.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.reader(file))


def write(sheet, rows):
    with sheet.open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file).writerows(rows)


def test_metadata_and_technical_changes_are_independent_even_with_same_sha(lab):
    out = export(lab)
    data = json.loads((out / "comparison.json").read_bytes())
    assert data["cases"]["changed"] == {"component-0001": ["remaining"]}
    assert data["technical"]["changed"] == {"component-0002": ["summary"]}
    assert [r["id"] for r in data["items"] if r["changed"]] == ["component-0001", "component-0002"]
    assert len(data["pending"]) == len(data["items"]) == 43
    assert len(data["inventory"]["deliveries"]["changed"]) == 7
    assert len(data["inventory"]["attachments"]["changed"]) == 1
    assert data["inventory"]["packages"]["unchanged"] == 1
    assert all(data[k] is False for k in cli.responses.FLAGS)
    rows = read(out / "intake.csv")
    assert rows[1][6] == "' @formula"
    assert all(row[-2:] == ["", ""] for row in rows[1:])
    with pytest.raises(SystemExit):
        export(lab)


def test_update_accepts_only_explicit_rows_in_any_order(lab):
    out = export(lab, "update")
    data = json.loads((out / "comparison.json").read_bytes())
    assert len(data["items"]) == 2 and data["technical"]["changed"] == {}
    assert data["decisions_carried_over"] == 0
    html = (out / "review.html").read_text()
    assert html.count("<article>") == 2 and "component-0002" not in html
    assert html.index("component-0001") < html.index("component-0000")
    assert "검토 필요</dt><dd>2</dd>" in html and "기술 기록 변경</dt><dd>0</dd>" in html
    assert "갱신본" in html and "회신 접수표 받기" in html and str(lab.parent) not in html
    sheet = out / "intake.csv"
    rows = read(sheet)
    rows[1][-2:] = ["needs-info", "memo.txt"]
    write(sheet, [rows[0], rows[2], rows[1]])
    directory = lab.parent / "reply"
    directory.mkdir()
    (directory / "memo.txt").write_bytes(b"synthetic")
    argv = ["prepare", "--media", str(lab), "--release", "59", "--csv", str(sheet),
            "--profile", "update", "--directory", str(directory), "--fingerprint", FINGERPRINT]
    cli.main(argv)
    receipt = directory / "responses.json"
    raw = receipt.read_bytes()
    doc = json.loads(raw)
    assert list(doc["decisions"]) == ["component-0000"] and doc["release"] == "R10.49.59"
    assert doc["decisions"]["component-0000"]["state"] == "needs-info"
    assert doc["documents"]["memo.txt"]["sha256"] == digest(b"synthetic")
    assert all(doc[k] is False for k in cli.responses.FLAGS)
    assert not (directory / "responses.json.sig").exists()
    with pytest.raises(SystemExit):
        cli.main(argv)
    assert receipt.read_bytes() == raw


def test_static_report_escapes_names_and_omits_signer_identity(lab):
    board = cli.load(lab, 59)
    status = cli.responses.status(board.index, board.pin, [])
    status.update(verified_batches=1)
    status["cases"][1].update(state="reviewed", inspector=FINGERPRINT)
    status["pending"].remove("component-0001")
    old = cli.load(lab, 58)
    for view in [old, board]:
        view.cases["component-0000"]["title"] = '<img src="/bad" onerror="bad()">'
    board.technical["component-0002"]["evidence"] = {"delivery_notices": {"entry": "test"}}
    report = cli.compare(old, board, "all", status)
    html = cli.handoff_page.render(report).decode()
    assert "default-src 'none'" in html and "<script" not in html and "<img" not in html
    assert "&lt;img" in html and FINGERPRINT not in html
    assert html.count("<article>") == 43 and html.count("href=") == 2
    assert 'href="comparison.json" download' in html and 'href="intake.csv" download' in html
    assert "설치본별 고지 파일 대조 정보" in html
    assert "검토 필요</dt><dd>42" in html and "검증한 회신 묶음</dt><dd>1" in html
    assert html.index("component-0002") < html.index("component-0000") < html.index("component-0001")
    assert "이전 검토 기록은 승계하지 않습니다" in html


@pytest.mark.parametrize("change", [
    "blank", "headers", "short", "missing", "duplicate", "scope", "release", "pin", "title",
    "unsafe", "unknown", "no-state", "no-document", "bad-file", "traversal", "link", "too-large", "encoding",
])
def test_invalid_sheet_never_writes_approval_or_partial_receipt(lab, change):
    directory = lab.parent / "batch"
    directory.mkdir()
    (directory / "evidence.txt").write_bytes(b"synthetic reply")
    sheet = export(lab) / "intake.csv"
    rows = read(sheet)
    if change != "blank":
        rows[1][-2:] = ["reviewed", "evidence.txt"]
    if change == "headers":
        rows[0][-2] = "approval"
    elif change == "short":
        rows[2].pop()
    elif change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows.append(rows[2])
    elif change in ("scope", "release", "pin", "title", "unsafe", "unknown"):
        col = {"scope": 2, "release": 0, "pin": 1, "title": 6, "unsafe": -2, "unknown": 4}[change]
        rows[2][col] = "=formula"
    elif change == "no-state":
        rows[2][-1] = "evidence.txt"
    elif change == "no-document":
        rows[2][-2] = "received"
    elif change in ("bad-file", "traversal", "link"):
        rows[2][-2:] = ["reviewed", "../outside" if change == "traversal" else "file.txt"]
        if change == "link":
            (directory / "file.txt").symlink_to("evidence.txt")
    write(sheet, rows)
    if change in ("too-large", "encoding"):
        sheet.write_bytes(b"x" * (cli.LIMIT + 1) if change == "too-large" else b"\xff")
    with pytest.raises(SystemExit):
        cli.main(["prepare", "--media", str(lab), "--release", "59", "--csv", str(sheet),
                  "--directory", str(directory), "--fingerprint", FINGERPRINT])
    assert not (directory / "responses.json").exists()


@pytest.mark.parametrize("name", ["index.json", "memo.txt", "technical", "link", "earlier", "profile", "output"])
def test_no_output_for_altered_inputs_or_invalid_ranges(lab, name):
    previous = lab / "Autograde-Sources-R10.49.58"
    if name in ("index.json", "memo.txt"):
        (previous / name).write_text("{}")
    elif name == "technical":
        (lab.parent / "qa-R10.49.59/web/report.json").write_text("{}")
    elif name == "link":
        file = previous / "memo.txt"
        file.rename(previous / "original")
        file.symlink_to("original")
    target = (lab if name == "output" else lab.parent) / "report"
    with pytest.raises(SystemExit):
        cli.main(["compare", "--previous", "59" if name == "earlier" else "58", "--release", "59",
                  "--media", str(lab), "--output", str(target),
                  "--profile", "unknown" if name == "profile" else "all"])
    assert not target.exists()


def test_current_receipts_are_bound_to_sheet_and_cannot_be_reentered(lab):
    board = cli.load(lab, 59)
    status = cli.responses.status(board.index, board.pin, [])
    sheet = lab.parent / "assigned.csv"
    sheet.write_bytes(cli.template(board, "all", status))
    status["cases"][0]["state"] = "received"
    with pytest.raises(ValueError, match="고정 열"):
        cli.items(board, "all", status, sheet)
    sheet.write_bytes(cli.template(board, "all", status))
    rows = read(sheet)
    rows[1][-2:] = ["reviewed", "reply.txt"]
    write(sheet, rows)
    with pytest.raises(ValueError, match="정정"):
        cli.items(board, "all", status, sheet)


@pytest.mark.skipif(not os.path.isfile("/usr/bin/ssh-keygen"), reason="OpenSSH signing on macOS or Ubuntu")
def test_csv_round_trip_verifies_new_batch_before_refreshing_both_scopes(lab):
    # Only synthetic evidence, in a throwaway reviewer directory.
    private = lab.parent / "test-reviewer"
    public = private.with_suffix(".pub")
    def ssh(*args):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=lab.parent, check=True, timeout=10,
                              env={"HOME": str(lab.parent), "LC_ALL": "C"}, capture_output=True).stdout
    ssh("-q", "-t", "ed25519", "-N", "", "-C", "synthetic-only", "-f", private)
    fingerprint = ssh("-lf", public).decode().split()[1]
    sheet = export(lab, "update") / "intake.csv"
    rows = read(sheet)
    rows[1][-2:] = ["needs-info", "example.txt"]
    rows[2][-2:] = ["reviewed", "example.txt"]
    write(sheet, rows)
    batch = lab.parent / "test-replies"
    batch.mkdir()
    document = batch / "example.txt"
    document.write_text("Synthetic reply for test only.")
    options = ["--media", str(lab), "--release", "59"]
    cli.main(["prepare", *options, "--profile", "update", "--csv", str(sheet),
              "--directory", str(batch), "--fingerprint", fingerprint])
    args = ["compare", *options, "--previous", "58", "--batch", str(batch), str(public), fingerprint]
    with pytest.raises(SystemExit):
        cli.main([*args, "--output", str(lab.parent / "unsigned")])
    ssh("-Y", "sign", "-n", cli.responses.NAMESPACE, "-f", private, batch / "responses.json")
    for profile, pending in [("update", 1), ("all", 42)]:
        out = lab.parent / ("signed-" + profile)
        cli.main([*args, "--profile", profile, "--output", str(out)])
        report = json.loads((out / "comparison.json").read_bytes())
        assert report["verified_batches"] == 1 and len(report["pending"]) == pending
        assert all(report[name] is False for name in cli.responses.FLAGS)
        updated = read(out / "intake.csv")
        assert [row[-3:] for row in updated[1:3]] == [["needs-info", "", ""], ["reviewed", "", ""]]
        assert fingerprint not in (out / "review.html").read_text()
    document.write_text("Changed after signing.")
    with pytest.raises(SystemExit):
        cli.main([*args, "--output", str(lab.parent / "changed")])
    assert not (lab.parent / "changed").exists() and not (lab.parent / "unsigned").exists()
