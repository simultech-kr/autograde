"""Practice ZIPs contain a public exercise and the trusted student runtime only."""
from base64 import b64decode, b64encode
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
from zipfile import ZIP_STORED, ZipFile

import pytest

from autograde import python_faculty


JS = Path(__file__).resolve().parents[2] / "src/autograde/workshops/faculty/faculty_student_export.js"
OPEN = '<script type="application/json" id="data">'
HEAD = """<!doctype html>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'none'">
<title>학생용 실습실</title>"""
TAIL = '\n<script>const ready = "공개 예제를 모두 통과했습니다.";</script></body></html>'
ASSETS = {k: b64encode(k.encode()).decode() for k in ("pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")}
NOTICE = dict(title="학생용 구성 요소", url="https://example.invalid/", text="license " * 1024)


def node(expression):
    exe = shutil.which("node")
    if not exe:
        pytest.skip("Node.js is required for the offline export checks")
    runtime = dict(studentShell=[b64encode(s.encode()).decode() for s in (HEAD, TAIL)],
                   version="3.12.7", pyodide="0.27.7", notices=[dict(NOTICE, internal="PRIVATE_NOTICE")],
                   worker="offline worker", bridge="<script>bridge()</script>",
                   assets=dict(ASSETS, internal="PRIVATE_ASSET"), lessons=["PRIVATE_ORIGINAL_BANK"],
                   other="PRIVATE_TEACHER_FILE")
    code = JS.read_text(encoding="utf-8")
    assert "<script>" not in code.lower() and "</script>" not in code.lower()
    script = ('"use strict";\n' + python_faculty._utilities() + "\n" + code +
              "\nconst assert=require('node:assert/strict');\nconst data=" + json.dumps(runtime) +
              ";\nconst bank=" + json.dumps(python_faculty._examples()) + ";\n" +
              "const encode=bytes=>Buffer.from(bytes).toString('base64');\n" +
              "(async()=>{\n" + expression + "\n})().catch(err=>{console.error(err);process.exitCode=1;});\n")
    result = subprocess.run([exe, "-"], input=script.encode(), capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr.decode()
    return result.stdout


def unpack(raw, *, stored=False):
    with ZipFile(BytesIO(raw)) as z:
        assert z.namelist() == ["Autograde-Python-Lab.html"]
        item = z.infolist()[0]
        assert not z.comment and not item.comment and not item.extra
        if stored:
            assert item.compress_type == ZIP_STORED
        page = z.read(item).decode()
    assert page.startswith(HEAD + OPEN) and page.endswith("</script>" + TAIL)
    assert page.count(OPEN) == 1 and "PRIVATE_" not in page
    body = page[len(HEAD + OPEN):-len("</script>" + TAIL)]
    assert "<" not in body
    payload = json.loads(body)
    [lesson] = payload.pop("lessons")
    assert payload == dict(worker="offline worker", bridge="<script>bridge()</script>", version="3.12.7",
                           pyodide="0.27.7", assets=ASSETS, notices=[NOTICE])
    return lesson


def test_all_twelve_edits_omit_grading_data_and_unselected_public_tests():
    archives = json.loads(node("""
        const output=[];
        for(const draft of bank){
          draft.solution+="# PRIVATE_ANSWER";
          draft.negative+="# PRIVATE_WRONG";
          draft.student_key="PRIVATE_STUDENT";
          for(const t of draft.tests){
            t.hint="PRIVATE_HINT";
            t.evaluation="PRIVATE_EVAL";
            t.extra="PRIVATE_EXTRA";
          }
          draft.tests.push({title:"PRIVATE_UNSELECTED",input:"PRIVATE_INPUT",output:"PRIVATE_EXPECTED",
                            weight:1,public:true,practice:false});
          const bytes=await studentPracticeZip(draft);
          assert.ok(bytes instanceof Uint8Array);
          output.push(encode(bytes));
        }
        process.stdout.write(JSON.stringify(output));
    """))
    assert len(archives) == 12
    for raw, original in zip(archives, python_faculty._examples(), strict=True):
        exercise = unpack(b64decode(raw))
        tests = [dict(name=t["title"], input=t["input"], output=t["output"]) for t in original["tests"]
                 if t["public"] and t.get("practice")]
        assert exercise == dict(id="assigned", topic="수업 과제", title=original["title"],
                                task=original["task"], starter=original["starter"], cases=tests)


@pytest.mark.parametrize("stream", ["undefined", "class {constructor(){throw Error('unavailable')}}"])
def test_html_and_unicode_round_trip_without_raw_deflate(stream):
    raw = node("globalThis.CompressionStream = " + stream + ";\n" + r"""
        const d=bank[0];
        d.title='<!--</script><img src=x onerror=alert(1)> 🐍';
        d.task='한'.repeat(19990)+'<script>';
        d.starter='# </script><script>err()</script>\npass\n';
        d.tests=Array.from({length:5},(_,i)=>({
            title:'</script>', input:i+'x'.repeat(4095), output:'<tag>\n', public:true, practice:true, weight:20}));
        const exportPending=studentPracticeZip(d);
        d.tests[0].input='PRIVATE_REPLACED';
        d.task='PRIVATE_EDIT';
        process.stdout.write(await exportPending);
    """)
    lesson = unpack(raw, stored=True)
    assert lesson["title"] == '<!--</script><img src=x onerror=alert(1)> 🐍'
    assert lesson["task"] == "한" * 19990 + "<script>"
    assert lesson["starter"] == "# </script><script>err()</script>\npass\n"
    assert lesson["cases"] == [dict(name="</script>", input=str(i) + "x"*4095, output="<tag>\n") for i in range(5)]


def test_reject_malformed_or_ambiguous_exercises_and_wrong_student_shell():
    node(r"""
      const bad=async change=>{
        const d=structuredClone(bank[0]);
        change(d);
        await assert.rejects(studentPracticeZip(d),e=>!e.message.includes('PRIVATE_'));
      };
      await bad(d=>d.starter="# comment\n"+d.solution);
      await bad(d=>d.starter="가".repeat(11000));
      await bad(d=>d.task="\ud800");
      await bad(d=>d.tests=[]);
      await bad(d=>d.tests=[null]);
      await bad(d=>d.tests[0].title={toJSON:()=>"PRIVATE_WRONG"});
      await bad(d=>d.tests[0].input="가".repeat(1400));
      await bad(d=>d.tests[0].output="PRIVATE_\0");
      await bad(d=>d.tests[0].practice=false);
      await bad(d=>d.tests[1].practice="yes");
      await bad(d=>d.tests[1].practice=true);
      await bad(d=>d.tests[1].public="true");
      await bad(d=>Object.assign(d.tests[1],{input:d.tests[0].input,output:d.tests[0].output}));
      await bad(d=>d.tests=Array(6).fill(d.tests[0]));
      const original=structuredClone(data);
      for(const change of [()=>data.worker=null,()=>data.assets["python_stdlib.zip"]="????",
          ()=>data.notices=[null],()=>data.studentShell=[],
          ()=>data.studentShell[0]=encode("bad shell"),()=>data.studentShell[1]=encode(new Uint8Array([255])),
          ()=>data.studentShell[1]=encode('<script>"공개 예제 3개를 통과했습니다."</script></html>')]){
        change();
        await assert.rejects(studentPracticeZip(bank[0]),/실행 환경/);
        Object.assign(data,structuredClone(original));
      }
    """)
