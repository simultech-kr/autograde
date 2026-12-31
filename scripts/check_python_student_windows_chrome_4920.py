"""Optional operator check of actual student ZIPs in a temporary, offline Chrome profile."""
import argparse
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import check_python_student_windows_4920 as check_files
finally:
    sys.path.pop(0)


def _require(condition):
    if not condition:
        raise ValueError("check")


def exercise(browser, lesson, student, work, result):
    from playwright.sync_api import expect

    result["stage"] = "압축 해제 확인"
    archive, pin, page_name, _ = check_files.HANDOUTS[lesson]
    raw = check_files._verified(student / archive, pin, 8 << 20)
    folder = work / ("한글 실습 (1) " + lesson)
    folder.mkdir()
    target = folder / page_name
    with ZipFile(io.BytesIO(raw)) as z:
        target.write_bytes(z.read(page_name))
    _require(check_files.check(folder, lesson, extracted=True)["passed"])

    result["stage"] = "오프라인 실행"
    errors = []
    with browser.new_context(offline=True, locale="ko-KR", service_workers="block",
                             accept_downloads=True) as ctx:
        ctx.set_default_timeout(10_000)
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda req: errors.append("request") if
               req.url != target.as_uri() and not req.url.startswith(("blob:", "data:")) else None)
        page = ctx.new_page()
        page.on("websocket", lambda _: errors.append("socket"))
        page.goto(target.as_uri())
        get = page.locator
        source = get("#source")
        starter = source.input_value()
        _require(starter and not page.evaluate("navigator.onLine"))

        # A constant answer only passes the first public example in each lesson.
        result["stage"] = "Python 실행"
        example, count = (0, 3) if lesson == "bicycle" else (6000, 2)
        code = f"# 모의 학생 답안\nprint({example})\n"
        source.fill(code)
        get("#run").click()
        expect(get("#count")).to_have_text(f"1 / {count} 통과", timeout=45_000)

        result["stage"] = "Ctrl+S와 저장 확인"
        source.press("Control+s")
        expect(get("#body")).to_contain_text("공용 PC")
        expect(get("#body")).to_contain_text("제출되지는 않습니다")
        with page.expect_download() as event:
            get("#modal .solid").click()
        _require(event.value.suggested_filename == "main.py")
        _require(event.value.path().read_bytes() == code.encode("utf-8"))
        get("#ackDownload").click()
        expect(get("#saveNote")).to_contain_text("main.py 확인")
        get("#clear").click()
        get("#modal .solid").click()
        expect(source).to_have_value(starter)

        result["stage"] = "한글과 Windows 줄바꿈 복원"
        saved = work / "main (1).py"
        saved.write_bytes(code.replace("\n", "\r\n").encode("utf-8-sig"))
        get("#replace").click()
        get("#codeFile").set_input_files(saved)
        expect(get("#importPreview")).to_have_text(code)
        get("#applyImport").click()
        _require(source.input_value() == code)
        result["stage"] = "새로 열기와 외부 요청 확인"
        _require(page.evaluate("!localStorage.length && !sessionStorage.length"))
        page.reload()
        expect(source).to_have_value(starter)
    _require(not errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("student", type=Path)
    args = parser.parse_args()
    result = dict(release="R10.49.20", host=sys.platform, scope="offline-chrome",
                  synthetic=True, passed=False, verified=[], stage="학생용 ZIP 대조")
    try:
        _require(check_files.check(args.student)["passed"])
        result["stage"] = "Playwright와 Chrome 준비"
        from playwright.sync_api import sync_playwright

        with TemporaryDirectory(prefix="autograde-") as tmp, sync_playwright() as pw:
            work = Path(tmp).resolve()
            with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
                result["chrome"] = browser.version
                for key in check_files.HANDOUTS:
                    result["lesson"] = key
                    exercise(browser, key, args.student, work, result)
                    result["verified"].append(key)
                result["stage"] = "임시 실습 종료"
        _require(not work.exists())
    except Exception as exc:
        # Playwright failures may contain local paths or page content.
        result["error"] = type(exc).__name__
    else:
        del result["lesson"]
        result.update(passed=True, stage="완료")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
