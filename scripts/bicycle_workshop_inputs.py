"""Read the reviewed 25-minute bicycle lesson. The result is instructor-only.

Never generate a student download from this object. Its exports.student is the
unaltered, independently pinned public practice ZIP. exports.instructor is the
1.5 faculty upload, not the older instructor.zip beside the practice page.
"""

from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
from zipfile import BadZipFile, ZipFile


PINS = {
    "student/practice.html": "1a9cb04fe924928d2dbd94272caa9c8e4a5617204833495a9d27e67409a3bc2a",
    "student/practice.zip": "d5cee30731a026d01a55a6e193a4a51465d63688481ae5295afd3697599e5f94",
    "student/starter.zip": "68627a345c5c9a2634fbb41ebb4e54bc542aacdae1b70d95039c08b4aacee6d8",
    "instructor-only/1-60.py": "173c594836d90fcf99215a97bc1a4fcf8ea016b693bcdc066a2735eb7b60cc0f",
    "instructor-only/2-100.py": "84dcbbb9580bb1406809d6e7a19632bbb4e8db4e3db0e59d9760f6f1fdc79005",
}
INSTRUCTOR_SHA256 = "205486705c67c7e634c612bf2000cbf8c392e2932ef1cc2bc995eade57b51077"
RULES = ((25, 0, True), (55, 1400, True), (26, 700, True), (71, 2800, False), (220, 4200, False))
PAGE = "Autograde-Python-Lab.html"
MARKER = '<script type="application/json" id="data">'


def _read(path: Path, pin: str) -> bytes:
    path = Path(os.path.abspath(path))
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= 20 << 20
            or path.resolve(strict=True) != path):
        raise ValueError(f"Use the original regular file: {path.name}")
    with path.open("rb") as stream:
        raw = stream.read(info.st_size + 1)
    if len(raw) != info.st_size or sha256(raw).hexdigest() != pin:
        raise ValueError(f"Unexpected workshop SHA256: {path.name}")
    return raw


def _members(raw, *names, limit=128 << 10):
    # All nested ZIP bytes are covered by the outer archive pin. Nothing is
    # extracted to disk, executed or selected by scanning the input folder.
    with ZipFile(BytesIO(raw)) as archive:
        if (sorted(archive.namelist()) != sorted(names)
                or sum(item.file_size for item in archive.infolist()) > limit):
            raise ValueError("Unexpected workshop ZIP contents")
        return {name: archive.read(name) for name in names}


def _lesson(teacher, files):
    archive = _members(teacher, "document.json", "download-info.json", "grading.zip",
                       "negative.zip", "solution.zip", "starter.zip")
    document = json.loads(archive["document.json"])
    grading = _members(archive["grading.zip"], "negative/main.py", "solution/main.py", "tests.json")
    tests = document["tests"]
    if (document["language"] != "python" or document["negative_score"] != 60
            or json.loads(grading["tests.json"]) != {"negative_score": 60, "tests": tests}
            or len(tests) != len(RULES)):
        raise ValueError("The published settings and the private five-case rubric must agree")
    cases = []
    for test, (minutes, fee, public) in zip(tests, RULES, strict=True):
        if (test["input"] != f"{minutes}\n" or test["output"] != f"{fee}\n"
                or test["public"] is not public or test.get("practice", False) is not public
                or test["weight"] != 20
                or not all(isinstance(test[key], str) and test[key].strip() for key in ("title", "hint", "evaluation"))):
            raise ValueError("Unexpected bicycle fee, visibility, feedback or points")
        cases.append(dict(label=test["title"], stdin=test["input"], expected=test["output"],
                          points=int(test["weight"]), public=public,
                          hint=test["hint"], evaluation=test["evaluation"]))

    if archive["starter.zip"] != files["student/starter.zip"]:
        raise ValueError("Student and instructor starter archives differ")
    starter = _members(archive["starter.zip"], "main.py", "README.md")
    lesson = dict(title=document["title"], task=document["description"],
                  starter=starter["main.py"].decode("utf-8"), cases=cases)
    for code, name, source in (("partial", "negative", "instructor-only/1-60.py"),
                               ("solution", "solution", "instructor-only/2-100.py")):
        main = _members(archive[name + ".zip"], "main.py")["main.py"]
        if main != files[source] or main != grading[name + "/main.py"]:
            raise ValueError("The demonstration and grading programs differ")
        lesson[code] = main.decode("utf-8")
    return lesson, starter["README.md"].decode("utf-8")


def _runtime(files, lesson, readme):
    html = files["student/practice.html"]
    if _members(files["student/practice.zip"], PAGE, limit=20 << 20)[PAGE] != html:
        raise ValueError("The exported practice page differs from the reviewed page")
    page = html.decode("utf-8")
    if page.count(MARKER) != 1:
        raise ValueError("Expected a single practice payload")
    data = json.loads(page.split(MARKER, 1)[1].split("</script>", 1)[0])
    if (set(data) != {"lessons", "assets", "worker", "bridge", "notices", "version", "pyodide"}
            or data["version"] != "3.12.7" or data["pyodide"] != "0.27.7"
            or set(data["assets"]) != {"pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"}
            or not data["worker"] or not data["bridge"] or not data["notices"]):
        raise ValueError("Unexpected offline Python runtime")

    public = [dict(name=test["label"], input=test["stdin"], output=test["expected"])
              for test in lesson["cases"] if test["public"]]
    expected = dict(id="assigned", topic="수업 과제", title=lesson["title"], task=lesson["task"],
                    starter=lesson["starter"], cases=public)
    if data["lessons"] != [expected]:
        raise ValueError("Only the public assignment with its three examples belongs in the student ZIP")

    # Also guard against private snippets outside the lesson (including the
    # HTML around the runtime). HTML and ZIP pins protect opaque assets.
    blocked = ["grading.zip", "solution.zip", "negative.zip"]
    for code in (lesson["partial"], lesson["solution"]):
        blocked.append(code)
        blocked.extend(line.strip() for line in code.splitlines() if line.strip() not in lesson["starter"])
    for test in lesson["cases"]:
        if not test["public"]:
            blocked.extend((test["label"], test["hint"], test["evaluation"], test["stdin"], test["expected"]))
    for text in blocked:
        if (text in readme or text in page or json.dumps(text, ensure_ascii=False)[1:-1] in page):
            raise ValueError("Private grading material appears in student files")
    return data


def collect(folder: Path, instructor: Path) -> dict:
    """Return self-contained JSON-serializable data for the instructor view."""
    files = {name: _read(folder / name, pin) for name, pin in PINS.items()}
    teacher = _read(instructor, INSTRUCTOR_SHA256)
    try:
        lesson, readme = _lesson(teacher, files)
        runtime = _runtime(files, lesson, readme)
    except (BadZipFile, KeyError, TypeError) as exc:
        raise ValueError("Invalid workshop archive or lesson schema") from exc
    return dict(runtimeData=runtime, lesson=lesson,
                exports=dict(student=b64encode(files["student/practice.zip"]).decode("ascii"),
                             instructor=b64encode(teacher).decode("ascii")))
