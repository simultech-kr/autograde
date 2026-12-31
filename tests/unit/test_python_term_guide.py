"""Offline instructor guide, separate from the learner's public exercises."""
from hashlib import sha256
from pathlib import Path
import re
import runpy
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
transfer = runpy.run_path(str(ROOT / 'tests/isolated/check_python_term_transfer.py'))
COURSE = 'Cafe-3-Instructor-Only.zip'
PREFIX = 'Autograde-Cafe-Instructor/'


@pytest.mark.parametrize(('release', 'pin'), [
    ('R10.44', 'c49e1e7a4bb1b137a447e0816f4bae10ad58f4711a2d6fb142146189c51e87c0'),
    ('R10.45', 'f1c06694f9648366a17122267886a5dadad930714e6ea0ae49820af50c5c5cb6'),
    ('R10.46', 'c3662ee87c1c0e6356a0ad049fee70c8cf4e015936dfce6c1ea9aeb4ff7736cd'),
    ('R10.47', 'dccd5453091d2789b2d7f4980bc50649ab2d4ea551b2444918bbce53ee3f5ed8'),
    ('R10.48', '2753d4bc3a49df4c8718800c39f34a9d0c00da3109ad0edbe9918a7eb8980a5e'),
])
def test_prior_reviewed_guides_are_byte_identical(release, pin):
    page = transfer['guide_html'](release)
    assert sha256(page).hexdigest() == pin
    assert ('재제출 결과 확인하기' in page.decode()) == (release != 'R10.44')


def test_current_instructor_zip_contains_only_checked_course_guide_and_selected_screens(tmp_path):
    cafe = runpy.run_path(str(ROOT / 'scripts/build_python_first_class.py'))
    course = cafe['collection']([cafe['material'](key)[:2] for key in cafe['TOPICS']])
    screens = {f'{state}-{width}.png' for state in ('choose', 'saved') for width in (375, 1320)}
    for name in screens:
        (tmp_path / name).write_bytes(b'\x89PNG\r\n\x1a\n' + name.encode())
    (tmp_path / 'roster.csv').write_text('do not include')
    (tmp_path / 'result.json').write_text('do not include')
    target = tmp_path / 'Autograde-Cafe-Transfer-Trial-Instructor-Only.zip'
    build = transfer['instructor_guide']
    build(target, course, tmp_path)
    with ZipFile(target) as handout:
        assert sorted(handout.namelist()) == sorted(PREFIX + n for n in {'START.html', COURSE, *screens})
        assert handout.read(PREFIX + COURSE) == course
        page = handout.read(PREFIX + 'START.html').decode()
        assert 'R10.' not in page and page.count('Python 수업 시험판') == 3
        assert '입력마다 새 Python 환경' in page and '서버 제출본으로 이어서 실습' in page
        assert 'Python 답안 파일 다시 선택' in page and '접수번호만 조회' in page and '공식 제출 이력' in page
        assert '두 문제를 번갈아 풀 때' in page and '이 탭에서만 유지' in page
        assert '<!-- since' not in page and '<script' not in page
        assert set(re.findall(r'(?:href|src|srcset)="([^"]+)"', page)) == {COURSE, *screens}
        for text in ('교수자 전용', '학생에게 이 폴더나 ZIP을 보내지 마세요', '모의 분반',
                     '테스트 추가', '제출 전 확인하기', '이 코드로 공식 제출', '마감 2분 전',
                     '마감 전 작성한 코드 확인', '이전 최고점 60점', '이번 점수가 더 낮다면',
                     '전체 채점 시간 부족', '최신 접수 한 건', '선택한 접수로 채점 복구',
                     '최대 50건', '원래 답안과 접수 시각, 제출 횟수'):
            assert text in page
    with pytest.raises(FileExistsError):
        build(target, course, tmp_path)
    with pytest.raises(AssertionError):
        build(tmp_path / 'other.zip', course + b'extra', tmp_path)
    assert not (tmp_path / 'other.zip').exists()


def test_release_must_match_filename_and_loaded_server(tmp_path):
    check = transfer['check_guide_version']
    with pytest.raises(ValueError, match='name'):
        check(tmp_path / 'Transfer-R10.45-Instructor-Only.zip', 'R10.46')
    with pytest.raises(ValueError, match='name'):
        check(tmp_path / 'Transfer-R10.49-Instructor-Only.zip', 'R10.49')
    with pytest.raises(ValueError, match='wheel'):
        check(tmp_path / 'Transfer-R10.45-Instructor-Only.zip', 'R10.45')
    with pytest.raises(ValueError, match='name'):
        check(tmp_path / 'Transfer-Trial-Instructor-Only.zip', 'R10.48')
    with pytest.raises(ValueError, match='name'):
        check(tmp_path / 'Transfer-R10.48-Instructor-Only.zip', 'trial')


@pytest.mark.parametrize('pin', ['FEEDBACK_TRIAL', 'BUDGET_TRIAL', 'TERM_TRIAL', 'RUNNER_TRIAL'])
def test_matching_feedback_alone_cannot_enable_trial_guide(tmp_path, monkeypatch, pin):
    check = transfer['check_guide_version']
    target = tmp_path / 'Transfer-Trial-Instructor-Only.zip'
    check(target, 'trial')
    monkeypatch.setitem(check.__globals__, pin, '0' * 64)
    with pytest.raises(ValueError, match='wheel'):
        check(target, 'trial')
