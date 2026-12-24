"""Versioned app guides retain the reviewed offline R10.14 demonstration screens."""
import base64
from hashlib import sha256
from pathlib import Path
import re
import runpy

import pytest


ROOT = Path(__file__).resolve().parents[2]
showcase = runpy.run_path(str(ROOT / "scripts/build_python_mac_showcase.py"))
adapt = runpy.run_path(str(ROOT / "ide/instructor-mac/guide.py"))["adapt"]


def test_pinned_app_guides_do_not_mix_instructions_or_builds():
    source = showcase["guide"]()
    old = adapt(source)
    recent = adapt(source, release="R10.19")
    assert sha256(old).hexdigest() == "8d52f1abc3de86999b0b4b72b6655f0aa35b47742f8dce3d277d1a5e019ecbaa"
    assert sha256(recent).hexdigest() == "f050e300f6f87952c47d47ebb0af0ea4a6ac4050106ad1b62bf3953c5d7cbfe9"
    for item in ("R10.19 교수자 시험판", "다른 과제의 함수가 보이면 <b>다른 파일 선택</b>",
                 "3차 답안", "2차 답안", "폴더 신뢰 설정"):
        assert item.encode() in recent and item.encode() not in old
    with pytest.raises(ValueError):
        adapt(source, release="other")


def test_mac_mode_checks_and_local_connection_are_limited_to_the_new_guide():
    source = showcase["guide"]()
    current = adapt(source, release="R10.20")
    assert sha256(current).hexdigest() == "0a972f7f6c7f1ec4f332ea977c2f9efd61ee2cf7121775081df2b770559488ab"
    page = current.decode()
    previous = adapt(source, release="R10.19").decode()
    for label in (
        "R10.20 교수자 시험판", "브라우저 제출</b> · macOS 13.0 이상", "학생 IDE 제출</b> · macOS 13.5 이상",
        "시스템 임시 공간에 1 GiB", "학생 IDE 첫 설치 시 3 GiB", "브라우저로 제출할 때는 1 GiB",
        "제출 방식을 바꾸면", "브라우저로 전환", "수업 준비 완료", "학생 IDE 0.5.38",
        "주변 서버 자동 검색이 꺼져 있습니다", "127.0.0.1",
    ):
        assert label in page and label not in previous
    assert "처음 설치할 때는 3 GiB" not in page
    assert "다른 파일 선택" in page and "공개 최고점" in page
    assert page.index("주변 서버 자동 검색") < page.index("수령 코드 발급")


def test_schedule_guide_explains_optional_dates_and_which_materials_keep_them():
    source = showcase["guide"]()
    previous = adapt(source, release="R10.20").decode()
    result = adapt(source, release="R10.21")
    assert sha256(result).hexdigest() == "71f8a38c5ef3624fbee81ee2a5cfa3c3d1dd2aba0cd254c7ac7030b2a7e85c74"
    page = result.decode()
    actions = ["학기 실습 10개 구성", "첫 수령 시작과 마감", "주간 일정 미리보기", "한 주 미루기",
               "일정은 비워 두고", "과제 관리 → Python 학기 일정", "검증 후 공개"]
    positions = [page.index(label) for label in actions]
    assert positions == sorted(positions)
    for text in ("R10.21 교수자 시험판", "일정이 있는 학기 실습 초안을 저장한 보관함은 R10.21부터",
                 "학기 실습 구성으로 만든 비공개 초안의 날짜는 유지됩니다.",
                 "이미 공개한 과제와 개별 등록 과제는 마감 후 결과 공개에 필요한 마감 시각만 남깁니다."):
        assert text in page and text not in previous
    assert "선택 실습으로 초안 만들기" in previous and "주간 일정 미리보기" not in previous
    assert "마감 후 결과 공개 방식만 마감 시각을 유지합니다." not in page
    for kept in ("모의 학생의 제출물과 점수는 보관하지 않습니다", "주변 서버 자동 검색이 꺼져 있습니다",
                 "학생 IDE 0.5.38", "다른 파일 선택", "공개 최고점"):
        assert kept in page


