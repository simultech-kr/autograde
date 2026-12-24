"""Create a portable instructor classroom. The only student output is the selected public ZIP."""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from browser_notices import extra_notices, verify_runtime
from build_preview import preview_data, render_page
from build_semester import reviewed, student_filename, verified_page
from handout_zip import make_handouts
from workshop_examples import reviewed_examples, public_copy, sample_name
from autograde import python_lab_browser as lab, python_semester as course

NAME = "Autograde-Python-Classroom-R10.26"
FACULTY = "교수자용-수업시작.html"
PROMPTS = {
    "01-studio": "녹음실을 정확히 30분 사용할 수 있는 경우는 어느 조건에 포함될까요?",
    "02-signal": "신호가 70 미만으로 떨어지면 현재 연속 길이와 지금까지의 최장 길이 중 무엇을 초기화해야 할까요?",
    "03-route": "같은 정류장으로 되돌아온 경우와 한 정류장에 머문 경우를 어떻게 구분할까요?",
    "04-votes": "같은 작품에 두 번 투표하면 첫 투표의 점수는 어디에 남아야 할까요?",
    "05-labels": "구분자가 여러 개 연달아 나오면 빈 문자열이 결과에 남을까요?",
    "06-attendance": "명단에 없는 사람이 출입한 경우 그 번호도 미확인 명단에 들어갈까요?",
    "07-ranking": "해결 수와 풀이 시간이 모두 같으면 어떤 값으로 순위를 정할까요?",
    "08-grid": "한 열의 값이 누락됐을 때 오른쪽 열의 값도 건너뛰어야 할까요?",
    "09-undo": "클립이 하나도 없을 때 취소하면 그 뒤에 들어오는 명령은 어떻게 될까요?",
    "10-summary": "합계가 같은 두 매장의 순서는 어떻게 정할까요? 정렬 기준마다 방향을 생각해 보세요.",
}


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c").encode()


def student_lesson(key):
    material = reviewed(key)
    task = material["README.md"].strip()
    title = task.splitlines()[0]
    tests = material["tests.json"]["tests"]
    cases = [{"name": t["title"], "input": t["input"], "output": t["output"]}
             for t in tests if t["public"] is True and t.get("practice") is True]
    expected = dict(id="assigned", topic="수업 과제", title=title.removeprefix("# "),
                    task=task, starter=material["starter.py"], cases=cases)
    display = "\n".join([task, expected["starter"], *(v for case in cases for v in case.values())])
    private = [material[k].strip() for k in ("solution.py", "negative.py")]
    private += [test[k] for test in tests if not test["public"] for k in ("title", "input", "hint", "evaluation")]
    if (len(cases) != 2 or len(tests) != 5 or sum(t["public"] for t in tests) != 2
            or course.public_lab(key) != expected or any(value in display for value in private)):
        raise ValueError("수업에서 검토한 공개 예제와 다릅니다. " + key)
    return expected


def public_archives(trusted, supplements, *, examples=()):
    """Keep private rubrics, hints, answer samples and edits out of the download byte path."""
    head, tail = lab.validate_template(trusted).split(lab._PREFIX, 1)
    _, suffix = tail.split(lab._SUFFIX, 1)
    # Only add the extra notices to the authenticated student template's existing data.
    end = suffix.index(b"</script>")
    payload = json.loads(b'{"worker":' + suffix[:end])
    verify_runtime(payload)
    payload["notices"].extend(supplements)
    verify_runtime(payload)
    packed = encoded(payload)
    if not packed.startswith(b'{"worker":'):
        raise ValueError("Unexpected runtime order")
    shared = b"," + packed[1:] + suffix[end:]
    prefixes = {key: head + lab._PREFIX + encoded([student_lesson(key)]) for key in course.STEPS}
    for item in examples:
        prefixes[item["key"]] = head + lab._PREFIX + encoded([public_copy(item)])
    return make_handouts(prefixes, shared)


def base64_text(data):
    return b64encode(data).decode("ascii")


def render(template):
    trusted = verified_page(template)
    extra = extra_notices()
    data = preview_data(trusted)
    # Keep these two optional lessons separate from the ten-week curriculum.
    examples = data["examples"] = reviewed_examples(data["lessons"])
    shared, entries = public_archives(trusted, extra, examples=examples)
    data["notices"].extend(extra)
    verify_runtime(data)
    if set(PROMPTS) != set(course.STEPS) or set(entries) != set(PROMPTS) | {"bus", "loop"}:
        raise ValueError("회차별 배포 파일을 확인하세요.")
    data["publicBody"] = base64_text(shared)
    # Only the authenticated student shell may be used for a newly authored handout.
    # The variable data block is rebuilt from an explicit public projection in the browser.
    prefix, rest = trusted.split(b'<script type="application/json" id="data">', 1)
    data["studentShell"] = [base64_text(prefix),base64_text(rest.split(b"</script>",1)[1])]
    for lesson in data["lessons"] + examples:
        key = lesson["key"]
        header, trailer = entries[key]
        archive = header + shared + trailer
        if key in PROMPTS:
            lesson["prompt"] = PROMPTS[key]
            name = student_filename(key)
        else:
            name = sample_name(key, "student")
        lesson["handout"] = dict(name=name, start=base64_text(header), end=base64_text(trailer),
                                 digest=sha256(archive).hexdigest())
    return render_page(data, "classroom").replace(b"@CLASSROOM_RELEASE@", NAME.rsplit("-", 1)[1].encode(), 1)


def build(template, output):
    if os.path.lexists(output):
        raise ValueError("새 출력 폴더를 지정하세요.")
    html = render(template)
    with TemporaryDirectory(dir=output.parent, prefix=".classroom-") as tmp:
        folder = Path(tmp) / NAME
        folder.mkdir(mode=0o700)
        (folder / FACULTY).write_bytes(html)
        with ZipFile(folder / (NAME + ".zip"), "x") as z:
            entry = ZipInfo(FACULTY)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            z.writestr(entry, html, compress_type=ZIP_DEFLATED)
        checks = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}
        (folder / "SHA256SUMS").write_text("".join(f"{h}  {k}\n" for k,h in checks.items()), encoding="utf-8")
        if os.path.lexists(output):
            raise ValueError("기존 폴더를 덮어쓸 수 없습니다.")
        folder.rename(output)
    return checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(build(args.template, args.out), ensure_ascii=False))
