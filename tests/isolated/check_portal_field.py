"""Offline field rehearsal in clean Chrome profiles. No school network or credentials."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

WIDTHS = (1366, 768, 375, 320)


def run(teacher, pictures, station_report=None, renewed=None):
    teacher = teacher.resolve(strict=True)
    pictures.mkdir(parents=True, exist_ok=False)
    issues = []
    with TemporaryDirectory() as temp, sync_playwright() as p, p.chromium.launch(channel="chrome") as browser:
        tmp = Path(temp)

        def open_local(path, setup=""):
            context = browser.new_context(offline=True, accept_downloads=True, service_workers="block",
                                          viewport={"width": 1366, "height": 840}, locale="ko-KR")
            context.on("request", lambda r: issues.append("network") if r.url.startswith(("http:", "https:")) else None)
            page = context.new_page()
            page.on("pageerror", lambda error: issues.append(str(error)[:160]))
            page.on("console", lambda message: issues.append(message.text[:160]) if message.type == "error" else None)
            page.set_default_timeout(8000)
            if setup:
                page.add_init_script(setup)
            page.goto(path.as_uri())
            return page

        def save(page, button, name):
            with page.expect_download() as task:
                page.locator(button).click()
            path = tmp / name
            task.value.save_as(path)
            assert not task.value.failure()
            return path

        def snapshot(page, name):
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 840})
                page.evaluate("window.scrollTo(0,0)")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, width)
                assert page.evaluate("!document.querySelector('iframe') && !localStorage.length && !sessionStorage.length")
                if width in (1366, 320):
                    page.screenshot(path=pictures / f"{name}-{width}.png", full_page=True)
            page.set_viewport_size({"width": 1366, "height": 840})
            assert not page.context.cookies()

        def feed(page, files, event):
            page.locator("#files").set_input_files(files)
            expect(page.locator("#transfer")).to_contain_text(event)

        def blob(name, value):
            raw = json.dumps(value) if isinstance(value, dict) else value
            return {"name": name+".json", "mimeType": "application/json", "buffer": raw.encode()}

        room = open_local(teacher)
        expect(room.locator("#setup")).to_be_visible()
        bound = room.locator("#request").count() == 1
        if bound:
            expect(room.locator("footer")).to_contain_text("R10.46")
        if renewed:
            assert station_report and bound
        downloads = []
        room.on("download", lambda d: downloads.append(True))
        room.locator("#quick").click()
        expect(room.locator("#create button")).to_be_disabled()
        room.locator("#quick").click()
        expect(room.locator("#trial-result")).to_contain_text("중지")
        expect(room.locator("#create button")).to_be_enabled()
        room.locator("#quick").click()
        expect(room.locator("#trial-result")).to_have_attribute("data-kind", "ok", timeout=28000)
        expect(room.locator("#trial-result")).to_contain_text("1,000원")
        expect(room.locator("#trial-result")).to_contain_text("한글 출력 정상")
        assert not downloads
        snapshot(room, "home")
        room.locator("#count").fill("121")
        room.locator("#create button").click()
        expect(room.locator("#error")).to_contain_text("120")
        room.locator("#count").fill("30")
        room.locator("#create button").click()
        expect(room.locator("#map button")).to_have_count(30)
        expect(room.locator("#passed")).to_have_text("0")
        expect(room.locator("#missing")).to_have_text("30")
        desk = save(room, "#download", "desk.html")
        assert b"@@ROOM@@" not in desk.read_bytes()
        seat = open_local(desk)
        seat.locator("#seat").fill("31")
        seat.locator("#run").click()
        expect(seat.locator("#seat-error")).to_contain_text("30")
        seat.locator("#seat").fill("02")
        seat.locator("#run").click()
        seat.locator("#stop").click()
        expect(seat.locator("#save")).to_be_hidden()
        expect(seat.locator("iframe")).to_have_count(0)
        seat.locator("#run").click()
        expect(seat.locator("#outcome")).to_have_attribute("data-state", "ok", timeout=28000)
        snapshot(seat, "pc")
        good = save(seat, "#save", "passed.json")
        result = json.loads(good.read_bytes())
        assert set(result) == {"schema", "room", "seat", "elapsed", "checked", "examples", "isolation"}
        assert result["seat"] == 2 and result["examples"] == result["isolation"] == "ok"
        seat.locator("#reset").click()
        expect(seat.locator("#save")).to_be_hidden()
        expect(seat.locator("#seat")).to_have_value("")
        seat.context.close()

        blocked = open_local(desk, "Object.defineProperty(window, 'Worker', {value: undefined})")
        blocked.locator("#seat").fill("03")
        blocked.locator("#run").click()
        expect(blocked.locator("#outcome")).to_have_attribute("data-state","issue")
        fault = save(blocked,"#save","blocked.json")
        assert json.loads(fault.read_bytes())["examples"] == "unsupported"
        blocked.context.close()

        feed(room, [fault, good], "새 결과 2건")
        expect(room.locator("#failed")).to_have_text("1")
        expect(room.locator("#passed")).to_have_text("1")
        expect(room.locator("#missing")).to_have_text("28")
        # Fill out the visible grid with synthetic rows to inspect contrast and filters.
        feed(room, [blob(str(i), dict(result, seat=i)) for i in range(1, 31) if i not in {2,3,7,19,28}], "새 결과 25건")
        snapshot(room, "collection")
        room.locator('[data-filter="failed"]').click()
        expect(room.locator("#map button:visible")).to_have_count(1)
        room.locator('[data-seat="3"]').click()
        expect(room.locator("#advice")).to_contain_text("Chrome")
        room.locator("#close").click()
        room.locator('[data-filter="all"]').click()
        feed(room, [blob("identical",result),blob("mismatch",dict(result, elapsed=result["elapsed"]+1)),
                    blob("another",dict(result,room="f"*16)),blob("unsafe",dict(result,name="<test>")),
                    blob("bad","bad document"),blob("stale",dict(result,checked=result["checked"]-10)),
                    blob("huge"," " * 2049)], "시각 충돌 2건")
        for text in ["형식 오류 3건","다른 회차 1건","이전 결과 1건","2번 좌석"]:
            expect(room.locator("#transfer")).to_contain_text(text)
        expect(room.locator("#passed")).to_have_text("25")
        expect(room.locator("#recheck")).to_have_text("1")
        expect(room.locator('#decision')).to_contain_text("다시 점검")
        room.locator('#next').click()
        expect(room.locator('#map button:visible')).to_have_count(1)
        room.locator('[data-seat="2"]').click()
        expect(room.locator("#when")).to_contain_text("서로 다른")
        expect(room.locator("#forget")).to_be_hidden()
        expect(room.locator("#findings")).to_be_empty()
        room.locator("#close").click()
        # The actual profile now has working browser capabilities again.
        fixed = open_local(desk)
        fixed.locator("#seat").fill("3")
        fixed.locator("#run").click()
        expect(fixed.locator("#outcome")).to_have_attribute("data-state", "ok", timeout=28000)
        retry = save(fixed, "#save","retry.json")
        fixed.context.close()
        feed(room,[retry], "갱신 1건")
        feed(room,[fault], "이전 결과 1건")
        expect(room.locator("#failed")).to_have_text("0")
        expect(room.locator("#passed")).to_have_text("26")
        room.locator("#task-view").click()
        room.locator("#login").select_option("helped")
        room.locator("#publish").select_option("solo")
        room.locator("#restore").select_option("blocked")
        expect(room.locator("#manual-count")).to_have_text("실패 1건")
        snapshot(room, "observations")
        room.emulate_media(media="print")
        expect(room.locator("#map button:visible")).to_have_count(30)
        expect(room.locator("#questions select:visible")).to_have_count(6)
        expect(room.locator("#network")).to_be_visible()
        expect(room.locator("#pending")).to_contain_text("2번 좌석")
        room.emulate_media(media="screen")
        record = save(room, "#save", "record.json")
        state = json.loads(record.read_bytes())
        assert state["schema"] == ("autograde.field.v3" if bound else "autograde.field.v2")
        assert len(state["reports"]) == 27 and not state["production_approved"]
        assert state["reports"][2] == json.loads(retry.read_bytes())
        room.locator("#proof").set_input_files(good)
        expect(room.locator("#saved")).to_contain_text("일치하지")
        room.locator("#proof").set_input_files(record)
        expect(room.locator("#saved")).to_contain_text("일치합니다")
        room.context.close()

        restored = open_local(teacher)
        restored.locator("#record").set_input_files(blob("forged",dict(state,production_approved=True)))
        expect(restored.locator("#error")).to_contain_text("열 수 없습니다")
        restored.locator("#record").set_input_files(record)
        expect(restored.locator("#passed")).to_have_text("26")
        expect(restored.locator("#recheck")).to_have_text("1")
        feed(restored, [good], "중복 1건")
        expect(restored.locator("#recheck")).to_have_text("1")
        feed(restored, [blob("corrected",dict(result,checked=result["checked"]+5))], "갱신 1건")
        expect(restored.locator("#passed")).to_have_text("27")
        expect(restored.locator("#recheck")).to_have_text("0")
        expect(restored.locator("#decision")).to_contain_text("실패한 항목")
        restored.locator("#next").click()
        expect(restored.locator("#restore")).to_be_focused()
        restored.locator("#seat-view").click()
        expect(restored.locator("#restore")).to_have_value("blocked")
        restored.locator('[data-seat="3"]').click()
        restored.once("dialog",lambda d:d.accept())
        restored.locator("#forget").click()
        expect(restored.locator("#missing")).to_have_text("4")
        restored.context.close()

        advance = "Date.now=()=>"+str(state["room"]["created"] + 8*3600000)
        locked = open_local(teacher, advance)
        locked.locator("#record").set_input_files(record)
        expect(locked.locator("#expired")).to_be_visible()
        for key in ("download","import","login","import-network"):
            expect(locked.locator("#"+key)).to_be_disabled()
        locked.context.close()
        expired = open_local(desk, advance)
        expect(expired.locator("#run")).to_be_disabled()
        expect(expired.locator("#outcome")).to_contain_text("만료")
        expired.context.close()

        full = open_local(teacher)
        full.locator("#count").fill("120")
        full.locator("#create button").click()
        blank = save(full, "#save", "blank.json")
        batch = json.loads(blank.read_bytes())["room"]
        reports = [blob(str(i),dict(result,seat=i,room=batch["id"],checked=batch["created"])) for i in range(1,121)]
        feed(full, reports, "새 결과 120건")
        expect(full.locator("#passed")).to_have_text("120")
        expect(full.locator("#manual-count")).to_have_text("독립 수행 0/6")
        bulk = save(full, "#save", "bulk.json")
        assert len(json.loads(bulk.read_bytes())["reports"]) == 120
        expect(full.locator("#decision")).to_contain_text("학교망 점검 결과가 없습니다")
        full.context.close()

        legacy = dict(state, schema="autograde.field.v1")
        del legacy["network"], legacy["rechecks"]
        older = open_local(teacher)
        older.locator("#record").set_input_files(blob("legacy",legacy))
        if bound:
            expect(older.locator("#error")).to_contain_text("열 수 없습니다")
            expect(older.locator("#live")).to_be_hidden()
        else:
            expect(older.locator("#recheck")).to_have_text("27")
            expect(older.locator("#passed")).to_have_text("0")
            expect(older.locator("#pending")).to_contain_text("이전 버전")
        older.context.close()

        # Replay the trial at its original time without editing the station's
        # evidence. The remaining reports are intentionally synthetic edge cases.
        base_checks = {key:"ok" for key in ("public_next", "public_web", "public_api", "ide_api",
                                             "student_shell", "student_js", "student_css", "student_bootstrap",
                                             "python_frame")}
        warning = dict(schema="autograde.station.v1", portal_release="R10.34",
                       checked_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                       scope="browser", ok=False, production_approved=False,
                       checks=dict(base_checks, certificate="certificate_warning", python_browser="ok"))
        original = json.loads(station_report.read_bytes()) if station_report else {}
        if bound:
            room_id = original.get("room", "1234567890abcdef")
            assert re.fullmatch("[0-9a-f]{16}", room_id)
            warning.update(schema="autograde.station.v2", portal_release="R10.46", room=room_id)
        if station_report:
            assert original == dict(warning, checked_at=original["checked_at"])
            warning = original
        start = int(datetime.fromisoformat(warning["checked_at"]).timestamp()*1000)
        at_run = "Date.now=()=>" + str(start)
        if bound:
            at_run += ";crypto.getRandomValues=bytes=>{bytes.set(" + str(list(bytes.fromhex(room_id))) + ");return bytes}"
        def later(seconds):
            return datetime.fromtimestamp(start/1000 + seconds,timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        linked = open_local(teacher, at_run)
        linked.locator("#count").fill("1")
        linked.locator("#create button").click()
        group = json.loads(save(linked, "#save", "linked.json").read_bytes())["room"]
        feed(linked, [blob("seat-one",dict(result,seat=1,room=group["id"],checked=start))], "새 결과")
        linked.locator("#next").click()
        expect(linked.locator("#network")).to_be_visible()
        if bound:
            assert group["id"] == room_id
            instructions = save(linked, "#request", "request.txt").read_text(encoding="utf-8-sig")
            linked.locator("#instructions summary").click()
            for key in ("browser", "routes"):
                cmd = linked.locator("#" + key + "-command").inner_text()
                assert cmd in instructions and "--room " + room_id in cmd
                assert "--report " + key + "-" + room_id + ".json" in cmd
                assert ("--lab Autograde-Python-Lab.zip" in cmd) == (key == "browser")
            snapshot(linked, "request")
            linked.locator("#instructions summary").click()
        linked.locator("#station-file").set_input_files(station_report or blob("warning",warning))
        expect(linked.locator("#network-count")).to_have_text("인증서 경고")
        expect(linked.locator("#routes")).to_contain_text("14일")
        expect(linked.locator("#network-scope")).to_contain_text("9/9개 통과")
        expect(linked.locator("#network-scope")).to_contain_text("실행 통과")
        expect(linked.locator("#decision")).to_contain_text("만료")
        expect(linked.locator("#login")).to_have_value("unseen")
        snapshot(linked,"network")
        linked.locator("#task-view").click()
        for control in linked.locator("#questions select").all():
            control.select_option("blocked")
        expect(linked.locator("#manual-count")).to_have_text("실패 6건")
        expect(linked.locator("#decision")).to_contain_text("좌석 교대")
        expect(linked.locator("#priority")).to_have_attribute("data-kind","urgent")
        linked.emulate_media(media="print")
        expect(linked.locator("#network-title")).to_be_visible()
        expect(linked.locator("#network-title")).to_have_text("인증서 경고")
        expect(linked.locator("#questions select:visible")).to_have_count(6)
        linked.emulate_media(media="screen")
        proof = save(linked, "#save", "proof.json")
        proof_data = json.loads(proof.read_bytes())
        assert proof_data["network"] == warning
        linked.context.close()

        linked = open_local(teacher,at_run)
        linked.locator("#record").set_input_files(proof)
        expect(linked.locator("#network-count")).to_have_text("인증서 경고")
        linked.locator("#next").click()
        expect(linked.locator("#turnover")).to_be_focused()
        for control in linked.locator("#questions select").all():
            control.select_option("solo")
        expect(linked.locator("#manual-count")).to_have_text("독립 수행 6/6")
        expect(linked.locator("#priority")).to_have_attribute("data-kind","hold")
        linked.locator("#network-view").click()
        def apply(report, text):
            linked.locator("#station-file").set_input_files(blob("private-original", report))
            expect(linked.locator("#network-message")).to_contain_text(text)
        apply(dict(warning, url="not-for-export"),"가져오지 못했습니다")
        if bound:
            apply(dict(warning, room=state["room"]["id"]), "다른 회차")
            apply(dict(warning, portal_release="R10.34"), "가져오지 못했습니다")
            apply(dict(warning, schema="autograde.station.v1"), "가져오지 못했습니다")
            expect(linked.locator("#network-count")).to_have_text("인증서 경고")
            mismatch = open_local(teacher, at_run)
            mismatch.locator("#record").set_input_files(blob("other", dict(
                proof_data, network=dict(warning, room=state["room"]["id"]))))
            expect(mismatch.locator("#error")).to_contain_text("열 수 없습니다")
            mismatch.context.close()
        apply(dict(warning, checked_at=later(-121)),"PC 시각")
        apply(dict(warning, checked_at=later(-1)),"이전 기록")
        apply(warning,"이미 가져온")
        routes = dict(warning,ok=True,checks=base_checks,scope="routes")
        apply(routes, "충돌")
        expect(linked.locator("#network-count")).to_have_text("시각 충돌")
        conflict = save(linked, "#save", "conflict.json")
        assert b"private-original" not in conflict.read_bytes() and b"not-for-export" not in conflict.read_bytes()
        linked.context.close()
        linked = open_local(teacher,at_run)
        linked.locator("#record").set_input_files(conflict)
        expect(linked.locator("#network-count")).to_have_text("시각 충돌")
        linked.locator("#network-view").click()
        apply(warning,"충돌")
        apply(dict(routes, checked_at=later(1)), "반영")
        expect(linked.locator("#network-count")).to_have_text("연결만 통과")
        expect(linked.locator("#network-scope")).to_contain_text("미검사")
        expect(linked.locator("#priority")).to_have_attribute("data-kind","hold")
        apply(dict(warning,checked_at=later(2),checks=dict(base_checks,public_api="timeout",python_browser="ok")), "반영")
        expect(linked.locator("#network-count")).to_have_text("확인 필요")
        expect(linked.locator("#routes")).to_contain_text("허용 포트")
        expect(linked.locator("#priority")).to_have_attribute("data-kind","urgent")
        apply(dict(warning, ok=True, checked_at=later(3), checks=dict(base_checks, python_browser="ok")), "반영")
        expect(linked.locator("#priority")).to_have_attribute("data-kind","ok")
        linked.locator("#task-view").click()
        linked.locator("#publish").select_option("helped")
        expect(linked.locator("#priority")).to_have_attribute("data-kind","hold")
        expect(linked.locator("#manual-count")).to_have_text("도움 후 수행 1건")
        linked.context.close()

        if renewed:
            renewal = json.loads(renewed.read_bytes())
            assert renewal == dict(warning, ok=True, checked_at=renewal["checked_at"],
                                   checks=dict(base_checks, python_browser="ok"))
            end = int(datetime.fromisoformat(renewal["checked_at"]).timestamp()*1000)
            assert end > start
            linked = open_local(teacher, "Date.now=()=>" + str(end))
            linked.locator("#record").set_input_files(proof)
            linked.locator("#network-view").click()
            linked.locator("#station-file").set_input_files(renewed)
            expect(linked.locator("#network-message")).to_contain_text("이 회차에 연결 결과를 반영")
            expect(linked.locator("#network-scope")).to_contain_text("실행 통과")
            expect(linked.locator("#priority")).to_have_attribute("data-kind","urgent")
            assert json.loads(save(linked, "#save", "final.json").read_bytes())["network"] == renewal
            apply(warning,"이전 기록")
            linked.context.close()

        corrupt = tmp / "tampered.html"
        marker = b'id="bundle">'
        head, tail = teacher.read_bytes().split(marker)
        corrupt.write_bytes(head + marker + b"X" + tail[1:])
        broken = open_local(corrupt)
        downloads = []
        broken.on("download", lambda d: downloads.append(True))
        broken.locator("#quick").click()
        expect(broken.locator("#trial-result")).to_contain_text("실행 자료를 확인할 수 없습니다")
        assert not broken.frames[1:]
        broken.locator("#create button").click()
        broken.locator("#download").click()
        expect(broken.locator("#transfer")).to_contain_text("만들 수 없습니다")
        assert not downloads
        assert not issues, issues
        return dict(passed=True, offline=True, chrome=browser.version, widths=WIDTHS,
                    teacher_sha256=sha256(teacher.read_bytes()).hexdigest(),
                    actual_python_runs=3, simulated_batch=120, production_approved=False,
                    room_bound=bound, renewed_sha256=sha256(renewed.read_bytes()).hexdigest() if renewed else None,
                    station_sha256=sha256(station_report.read_bytes()).hexdigest() if station_report else None,
                    tests=["isolated_python","cancel","unsupported","retest","older","conflict",
                           "unknown_fields","wrong_room","save_check","restore","expiry",
                           "tamper","observations","print","bulk_import","legacy","persistent_conflict",
                           "certificate_warning","routes_only","network_conflict","turnover",
                           "all_blocked","browser_probe","guided_action","private_fields","instructor_probe"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("teacher", type=Path)
    parser.add_argument("pictures", type=Path)
    parser.add_argument("--station-report", type=Path, help="Station output from the synthetic TLS rehearsal")
    parser.add_argument("--renewed", type=Path, help="Station output after the test certificate rotation")
    print(json.dumps(run(**vars(parser.parse_args()))))
