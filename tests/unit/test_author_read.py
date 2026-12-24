"""Local editor import against the actual course export and offline writer."""
import io
import json
from pathlib import Path
import shutil
import subprocess
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest

from autograde import assignment_admin as admin
from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads

SEMESTER = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester"


def read(raw, *, round_trip=False):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise the browser ZIP reader")
    script = '"use strict";\n' + "\n".join(
        (SEMESTER.parents[2] / "src/autograde/workshops/faculty" / filename).read_text(encoding="utf-8")
        for filename in ("author_archive.js", "author_read.js")
    ) + """
(async()=>{
  const input=require("node:fs").readFileSync(0);
  const view=Buffer.concat([Buffer.alloc(5),input]).subarray(5);
  try {
    let lesson=await readAssignmentArchive(view);
    if(process.argv[1]==="rewrite"){
      lesson=await readAssignmentArchive(assignmentArchive(lesson,lesson.negative_score));
    }
    console.log(JSON.stringify(lesson));
  } catch(error) {
    console.log(JSON.stringify({error:error.message}));
  }
})();
"""
    result = subprocess.run([node, "-e", script, "rewrite" if round_trip else "read"],
                            input=raw, capture_output=True, check=True, timeout=15)
    return json.loads(result.stdout)


def unpack(content):
    with ZipFile(io.BytesIO(content)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def pack(files, compression=ZIP_DEFLATED):
    out = io.BytesIO()
    with ZipFile(out, "w", compression=compression) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


@pytest.fixture
def signal(monkeypatch):
    monkeypatch.syspath_prepend(str(SEMESTER))
    import build_semester
    return build_semester.teacher_archive("02-signal")


def expected(doc, archives):
    values = {role: unpack(archive)["main.py"].decode() for role, archive in archives.items()}
    return dict(title=doc["title"], task=doc["description"], **values,
                **{key: doc[key] for key in ("tests", "negative_score", "result_policy", "opens_at", "due_at")})


def test_semester_and_offline_writer_round_trip(signal):
    lesson = expected(*admin._read_assignment_archive(signal))
    assert read(signal) == lesson
    assert read(signal, round_trip=True) == lesson


@pytest.mark.parametrize("policy,count", [("score_only", 1), ("after_deadline", 50)])
def test_web_download_preserves_policy_and_non_practice_public_tests(signal, policy, count):
    doc, archives = admin._read_assignment_archive(signal)
    example = dict(doc["tests"][0], title='실습 "입력" {예제}', public=True, practice=False,
                   hint="괄호 확인", evaluation="줄바꿈", weight=2.5)
    doc.update(result_policy=policy, negative_score=0.0, opens_at="2026-02-02T00:00:00.000001Z",
               due_at="2026-03-02T00:00:00.000002Z", tests=[example] * count)
    archives["starter"] = pack({**unpack(archives["starter"]), "notes/자료.txt": "추가 설명"})
    snapshot = dict(document=doc, origin="web", release=None, assignment_id="as_private",
                    draft_id="draft_private", document_intact=True, uploads={
                        role: (raw, json.dumps(admin._upload_metadata(role, raw, "python")))
                        for role, raw in archives.items()
                    })
    contents, _, transfer = InstructorAssignmentDownloads(None)._contents(snapshot, check_transfer=True)
    assert transfer == "all"
    assert read(contents[transfer]) == expected(doc, archives)


@pytest.mark.parametrize("case", ["traversal", "extra-source", "same-name", "crc", "inconsistent-code",
                                 "settings", "duplicate-key", "hidden-practice", "unavailable",
                                 "invalid-utf8", "oversized", "editor-limit", "path-conflict", "reserved",
                                 "unsupported-policy", "broken"])
def test_rejects_malformed_and_incomplete_materials_without_echoing_private_data(signal, case):
    outer = unpack(signal)
    starter = unpack(outer["starter.zip"])
    doc = json.loads(outer["document.json"])
    if case == "traversal":
        starter["../private.txt"] = b"private"
    elif case == "extra-source":
        starter["private.py"] = b"private"
    elif case == "same-name":
        starter["Readme.md"] = b"private"
    elif case == "inconsistent-code":
        outer["solution.zip"] = pack({"main.py": b"print('private')"})
    elif case == "settings":
        doc["tests"][0]["output"] = "private"
    elif case == "hidden-practice":
        doc["tests"][0].update(public=False, practice=True)
        grading = unpack(outer["grading.zip"])
        grading["tests.json"] = json.dumps({key: doc[key] for key in ("tests", "negative_score")})
        outer["grading.zip"] = pack(grading)
    elif case == "unavailable":
        info = json.loads(outer["download-info.json"])
        info["unavailable"] = {"solution": "private"}
        outer["download-info.json"] = json.dumps(info)
    elif case == "invalid-utf8":
        starter["main.py"] = b"\xffprivate"
    elif case == "oversized":
        starter["main.py"] = b"x" * (512 * 1024 + 1)
    elif case == "editor-limit":
        starter["main.py"] = ("🌠" * 12001).encode()
    elif case == "path-conflict":
        starter["MAIN.py/notes.txt"] = b"private"
    elif case == "reserved":
        starter["aux.txt"] = b"private"
    elif case == "unsupported-policy":
        doc["result_policy"] = "private"
    outer["document.json"] = json.dumps(doc)
    if case == "duplicate-key":
        outer["document.json"] = '{"t\\u0069tle":"private",' + outer["document.json"][1:]
    outer["starter.zip"] = pack(starter, ZIP_STORED)
    if case == "crc":
        # Recompute the outside CRC while leaving a corrupt nested member.
        outer["starter.zip"] = outer["starter.zip"].replace(starter["README.md"], b"X" * len(starter["README.md"]))
    raw = pack(outer)
    failure = read(raw[:-1] if case == "broken" else raw)
    assert set(failure) == {"error"}
    assert failure["error"] and "private" not in failure["error"]
