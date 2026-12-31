"""Opt-in isolated macOS VS Code rehearsal for direct receipt lookup and .62 fallback."""
import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / name) for name in ("tests/isolated", "tests/integration", "src", "scripts", ".")]

from playwright.sync_api import expect, sync_playwright
from scripts.maintenance import qa_run, receipt_source_delta as delta
from scripts.qa_files import _read
from verify_vscode_python import require, stage, webview


VERSION = "0.5.39"
PREVIEW = f"autograde-vscode-{VERSION}-local-preview.vsix"
LOOKUP_VSIX = "9524b700cdb764fae4ee6734b280695499db8a7ecbb41fc774e67fac30cd53e4"
EDITOR_SHA256 = "363a6bd720c2a00b960c1531d3b4bcea9cb4f3e9099cac09c0b01f3e64964ae3"


def pinned_editor(vsix):
    """Reuse only the reviewed harness. The earlier previews retain their original pins."""
    require(re.fullmatch(r"[0-9a-f]{64}", LOOKUP_VSIX), "reviewed build required")
    require(vsix.name == PREVIEW and vsix.is_absolute() and vsix.resolve(strict=True) == vsix,
            "verified local preview")
    receipt = json.loads(_read(vsix.parent / "summary.json", 1 << 16))
    require(receipt == dict(json.loads(_read(vsix.parent / "verified.json", 1 << 16)), scratch_removed=True)
            and receipt["retained"] == PREVIEW and receipt["passed"] is True and receipt["version"] == VERSION
            and receipt["published"] is False and receipt["production_approved"] is False
            and receipt["vsix_sha256"] == sha256(_read(vsix, 8 << 20)).hexdigest() == LOOKUP_VSIX, "package receipt")
    path = ROOT / "tests/isolated/verify_vscode_python.py"
    require(sha256(_read(path, 128 << 10)).hexdigest() == EDITOR_SHA256, "reviewed isolation helper")
    # A private module instance keeps this pin independent from every earlier rehearsal.
    spec = importlib.util.spec_from_file_location("_vscode_lookup86", path)
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    adapter.VERSION, adapter.VSIX = VERSION, LOOKUP_VSIX
    return adapter.editor


def exercise(page, workspace, room):
    from ide_receipt85 import host as previous
    source = previous.receive(page, workspace, room)
    stage("첫 답안 채점 후 두 번째 답안의 접수 응답 세 번 차단")
    source.write_bytes(b"first answer\n")
    submit = "본인 작업물 확인 후 제출"
    previous.confirm(page, previous.home(page, "과제 폴더 연결됨"), submit)
    previous.scores(page, "100 / 100점", None)
    saved = b"second answer\n"
    source.write_bytes(saved)
    previous.confirm(page, previous.home(page, "100 / 100점"), submit)
    current = previous.home(page, "접수 확인 필요")
    expect(current.locator("dl.scores")).to_have_count(0)
    expect(current.locator("body")).not_to_contain_text("100 / 100점")
    expect(page.locator(".tab").filter(has_text="Autograde 채점 결과")).to_have_count(0)
    before = room.snapshot()
    require(before["attempts"] == 4 and before["hidden"] == 3 and before["submissions"] == 2
            and before["receipt_reads"] == before["history_reads"] == 0, "lost receipts")
    stage("추가 제출과 이력 검색 없이 한 번의 조회로 접수 확인")
    current.locator('section.next button[data-action="result"]').filter(has_text="접수 여부 확인").click()
    previous.scores(page, "60 / 100점", "100 / 100점")
    require(source.read_bytes() == saved, "unchanged answer")


def check_display(page, room):
    from ide_receipt85 import host as previous
    result = previous.scores(page, "60 / 100점", "100 / 100점")
    expect(result.locator("details.previous-best > summary")).to_have_text("이번 제출 이전 최고점: 100 / 100점")
    home = webview(page, "dl.scores div:first-child dd", "60 / 100점")
    expect(home.locator("body")).not_to_contain_text("접수 확인 필요")
    room.check_display(home.locator("section.result p code").inner_text(),
                       result.locator("body > p.hint").first.inner_text())