def test_r1022_guide_distinguishes_checks_from_publication_and_updates():
    guide = adapt(showcase["guide"](), release="R10.22")
    assert sha256(guide).hexdigest() == "0241e0882cde0ae13bebdd3d31fbd7ac76f78b1a207b154d49174ac9ebdff45e"
    for text in ("R10.22 교수자 시험판", "기본 실습 일괄 검증", "검증 후에도 과제는 비공개입니다.",
                 "최신 비공개 초안이 우선 연결됩니다."):
        assert text in guide.decode()


def test_r1023_guide_covers_retry_without_replacing_the_previous_build():
    guide = adapt(showcase["guide"](), release="R10.23")
    assert sha256(guide).hexdigest() == "a9f7a60caa4e891edeaa8854ff0d80f7475f12cbab502b33b0f3e362a1e49f62"
    for text in ("R10.23 교수자 시험판", "검증 후에도 과제는 비공개입니다.", "검증 실패나 중단",
                 "실패한 회차만 다시 선택", "마감이 지난 초안은 일정을 먼저 수정하세요."):
        assert text in guide.decode()
    build = runpy.run_path(str(ROOT / "scripts/build_instructor_mac.py"))
    assert build["LATEST"] == "R10.23"
    assert build["library_source"]("R10.23") == build["library_source"]("R10.22")
    with pytest.raises(ValueError, match="Only archived"):
        build["library_source"]("R10.23", ROOT / "ide/instructor-mac/Library.py")


def test_releases_embed_their_own_verified_payloads(tmp_path):
    import ast

    build = runpy.run_path(str(ROOT / "scripts/build_instructor_mac.py"))
    baseline = build["classroom_source"]("R10.18")
    assert baseline == (ROOT / "ide/instructor-mac/Classroom.py").read_bytes()
    assert sha256(build["classroom_source"]("R10.19")).hexdigest() == (
        "876512ea676169b7b1aa37e3d97148372766a11671378ebfd56d420df275410a")
    assert sha256(build["classroom_source"]("R10.20")).hexdigest() == (
        "deb9d746141871fb8b580032d537c105fe16a57655a27e9b54aefac2ec5bcadd")
    assert sha256(build["classroom_source"]("R10.21")).hexdigest() == (
        "6d3ac85d72138a6e5c74c45884ebabf664c560462480af544752e38aa9a1a130")
    previous, scheduled = (build["RELEASES"][version] for version in ("R10.20", "R10.21"))
    assert sha256(build["classroom_source"]("R10.22")).hexdigest() == (
        "dbf27fb6845210f970157eebbbf9b9b712983b8813b4e3957c0c01b1cf92992e")
    assert sha256(build["classroom_source"]("R10.23")).hexdigest() == (
        "7d6bc124aad32f4a9640fc30278c93d5b064a6bb30112240c9a020967ed4547d")
    assert previous["TEACHER"] != scheduled["TEACHER"]
    assert all(previous[field] == scheduled[field] for field in ("IDE", "CDHASH"))
    for version, pins in build["RELEASES"].items():
        source = build["classroom_source"](version)
        constants = {stmt.targets[0].id: ast.literal_eval(stmt.value) for stmt in ast.parse(source).body
                     if isinstance(stmt, ast.Assign) and stmt.targets[0].id in pins}
        assert constants == pins
        swift = tmp_path / (version + ".swift")
        build["generate_swift"]({"Classroom.py": sha256(source).hexdigest()}, swift, release=version)
        text = swift.read_text()
        assert re.findall('static let code = "([0-9a-f]+)"', text) == [pins["CDHASH"]]
        assert all(d not in text for other in build["RELEASES"].values() for d in other.values()
                   if d != pins["CDHASH"])
    with pytest.raises(ValueError):
        build["build"](None, None, None, None, tmp_path, release="other")


