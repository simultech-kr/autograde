"""Portal lab repackaging with small stand-ins for the offline Python runtime."""
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from runpy import run_path
from zipfile import ZipFile

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
BUILD = run_path(str(SCRIPTS / "portal_labs.py"))["build"]
PAGE = "Autograde-Python-Lab.html"
TASK = ("Python 3으로 `main.py`를 실행하고 위 예시를 하나씩 입력해 보세요.\n"
        "완성한 `main.py`를 과제 폴더 최상위에 저장하고 제출하세요.")
JS = ('const done="공개 연습 예제를 모두 통과했습니다. main.py를 저장한 뒤 수업 IDE에서 공식 제출하세요.";\n'
      'const title="3. 직접 풀어 보기";\n'
      'const guide="코드 선택에서 시작 코드를 고르거나 직접 입력으로 다른 값을 시험하세요. '
      '이 연습은 서버에 제출되지 않습니다. 공식 제출과 성적 확인은 수업 IDE에서 진행하세요.";')


def pin(script):
    return "sha256-" + b64encode(sha256(script.encode()).digest()).decode()


def fixture(tmp_path, monkeypatch, *, mismatched=False, bad_csp=False, extra=False):
    # The instructor shell and logic are the actual shipping templates.
    demo = SCRIPTS / "python_live"
    script = (demo / "teaching.js").read_text(encoding="utf-8")
    private = (demo / "shell.html").read_text(encoding="utf-8")
    public_data = {"worker": "unchanged", "assets": "wasm", "bridge": "frame", "starter": "print(0)",
                   "cases": [{"input": "41", "output": "1500"}], "task": TASK}
    public = (f'<meta content="script-src \'{pin(JS if not bad_csp else "wrong")}\'">'
              f'<script type="application/json" id="data">{json.dumps(public_data, ensure_ascii=False)}</script>'
              f'<script>{JS}</script>').encode()
    lab = b64encode(public if not mismatched else b"other lesson").decode()
    exercise = json.dumps({"solution": "PRIVATE", "lab": lab}, separators=(",", ":"))
    faculty = private.replace("@@DATA@@", exercise).replace("@@JS@@", script).replace(
        "@@POLICY@@", f"script-src '{pin(script)}'")
    teacher = tmp_path / "teacher.html"
    teacher.write_bytes(faculty.encode())
    student = tmp_path / "student.zip"
    with ZipFile(student, "w") as archive:
        archive.writestr(PAGE, public)
        if extra:
            archive.writestr("solution.py", b"PRIVATE")
    for key, data in (("TEACHER_PIN", teacher.read_bytes()), ("STUDENT_PIN", student.read_bytes()),
                      ("PAGE_PIN", public)):
        monkeypatch.setitem(BUILD.__globals__, key, sha256(data).hexdigest())
    return teacher, student, public_data


def payload(page, name):
    return json.loads(page.split(f'id="{name}">', 1)[1].split("</script>", 1)[0])


def test_student_download_and_teacher_export_match_and_keep_runtime(tmp_path, monkeypatch):
    teacher, student, original = fixture(tmp_path, monkeypatch)
    inputs = teacher.read_bytes(), student.read_bytes()
    faculty, archive = BUILD(teacher, student)
    assert BUILD(teacher, student) == (faculty, archive)
    assert (teacher.read_bytes(), student.read_bytes()) == inputs
    with ZipFile(BytesIO(archive)) as lab:
        assert lab.namelist() == [PAGE]
        assert lab.getinfo(PAGE).date_time == (1980, 1, 1, 0, 0, 0)
        page = lab.read(PAGE)
    assert b"PRIVATE" not in page
    exercise = payload(faculty.decode(), "exercise")
    assert exercise["solution"] == "PRIVATE"
    assert b64decode(exercise["lab"], validate=True) == page
    data = payload(page.decode(), "data")
    assert "웹에서 공식 제출" in data["task"] and "최상위" not in data["task"]
    assert data == {**original, "task": data["task"]}
    for html in (faculty.decode(), page.decode()):
        head, body = html.split("<script>")
        script = body.split("</script>", 1)[0]
        assert f"script-src '{pin(script)}'" in head
        assert "웹에서 공식 제출" in script and "이 코드로 공식 제출" in script
        assert "수업 IDE" not in html and "990003" not in html and "Mac 모의" not in html
    assert "첫 모의 제출" in faculty.decode() and "브라우저 실습 허용" in faculty.decode()
    assert "아직 제출되지 않았습니다" in page.decode()


@pytest.mark.parametrize("flag, reason", [("mismatched", "포함된"), ("bad_csp", "검증값"), ("extra", "파일 구성")])
def test_refuse_inconsistent_labs_even_with_matching_outer_pins(tmp_path, monkeypatch, flag, reason):
    teacher, student, _ = fixture(tmp_path, monkeypatch, **{flag: True})
    with pytest.raises(ValueError, match=reason):
        BUILD(teacher, student)


@pytest.mark.parametrize("side", [0, 1])
def test_reject_unreviewed_or_oversized_inputs(tmp_path, monkeypatch, side):
    teacher, student, _ = fixture(tmp_path, monkeypatch)
    path = (teacher, student)[side]
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="원본"):
        BUILD(teacher, student)
    with path.open("wb") as out:
        out.truncate(((25, 8)[side] << 20) + 1)
    with pytest.raises(ValueError, match="invalid file"):
        BUILD(teacher, student)