def restore_server(work, media, package):
    """Start with an authenticated .62 tree. Only the four reviewed paths may differ."""
    repo = delta.repo
    source = delta.source
    require(not any(k == "autograde" or k.startswith("autograde.") for k in sys.modules), "fresh process")
    baseline = source.check_zip(repo.pinned(media / Path(source.NAME).stem / source.NAME,
                                            8 << 20, delta.institution.PRIVATE))
    listing = baseline[repo.LIST]
    bundle = work / repo.BUNDLE
    delta._write(bundle, baseline[repo.BUNDLE])
    original = repo.restore(bundle, listing, work, repo.REFERENCE)
    server = original
    pin = delta.institution.PRIVATE
    if package:
        previous = repo.entries(listing)
        current, _ = delta._snapshot(ROOT, previous)
        server = work / "reviewed"
        raw = _read(package, 24 << 20)
        delta._reconstruct(original, server, raw, previous, current)
        pin = repo.digest(raw)
    sys.path.insert(0, str(server / "src"))
    import autograde
    require(Path(autograde.__file__).resolve().parent == server / "src/autograde", "restored server module")
    return pin


def run(vsix, output, media, *, package):
    legacy = package is None
    require(__debug__ and sys.platform == "darwin" and platform.machine() == "arm64", "macOS arm64")
    require(output.parent == Path("/private/tmp") and re.fullmatch(r"ag86-[a-zA-Z0-9-]{1,16}", output.name),
            "new private workspace location with short socket paths")
    editor = pinned_editor(vsix)
    with qa_run.attempt(output, media) as (scratch, report):
        source_pin = restore_server(scratch, media, package)
        from ide_receipt85 import host as previous
        from ide_receipt86.host_fixture import classroom
        with classroom(scratch / "local", legacy=legacy) as room, sync_playwright() as pw:
            stage("기존 서버의 조회 미지원 응답과 수동 복구" if legacy else "별도 프로필에서 접수 조회 점검")
            with editor(pw, scratch, vsix, room.api, room.api) as (page, version):
                scenario = previous.exercise if legacy else exercise
                scenario(page, scratch / "classroom", room)
                check_display(page, room)
            room.check()
            counts = room.snapshot()
        require(sha256(_read(vsix, 8 << 20)).hexdigest() == LOOKUP_VSIX, "unchanged package")
        size = sum(p.lstat().st_size for p in scratch.rglob("*") if stat.S_ISREG(p.lstat().st_mode))
        report.update(passed=True, production_approved=False, synthetic=True, real_grader=False,
                      isolated_profile=True, vscode=version, vsix_sha256=LOOKUP_VSIX, **counts,
                      base_source_sha256=delta.institution.PRIVATE, server_input_sha256=source_pin,
                      mode="legacy_not_found" if legacy else "direct", read_only_lookup=True,
                      manual_replay=legacy, original_receipt_displayed=True, uncertain_hid_old_score=True,
                      latest=60, previous_best=100, answer_preserved=True, temporary_file_bytes=size)
    stage("합성 수업과 임시 프로필 정리 완료")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--vsix", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--media", type=Path, default=ROOT.parent / "output")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--legacy", action="store_true", help="Run the original .62 from the verified Git archive")
    source.add_argument("--delta", type=Path, help="Apply the reviewed internal delta in the temporary tree only")
    options = parser.parse_args()
    os.umask(0o077)
    try:
        run(options.vsix, options.output, options.media, package=options.delta)
    except (Exception, KeyboardInterrupt) as exc:
        # Keep tokens, editor content and request identifiers out of terminal output.
        line = exc.__traceback__
        while line.tb_next and line.tb_next.tb_frame.f_code.co_filename == __file__:
            line = line.tb_next
        sys.exit(f"검사 중단 ({type(exc).__name__}, host.py {line.tb_lineno}). 전용 시험 폴더는 보존합니다.")