def test_incomplete_release_cannot_build_an_unpinned_helper(tmp_path):
    build = runpy.run_path(str(ROOT / "scripts/build_instructor_mac.py"))
    pins = build["RELEASES"]["R10.20"]
    version = "incomplete"
    swift = tmp_path / "Reviewed.swift"
    for bad in ({"TEACHER": pins["TEACHER"]}, {**pins, "IDE": ""}, {**pins, "CDHASH": "f" * 40}):
        build["RELEASES"][version] = bad
        with pytest.raises(ValueError, match="Incomplete release"):
            build["build"](None, None, None, None, tmp_path, release=version)
        with pytest.raises(ValueError, match="Incomplete release"):
            build["generate_swift"]({}, swift, release=version)
        with pytest.raises(ValueError, match="Incomplete release"):
            build["classroom_source"](version)
        assert not swift.exists()


@pytest.mark.parametrize("release", ["R10.18", "R10.19", "R10.20", "R10.21", "R10.22", "R10.23"])
def test_app_guide_preserves_offline_policy_and_the_four_interactive_screen_examples(release):
    original = showcase["guide"]()
    result = adapt(original, release=release)
    assert adapt(original, release=release) == result
    page = result.decode("utf-8")
    csp = '<meta http-equiv="Content-Security-Policy"'
    assert page.count(csp) == 1
    assert page.split(csp)[1].split(">")[0] == original.decode().split(csp)[1].split(">")[0]
    assert not any(text in page for text in ("<script", "http://", "https://", "AK1-", "990003", "{{"))
    assert page.split('<section id="demo">')[1].split("</section>")[0] == (
        original.decode().split('<section id="demo">')[1].split("</section>")[0])
    images = re.findall(r'<img src="data:image/png;base64,([^"]+)" alt="[^"]+">', page)
    assert len(images) == 4
    assert [sha256(base64.b64decode(image, validate=True)).hexdigest() for image in images] == (
        list(showcase["SCREENS"].values()))
    assert "60점" in page and "100점" in page and "반복문 예시" in page


def test_instructor_app_guide_separates_practice_from_grading_and_finishes_ide_first():
    page = adapt(showcase["guide"]()).decode()
    assert all(label in page for label in (
        "R10.18", "Autograde Class.app", "Apple Silicon Mac", "arm64", "macOS 13 이상",
        "학기 실습 10개 구성", "선택 실습으로 초안 만들기", "업그레이드 전에 보관 파일",
        "브라우저에서 수령하기", "수정 답안 재제출", "학생 IDE를 설치하지 않고",
        "내 과제 이어 쓰기", "보관 파일 보기", "비공개 초안 열기", "기본값은 꺼짐",
        "자동 점검", "실습 선택", "반복문, 조건문, 리스트, 딕셔너리", "로컬 임시 서명",
        "연습 화면 열기", "Python이나 Docker가 없어도", "일부 오류가 있는 예제", "기본 브라우저",
        "학생용 ZIP 저장", "선택한 실습 한 개의 시작 코드만", "다시 점검", "클립보드",
        "~/Applications", "교수자용 앱에는 정답이 포함됩니다.",
    ))
    assert not any(label in page for label in (
        "R10.14", ".command", "터미널", "두 ZIP", "시연 끝내기", "xattr",
    ))
    instructions = page.split('<section id="steps">')[1].split("</section>")[0]
    setup, modes = instructions.split("<h3>브라우저로 시연하기</h3>")
    browser, ide = modes.split("<h3>학생 IDE로 시연하기</h3>")
    assert "수업 시작" in setup
    actions = ("브라우저에서 수령하기", "답안 제출", "수정 답안 재제출", "결과 분석", "수업 종료")
    positions = [browser.index(label) for label in actions]
    assert positions == sorted(positions)
    actions = ("학생 실습 → 학생 IDE 열기", "수령 코드 발급", "코드로 연결",
               "연습한 .py 가져오기", "main.py에 적용", "본인 작업물 확인 후 제출", "교수자 화면 열기",
               "공용 실습 종료", "수업 종료")
    positions = [ide.index(label) for label in actions]
    assert positions == sorted(positions)
    assert instructions.count("<li>") == 6


def test_adapter_rejects_different_templates_and_unverified_images():
    source = showcase["guide"]()
    for invalid in (b"", source[:-1], source.replace(b"default-src 'none'", b"default-src *"),
                    source.replace(b"base64,iVBOR", b"base64,iVBOS", 1), adapt(source)):
        with pytest.raises(ValueError, match="R10.14"):
            adapt(invalid)
