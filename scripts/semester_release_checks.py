"""Match offline exercises, supplied Python and release-specific live rehearsal evidence."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from instructor_release_report import read_checked, require
from semester_delivery import APP, LOCAL, NEXT, PINS, PREVIEW, RELEASE, STUDENTS, instructor_pins
import semester_release_payload as mac


RECEIPT = "8724458e1c081e06086d56cc55f804a154e8eac798418bf5d107c6dec8fe9fe6"
RESULTS = "b4558f1cdb9500debafc3428142e19d044ee2e53cabd192f7e44e01300c2852b"
SEAT = "9bda380293d9c2d0578efb699bec684d98bd3298213e8b3f5885c1e5d4fdae72"
RECEIPT_19 = "f25255d99699daf0ae36f1d603cfa45ea9b7fd93f17a43659257b3c05c32206b"
RESULTS_19 = "62b6765a581ac7edac374d65aef6d50b63fc53a4f7af6cf5b2899e8f36512743"
BATCH_19 = "016fc90d4e7f7633bc3cc63edde95445f1b5f9bc07410046f0fd55d73bdc8c39"
LIVE_19 = "90316ed9f355ecbb1d78e6422037c8ecc4dab08d677239d8efbc43ecf1f90ab4"
RECEIPT_20 = "db57744db1c0b779429c510a503da34c7618422f3a593a3dd058a6c51597f318"
BATCH_20 = "25ddfd35ef843d35992525e285081a61fe2205c476d6dcd6f78f2424d5aa6df5"
LIVE_20 = "d2675e50ab4cb508be7a7385ee820b51f320b91d70da53effef2e437142ae594"
RESULTS_20 = "80f2697735f2b4e9566165be3e88a65e25fee1787aa6579d7fd7b5f3b670f050"
FIRST = (80, 60, 60, 40, 60, 60, 60, 60, 60, 80)
STEPS = tuple(name.removeprefix("Autograde-Python-").removesuffix(".zip") for name in STUDENTS)


def _data(page):
    marker = b'<script type="application/json" id="data">'
    require(page.count(marker) == 1, "실습 데이터가 올바르지 않습니다.")
    return json.loads(page.split(marker, 1)[1].split(b"</script>", 1)[0])


def lessons(package: Path, *, release=RELEASE):
    """Compare public content with the server projection, not a list of secret field names."""
    src = str(Path(__file__).resolve().parents[1] / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from autograde.python_semester import public_lab

    with ZipFile(package / "instructor" / APP) as app:
        runtime = _data(app.read(mac.RESOURCES + "Lab.html"))
    del runtime["lessons"]
    page = read_checked(package / "instructor" / PREVIEW, instructor_pins(release)[PREVIEW], 20 << 20)
    private = _data(page)
    items = private.pop("lessons")
    require(private == runtime and [r["key"] for r in items] == list(STEPS),
            "교수자용 실행 환경 또는 수업 순서가 다릅니다.")
    titles = {}
    for item, name in zip(items, STUDENTS, strict=True):
        key = item["key"]
        with ZipFile(package / "student" / name) as lab:
            public = _data(lab.read("Autograde-Python-Lab.html"))
        lesson, = public.pop("lessons")
        require(public == runtime and lesson == public_lab(key) and lesson["title"] == item["title"]
                and lesson["starter"] == item["starter"] and len(lesson["cases"]) == 2,
                "학생 자료가 공개용 문제 또는 교수자 실행 환경과 다릅니다.")
        titles[key] = item["title"]
    return titles


def _session(trial, seat, *, code=mac.APP_CODE):
    topics = trial["topics"]
    require(trial["cdhash"] == code and trial["supervised_seat"] is seat
            and trial["approved_for_production"] is False and trial["synthetic"] is True
            and len(topics) == 4, "이 Mac 앱의 시험 결과가 아닙니다.")
    for key, expected in zip(STEPS[:4], FIRST[:4], strict=True):
        item = topics[key.split("-")[1]]
        require(all(item[field] is True for field in ("started", "reopened", "claim_hidden", "closed"))
                and item["partial"] == expected and item["revised"] == 100, "Mac 예제 시험이 불완전합니다.")
    if seat:
        require(topics["signal"]["end"] == "app disconnected", "시연 좌석 정리를 확인하세요.")


def _scores(record, titles):
    require(record["release"] == RELEASE and record["synthetic_only"] is True
            and record["approved_for_production"] is False and record["delivery_manifest_sha256"] == RECEIPT
            and record["app_sha256"] == mac.SHA256, "다른 배포판의 검증 자료입니다.")
    checks = record["results"]
    _session(checks["ide-mode"], False)
    _batch(checks["batch"], mac.APP_CODE)
    return _offline(checks, titles)


def _batch(batch, code):
    require(batch["cdhash"] == code and batch["synthetic"] is True
            and batch["approved_for_production"] is False and batch["exercise"] == STEPS[-1]
            and batch["private_created"] == batch["private_restored"] == len(STEPS)
            and (batch["roster"], batch["first"], batch["previous_best"], batch["revised"],
                 batch["selected_source_version"]) == (3, 80, 80, 100, 2)
            and all(batch[key] is True for key in ("temporary_home_removed", "new_draft_ids",
                "class_csv_matches_zip", "duplicate_selection_blocked", "sample_separate")),
            "학기 실습 복구 또는 성적 정산 시험이 불완전합니다.")


def _offline(checks, titles, *, release=RELEASE):
    for name in ("faculty", "teacher", "student"):
        result = checks[name]
        require(result["ok"] is result["offline"] is True and result["unexpected_requests"] == 0,
                "수업 도구의 오프라인 실행을 확인하세요.")
    faculty, student = checks["faculty"], checks["student"]
    require(faculty["sha256"] == instructor_pins(release)[PREVIEW] and faculty["official_grades"] is False
            and faculty["synthetic"] is True and checks["teacher"]["lessons"] == student["verified_zips"] == 10
            and set(faculty["lessons"]) == set(student["lessons"]) == set(titles) == set(STEPS),
            "과목별 실습 검증 결과가 누락됐습니다.")
    scores = []
    for key, name, first in zip(STEPS, STUDENTS, FIRST, strict=True):
        trial, practice = faculty["lessons"][key], student["lessons"][key]
        require(trial["first"] == trial["previous_best"] == first and trial["revised"] == 100
                and practice["practice"] == "2/2" and practice["reset"] is True and practice["title"] == titles[key],
                "모의 채점과 공개 예제 결과가 일치하지 않습니다.")
        scores.append(dict(filename=name, title=titles[key], first=first, revised=100))
    return scores


def _local_seats(checks, live):
    code = mac.R1020.APP_CODE
    seat, interruption = checks["seat"], checks["interruption"]
    _session(seat, True, code=code)
    require(seat["schema"] == "autograde.class.mac.v1" and
            all(seat["topics"][name]["installation"] == ("new" if name == "signal" else "reused")
                for name in ("signal", "studio", "route", "votes")), "설치와 재실행 기록을 확인하세요.")
    require(all(result[key] is True for result in (live, seat, interruption)
                for key in ("discovery_disabled", "trusted_servers_empty", "origins_match"))
            and live["discovery_hidden"] is live["demo_launcher_matches"] is True,
            "시연용 IDE의 로컬 주소와 검색 비활성화를 확인하세요.")
    require(interruption["schema"] == "autograde.class.mac.interruption.v1"
            and interruption["cdhash"] == code and interruption["approved_for_production"] is False
            and interruption["states"] == ["running", "interrupted", "running", "cleaned"]
            and list(interruption["topics"]) == ["signal"]
            and interruption["topics"]["signal"]["closed"] is True
            and all(interruption[k] is True for k in ("synthetic", "supervised_seat", "isolated_child",
                "warning_shown", "fresh_session", "intentional_shutdown", "student_finish_action",
                "temporary_home_removed")),
            "학생 IDE 중단 안내, 재시작과 임시 폴더 정리 기록을 확인하세요.")


def _semester_results(record, batch, live, titles, *, release=NEXT):
    media, receipt = {NEXT: (mac.R1019, RECEIPT_19), LOCAL: (mac.R1020, RECEIPT_20)}[release]
    require(record["release"] == release and record["synthetic_only"] is True
            and record["approved_for_production"] is False and record["delivery_manifest_sha256"] == receipt
            and record["app_sha256"] == media.SHA256, "다른 배포판의 검증 자료입니다.")
    checks = record["results"]
    expected = {"teacher", "faculty", "student"}
    if release == LOCAL:
        expected.update(("seat", "interruption"))
        require(batch["release"] == LOCAL and checks["faculty"]["linked_entry"] is True
                and checks["faculty"]["unknown_lesson_notice"] is True, "실습 선택 연결을 확인하세요.")
        _local_seats(checks, live)
    require(set(checks) == expected
            and checks["teacher"]["downloads"] == 40 and checks["teacher"]["prints"] == 50
            and all(checks["faculty"][k] is True for k in ("draft_preserved", "syntax_retry", "stop_retry")),
            "교수자 자료와 복구 연습을 다시 확인하세요.")
    _batch(batch, media.APP_CODE)
    require(batch["schema"] == "autograde.class.semester.v1" and batch["ide_installed"] is False
            and batch["matching_imports"] == 2 and batch["wrong_file_cancelled"] is True,
            "교수자 일괄 등록 시험을 확인하세요.")
    require(live["release"] == release and live["cdhash"] == media.APP_CODE
            and live["mac_zip_sha256"] == media.SHA256 and live["production_approved"] is False
            and live["exercise"] == STEPS[-1] and live["public_passed"] == [2, 2]
            and live["scores"] == [80, 100, 80] and live["previous"] == [None, 80, 100]
            and all(live[k] is True for k in ("wrong_file_cancelled", "synthetic", "seat_clean",
                                              "temporary_home_removed", "receipts_match")),
            "IDE 제출·재제출과 공용 좌석 정리 기록이 일치하지 않습니다.")
    exports = live["exports"]
    require(exports["individual_sources"] == 3, "개인 제출본 수가 다릅니다.")
    for policy, version, grade in (("best", 2, 100), ("latest", 3, 80)):
        exported = exports[policy]
        require((exported["version"], exported["score"]) == (version, grade)
                and exported["csv_matches_zip"] is True and exported["source_matches"] is True,
                "성적표와 제출물 ZIP의 점수 또는 코드가 다릅니다.")
    return _offline(checks, titles, release=release)


def checked_tests(staged, receipt, results, seat, *, release=RELEASE, batch=None, live=None):
    if release in (NEXT, LOCAL):
        delivery, summary, browser, ide = {
            NEXT: (RECEIPT_19, RESULTS_19, BATCH_19, LIVE_19),
            LOCAL: (RECEIPT_20, RESULTS_20, BATCH_20, LIVE_20),
        }[release]
        require(seat is None and live is not None and batch is not None
                and sha256(receipt).hexdigest() == delivery, f"{release} 배포 목록과 시험 자료를 확인하세요.")
        raw = read_checked(results, summary, 8192)
        trial = read_checked(batch, browser, 4096)
        session = read_checked(live, ide, 4096)
        titles = lessons(staged, release=LOCAL) if release == LOCAL else lessons(staged)
        scores = _semester_results(json.loads(raw), json.loads(trial), json.loads(session), titles, release=release)
        return scores, {"verification/results.json": raw, "verification/delivery.json": receipt,
                        "verification/batch.json": trial, "verification/live.json": session}
    require(release == RELEASE and seat is not None and live is None and batch is None,
            "R10.18 좌석 검증 자료를 확인하세요.")
    require(sha256(receipt).hexdigest() == RECEIPT, "검증한 원본 배포 목록이 아닙니다.")
    raw = read_checked(results, RESULTS, 8192)
    live = read_checked(seat, SEAT, 4096)
    _session(json.loads(live), True)
    return _scores(json.loads(raw), lessons(staged)), {
        "verification/results.json": raw, "verification/delivery.json": receipt, "verification/seat.json": live,
    }
