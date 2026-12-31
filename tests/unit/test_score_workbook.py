"""Check all 499 course combinations and the private/public boundary."""
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import ZipFile

import pytest

from scripts.score_workbook import build, handoff
from scripts.score_workshop import problems
from autograde.python_term_archive import read_archive


@pytest.fixture(scope="module")
def rows():
    return [build.faculty._row(key, value)
            for key, choices in problems.PARAMETERS.items() for value in choices]


@pytest.fixture(scope="module")
def payload():
    path = os.environ.get("AUTOGRADE_SCORE_LAB")
    lab = Path(path) if path else build.HERE.parents[2] / "output/Autograde-Student-Bicycle-6eaa5c454d.zip"
    if not path and not lab.exists():
        pytest.skip("Set AUTOGRADE_SCORE_LAB for the standalone classroom runtime")
    return build.faculty.collect(lab)


def unpack(raw):
    with ZipFile(BytesIO(raw)) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
        assert len(contents) == len(archive.namelist())
        return contents


def test_whole_parameter_space_of_the_browser_exporter(rows):
    if not shutil.which("node"):
        pytest.skip("Node.js required to run the browser ZIP encoder")
    names = list(problems.PARAMETERS)
    variants = [[None, *values] for values in problems.PARAMETERS.values()]
    combinations = list(product(*variants))[1:]
    data = []
    for row in rows:
        readme = unpack(b64decode(row["starter"]))["README.md"].decode()
        data.append(dict(row, publicReadme=readme))
    # Exercise the actual browser functions with small inert HTML surroundings.
    source = (build.HERE / "faculty.js").read_text()
    code = """
const {rows, combinations} = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const payload = {rows, workbook:{before:"",footer:""},tail:""};
const selected = {}, location = {hash:""}, $ = () => ({});
""" + source + """
async function emit() {
  for (const choices of combinations) {
    included.clear();
    choices.forEach((value, i) => {
      if (value !== null) included.add(packKinds[i]);
      selected[packKinds[i]] = value;
    });
    const selectedRows = packRows();
    const files = [studentFile, starterFiles, instructorFiles];
    const data = await Promise.all(files.map(async f =>
      Buffer.from(await f(selectedRows).arrayBuffer()).toString('base64')));
    console.log(JSON.stringify(data));
  }
}
emit().catch(e => {console.error(e);process.exitCode = 1;});
"""
    output = subprocess.check_output(["node", "--input-type=commonjs", "-e", code], timeout=60,
                                     input=json.dumps(dict(rows=data, combinations=combinations)).encode())
    by_variant = {(r["kind"], r["value"]): r for r in rows}
    assert len(combinations) == len(output.splitlines()) == 499
    for combo, line in zip(combinations, output.splitlines(), strict=True):
        body, starter, private = (b64decode(piece, validate=True) for piece in json.loads(line))
        public_zip, instructor = unpack(starter), unpack(private)
        note = instructor.pop("READ-ME.txt").decode()
        assert "교수자용" in note and "Python 학기 ZIP 가져오기" in note
        assert "비공개 초안" in note and "이전 서버" in note
        drafts = read_archive(private)
        expected = []
        for i, (kind, value) in enumerate(zip(names, combo, strict=True), 1):
            if value is None:
                continue
            row = by_variant[kind, value]
            task, = json.loads(row["studentJson"])
            expected.append(task)
            name = f"{kind}-{value}"
            assert instructor.pop(f"Autograde-Python-{name}-instructor.zip") == b64decode(row["instructor"])
            for file, raw in unpack(b64decode(row["starter"])).items():
                assert public_zip.pop(f"{i:02d}-{name}/{file}") == raw
        assert not public_zip and not instructor
        assert [doc["title"] for doc, *_ in drafts] == [task["title"] for task in expected]
        assert all(sum(t["weight"] for t in doc["tests"]) == 100 for doc, *_ in drafts)
        assert body == build.faculty._serialize(expected).encode()


def test_only_public_example_data_is_used_for_hints(rows):
    if not shutil.which("node"):
        pytest.skip("Node.js required to test feedback")
    source = (build.HERE / "student.js").read_text()
    code = 'let lesson, state;\n' + source[source.index("function publicHint("):] + """
for (lesson of JSON.parse(require('fs').readFileSync(0,'utf8'))) {
  for (const example of lesson.cases) {
    state = {code:lesson.starter};
    const starter = publicHint(example,"-1");
    state = {code:"print(1000)"};
    console.log(JSON.stringify([starter,publicHint(example,"1000")]));
  }
}
"""
    lessons = [json.loads(row["studentJson"])[0] for row in rows]
    output = subprocess.check_output(["node", "--input-type=commonjs", "-e", code], timeout=20,
                                     input=json.dumps(lessons).encode())
    assert len(output.splitlines()) == 66
    for line in output.splitlines():
        start, hint = json.loads(line)
        assert "TODO" in start and hint and "undefined" not in hint and "NaN" not in hint


def test_unchanged_runtime_and_teacher_preview_policy(payload):
    teacher = build.render(payload).decode()
    public = handoff.public_html(payload).decode()
    assert public.count('id="data"') == 1
    assert payload["tail"] in public and "workshopData" not in public
    for html in (public, teacher):
        policy = re.search('http-equiv="Content-Security-Policy" content="([^"]+)"', html)[1]
        assert all(term in policy for term in ("connect-src 'none'", "default-src 'none'"))
        assert "'unsafe-eval'" not in policy and "'unsafe-inline'" not in policy
        for tag in ("style", "script"):
            body, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.DOTALL)
            digest = "'sha256-" + b64encode(sha256(body.encode()).digest()).decode() + "'"
            assert digest in policy and digest in teacher[:1024]
    public_lessons = public.split('id="data">{"lessons":', 1)[1].split(',"worker":', 1)[0]
    assert all(set(item) == {"id", "topic", "title", "task", "starter", "cases"}
               for item in json.loads(public_lessons))
    assert "instructor" not in public_lessons and "solution" not in public_lessons


def test_mixed_or_altered_inputs_are_refused(payload):
    with pytest.raises(ValueError):
        build.render(dict(payload, rows=payload["rows"][:-1]))
    with pytest.raises(ValueError):
        build.shell(dict(payload, footer="<!-- changed -->" + payload["footer"]))
    with pytest.raises(ValueError):
        handoff.teacher_kit(b"another edition", b"")
    with pytest.raises(ValueError):
        handoff.landing(b"missing link")


def test_existing_folder_remains_intact(tmp_path):
    marker = tmp_path / "kept"
    marker.write_text("intact")
    with pytest.raises(ValueError):
        handoff.build(None, None, tmp_path.resolve())
    assert marker.read_text() == "intact"
