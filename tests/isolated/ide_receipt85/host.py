"""Opt-in macOS VS Code exercise with an isolated profile and a throwaway class."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / name) for name in (
    "tests/isolated/ide_receipt85", "tests/isolated", "tests/integration", "src", "scripts", ".")]

from playwright.sync_api import expect, sync_playwright
from scripts.maintenance import qa_run
from scripts.qa_files import _read
from verify_vscode_python import RECEIPT_VSIX, editor, open_home, require, stage, webview
from host_fixture import classroom

# Rehearse the original preview even when the development builder moves on.
PREVIEW = "autograde-vscode-0.5.38-local-preview.vsix"


def receive(page, workspace, room):
    stage("학습 홈에서 합성 수령 코드로 접속")
    field = open_home(page, workspace).locator("#claim-code")
    field.fill(room.code)
    field.press("Enter")
    stage("학생용 원본 다운로드")
    pick = page.locator(".quick-input-widget .monaco-list-row:visible").filter(has_text="새 과제 파일 다운로드")
    pick.click(timeout=35_000)
    deadline = time.monotonic() + 25
    while not list(workspace.rglob("answer.txt")) and time.monotonic() < deadline:
        page.wait_for_timeout(100)
    source, = workspace.rglob("answer.txt")
    require(source.resolve(strict=True) == source and source.is_file() and source.stat().st_nlink == 1
            and source.read_bytes().strip() == b"answer" and not room.snapshot()["attempts"], "starter")
    page.locator(".tab").filter(has_text="Autograde 학습 홈").first.click()
    return source


def home(page, text):
    return webview(page, 'body:has(section.next button[data-action="submit"]:enabled)', text)


def confirm(page, current, label):
    current.locator('section.next button[data-action="submit"]').click()
    modal = page.locator(".monaco-dialog-box:visible")
    expect(modal).to_contain_text("본인의 작업물")
    modal.get_by_text(label, exact=True).click()


def scores(page, latest, previous):
    top = webview(page, "dl.scores div:first-child dd", latest)
    expected = [latest, previous] if previous else [latest]
    expect(top.locator("dl.scores dd")).to_have_text(expected)
    result = webview(page, 'section[aria-label="채점 결과 요약"] p.score', latest)
    expect(result.locator("body")).to_contain_text("이번 제출 점수")
    expect(result.locator("body")).not_to_contain_text("선택한 접수 점수")
    return result


def exercise(page, workspace, room):
    source = receive(page, workspace, room)
    stage("첫 접수 후 학습 홈과 상세 점수")
    source.write_bytes(b"first answer\n")
    submit = "본인 작업물 확인 후 제출"
    confirm(page, home(page, "과제 폴더 연결됨"), submit)
    scores(page, "100 / 100점", None)
    stage("두 번째 접수 후 응답 세 번 차단")
    saved = b"second answer\n"
    source.write_bytes(saved)
    confirm(page, home(page, "100 / 100점"), submit)
    current = home(page, "접수 확인 필요")
    expect(current.locator("dl.scores")).to_have_count(0)
    expect(current.locator("body")).not_to_contain_text("100 / 100점")
    expect(page.locator(".tab").filter(has_text="Autograde 채점 결과")).to_have_count(0)
    before = room.snapshot()
    require(before["attempts"] == 4 and before["hidden"] == 3 and before["submissions"] == 2, "lost receipts")
    stage("조회와 기록 열기 동안 추가 전송 없음")
    current.locator('section.next button[data-action="result"]').filter(has_text="접수 여부 확인").click()
    modal = page.locator(".monaco-dialog-box:visible")
    expect(modal).to_contain_text("다른 창")
    modal.get_by_text("이 기록의 결과 보기", exact=True).click()
    candidate = webview(page, "p.score", "60 / 100점")
    expect(candidate.locator("body")).to_contain_text("선택한 접수 점수")
    expect(candidate.locator("body")).to_contain_text("동일 파일의 접수 기록 · 이번 전송 확인 필요")
    current = home(page, "접수 확인 필요")
    expect(current.locator("dl.scores")).to_have_count(0)
    after = room.snapshot()
    require(after["attempts"] == before["attempts"] and after["history_reads"] > before["history_reads"],
            "read only")
    stage("같은 요청 재전송과 최신 점수 및 이전 최고점 대조")
    confirm(page, current, "같은 요청으로 다시 보내기")
    result = scores(page, "60 / 100점", "100 / 100점")
    expect(result.locator("details.previous-best > summary")).to_have_text("이번 제출 이전 최고점: 100 / 100점")
    require(source.read_bytes() == saved, "unchanged answer")
    room.check()
    return {key: int(room.snapshot()[key]) for key in ("attempts", "hidden", "submissions", "notifications", "history_reads")}


def run(vsix, output):
    require(__debug__ and sys.platform == "darwin" and platform.machine() == "arm64", "macOS arm64")
    require(output.parent == Path("/private/tmp") and re.fullmatch(r"ag85-[a-zA-Z0-9-]{1,16}", output.name),
            "new private workspace location with short socket paths")
    require(vsix.name == PREVIEW and vsix.is_absolute() and vsix.resolve(strict=True) == vsix,
            "verified local preview")
    receipt = json.loads(_read(vsix.parent / "summary.json", 1 << 16))
    require(receipt == dict(json.loads(_read(vsix.parent / "verified.json", 1 << 16)), scratch_removed=True)
            and receipt["retained"] == PREVIEW and receipt["passed"] is True
            and not receipt["published"] and not receipt["production_approved"]
            and receipt["vsix_sha256"] == RECEIPT_VSIX, "package receipt")
    with qa_run.attempt(output, ROOT.parent / "output") as (scratch, report):
        with classroom(scratch / "local") as room, sync_playwright() as pw:
            stage("별도 프로필에 검증한 시험용 VSIX 설치")
            with editor(pw, scratch, vsix, room.api, room.api, receipt_trial=True) as (page, version):
                counts = exercise(page, scratch / "classroom", room)
        require(hashlib.sha256(_read(vsix, 8 << 20)).hexdigest() == RECEIPT_VSIX, "unchanged package")
        size = sum(p.lstat().st_size for p in scratch.rglob("*") if stat.S_ISREG(p.lstat().st_mode))
        report.update(passed=True, production_approved=False, synthetic=True, real_grader=False,
                      isolated_profile=True, vscode=version, vsix_sha256=RECEIPT_VSIX, **counts,
                      read_only_lookup=True, uncertain_hid_old_score=True, distinct_history_context=True,
                      latest=60, previous_best=100, answer_preserved=True, temporary_file_bytes=size)
    stage("합성 수업과 임시 프로필 정리 완료")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vsix", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    options = parser.parse_args()
    os.umask(0o077)
    try:
        run(options.vsix, options.output)
    except (Exception, KeyboardInterrupt) as exc:
        # The editor, SQL errors and framework stacks can contain transient credentials.
        line = exc.__traceback__
        while line.tb_next and line.tb_next.tb_frame.f_code.co_filename == __file__:
            line = line.tb_next
        sys.exit(f"검사 중단 ({type(exc).__name__}, host.py {line.tb_lineno}). 전용 시험 폴더는 보존합니다.")
