"""Exercise the offline JS writer against the actual instructor archive reader."""
import io
import json
from pathlib import Path
import shutil
import stat
import subprocess
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest

from autograde import assignment_admin as admin
from autograde import assignment_documents, python_semester

WRITER = Path(__file__).resolve().parents[2] / "src/autograde/workshops/faculty/author_archive.js"


def node(expression, data=None):
    exe = shutil.which("node")
    if not exe:
        pytest.skip("Node.js is required to exercise browser ZIP generation")
    script = """
"use strict";
const assert = require("node:assert/strict");
const fixture = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const emit = bytes => process.stdout.write(bytes);
""" + WRITER.read_text(encoding="utf-8") + "\n" + expression
    return subprocess.run([exe, "-e", script], input=json.dumps(data).encode(), capture_output=True,
                          check=True, timeout=15).stdout


def unpack(raw):
    with ZipFile(io.BytesIO(raw)) as archive:
        assert len(set(archive.namelist())) == len(archive.namelist())
        assert all(stat.S_ISREG(i.external_attr >> 16) for i in archive.infolist())
        assert archive.testzip() is None
        return {name: archive.read(name) for name in archive.namelist()}


def sample():
    return dict(
        title="온도계 🌡 01", task="여러 줄 입력을 처리하세요.\n\n## 출력\n정수 한 줄",
        starter="# 값 읽기\nx = int(input())\n", solution="print(int(input()) + 1)\n",
        negative="print(abs(int(input()) + 1))\n", private_note="do not serialize",
        tests=[
            dict(title="공개_한글 🎵 ~ <실습>", input="2\n", output="3\n", weight=60.5,
                 evaluation="평가", hint='수정 "weight":37', public=True, practice=True),
            dict(title="공개, 연습 제외", input="~\n", output="~~~~\n", weight=5, public=True),
            dict(title="추가 검증", input="-143\n", output="-142\n", weight=34.5, public=False,
                 practice=False, hint="절댓값 확인", evaluation="음수"),
        ])


def test_transfer_preserves_float_weights_and_explicit_practice_examples_only():
    lesson = sample()
    raw = node("""
      const bytes = assignmentArchive(fixture,65.5);
      assert.deepEqual(bytes,assignmentArchive(fixture,65.5));
      emit(bytes);
    """, lesson)
    assert b"do not serialize" not in raw
    doc, roles = admin._read_assignment_archive(raw)
    assert doc == dict(title=lesson["title"], description=lesson["task"], mode="direct",
                       language="python", platform="linux", result_policy="immediate",
                       opens_at=None, due_at=None, tests=lesson["tests"], negative_score=65.5)
    assert set(admin._draft_uploads(roles, "python")) == {"starter", "negative", "solution"}
    starter = unpack(roles["starter"])
    assert starter == {"main.py":lesson["starter"].encode(),
                       "README.md":assignment_documents.starter_readme(doc).encode()}
    for text in ("추가 검증","-143","수정","연습 제외","음수","절댓값",lesson["negative"],lesson["solution"]):
        assert all(text.encode() not in entry for entry in starter.values())
    contents = unpack(raw)
    assert json.loads(contents["download-info.json"])["assignment_id"] is None
    grading = unpack(contents["grading.zip"])
    tests = json.loads(grading["tests.json"])
    assert type(tests["negative_score"]) is float
    assert all(type(item["weight"]) is float for item in tests["tests"])
    for role in ("negative", "solution"):
        assert unpack(roles[role]) == {"main.py":lesson[role].encode()}
        assert grading[role + "/main.py"] == lesson[role].encode()


@pytest.mark.parametrize("key", python_semester.STEPS)
def test_ten_lesson_archives_import_with_their_actual_answer_and_practice_selection(key):
    material = python_semester.lesson(key)
    title, body = material["README.md"].strip().split("\n", 1)
    source = dict(title=title.removeprefix("# "), task=body.strip(), starter=material["starter.py"],
                  negative=material["negative.py"], solution=material["solution.py"], **material["tests.json"])
    raw = node("emit(assignmentArchive(fixture,fixture.negative_score));",source)
    document, roles = admin._read_assignment_archive(raw)
    assert document["negative_score"] == source["negative_score"]
    assert document["tests"] == source["tests"]
    assert len(admin.practice_examples(document)) == 2
    assert unpack(roles["starter"])["README.md"].decode() == assignment_documents.starter_readme(document)
    for role, archive in roles.items():
        assert unpack(archive)["main.py"] == source[role].encode()


@pytest.mark.parametrize("compress", [True,False])
def test_student_zip_contains_only_the_given_page(compress):
    raw = node("""
      const source = new TextEncoder().encode(fixture.html);
      const packed = fixture.compress ? require("node:zlib").deflateRawSync(source) : undefined;
      assert.equal(archiveCRC32(new TextEncoder().encode("123456789")),0xcbf43926);
      emit(singleZip("Autograde-Python-Lab.html",source,packed));
    """,dict(html="한글<h1>활동</h1>",compress=compress))
    assert unpack(raw) == {"Autograde-Python-Lab.html":"한글<h1>활동</h1>".encode()}
    with ZipFile(io.BytesIO(raw)) as archive:
        assert archive.infolist()[0].compress_type == (ZIP_DEFLATED if compress else ZIP_STORED)


def test_invalid_handout_names_sources_tests_and_scores_are_rejected():
    node("""
      const html = "Autograde-Python-Lab.html";
      assert.throws(()=>singleZip("../"+html,new Uint8Array(1)));
      assert.throws(()=>singleZip(html,new Uint8Array()));
      assert.throws(()=>singleZip(html,new Uint8Array(24*1024*1024+1)));
      assert.throws(()=>singleZip(html,new Uint8Array(2),"wrong"));
      for(const score of [true,NaN,100,-1]) assert.throws(()=>assignmentArchive(fixture,score));
      for(const fields of [{starter:fixture.solution},{negative:fixture.solution},
          {title:""},{tests:[]},{tests:Array(51).fill(fixture.tests[0])},
          {starter:"가".repeat(180000)}]){
        assert.throws(()=>assignmentArchive({...fixture,...fields},0));
      }
      for(const fields of [{public:false},{practice:1},{weight:true},{weight:Infinity},
          {input:"가".repeat(1500)},{output:"\\r\\n"},{title:"\\udfff"}]){
        const tests=[{...fixture.tests[0],...fields}];
        assert.throws(()=>assignmentArchive({...fixture,tests},0));
      }
    """, sample())
