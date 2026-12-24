"""Guard the export boundary before a professor can create a student handout."""
import shutil
from pathlib import Path
import subprocess

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester"
BASIC = r"""
const assert=require("node:assert/strict");
const sample={title:"A",task:"demo",starter:"print(-1)",solution:"print(3)",negative:"print(2)",tests:[
  {title:"practice",input:"1\n",output:"2\n",weight:10,public:true,practice:true,hint:"feedback",evaluation:"goal"},
  {title:"graded",input:"2\n",output:"3\n",weight:20,public:true,practice:false,hint:"tip",evaluation:"plan"},
  {title:"secret",input:"3\n",output:"4\n",weight:30,public:false,hint:"extra",evaluation:"private case"}
]};
"""


def node(code, modules=("author_assessment",)):
    binary = shutil.which("node")
    if binary is None:
        pytest.skip("Node is required for the offline author editor")
    faculty = SOURCE.parents[2] / "src/autograde/workshops/faculty"
    js = "\n".join(((faculty if module == "author_assessment" else SOURCE) / (module + ".js")).read_text(
        encoding="utf-8") for module in modules)
    subprocess.run([binary, "-e", js + BASIC + "\n" + code], check=True, timeout=15)


def test_handout_explicit_edition_has_no_grade_only_fields():
    node("""
checkProblem(sample);
checkTests(sample);
assert.deepEqual(publicMaterial(sample), {
 id:"assigned",topic:"수업 과제",title:"A",task:"demo",starter:"print(-1)",
 cases:[{name:"practice",input:"1\\n",output:"2\\n"}]});
sample.tests[0].practice=false;
assert.deepEqual(publicMaterial(sample).cases,[]);
newHandout(sample).then(value=>assert.equal(value,null));
""")


@pytest.mark.parametrize(("change", "message"), [
    ('sample.tests[2].input="2\\n";sample.tests[2].output="3\\n"', "공개 범위"),
    ('sample.tests[2].input="1\\n"', "예상 출력이 다릅니다"),
    ('sample.tests[0].output="한".repeat(1400)', "4,096"),
    ('sample.tests[1].output="한".repeat(3000)', "8,192"),
    ('sample.tests[2].weight=0', "배점"),
    ('sample.tests[1].weight=0.000000001', "소수점"),
    ('sample.tests[0].weight=NaN', "배점"),
    ('sample.tests=Array(6).fill(sample.tests[0])', "5개"),
    ('sample.tests=Array(51).fill(sample.tests[2])', "50개"),
    ('sample.tests=Array(6).fill({...sample.tests[2],input:"한".repeat(60000)})', "2 MiB"),
    ('sample.tests=Array(18).fill({...sample.tests[2],input:"2".repeat(60000)})', "1 MiB"),
    ('sample.starter=sample.solution', "정답과 같습니다"),
    ('sample.title="x\\u202e"', "과제명"),
])
def test_invalid_criteria_are_actionable(change, message):
    node(change + ";assert.throws(()=>{checkProblem(sample);checkTests(sample)},/" + message + "/);")


def test_criterion_reminders_include_all_scopes_without_exposing_case_names_or_inputs():
    node("""
assert.deepEqual(feedbackGaps(sample), []);
sample.tests[0].evaluation=" ";
sample.tests[1].hint="";
delete sample.tests[2].evaluation; delete sample.tests[2].hint;
assert.deepEqual(feedbackGaps(sample), [
  {index:0,field:'evaluation',label:'1번 평가 요소'},
  {index:1,field:'hint',label:'2번 힌트'},
  {index:2,field:'evaluation',label:'3번 평가 요소와 힌트'}
]);
// The web archive may omit both fields. The editor reads a blank textarea as "".
sample.tests[2].hint="";
sample.tests[2].evaluation="";
assert.equal(feedbackGaps(sample).length,3);
checkTests(sample);
""")


def test_runner_handles_more_than_one_batch_and_respects_cancellation():
    node("""
const batches=[];
runBatch=async function(source,inputs,signal){
 if(signal.aborted)throw new Error("stopped");
 batches.push(inputs.length);
 return inputs;
};
(async()=>{
 const controller=new AbortController();
 const tests=Array.from({length:50},(_,i)=>({input:String(i)}));
 assert.deepEqual(await simulate('pass',tests,controller.signal),tests.map(t=>t.input));
 assert.deepEqual(batches,[32,18]);
 controller.abort();
 await assert.rejects(simulate('pass',tests,controller.signal),/stopped/);
})().catch(e=>{console.error(e);process.exitCode=1;});
""", ("author_runner",))


def test_unexpectedly_perfect_starter_and_wrong_answer_are_not_exportable():
    node("""
const normalized=s=>s.replace(/\\r\\n/g,"\\n");
const full=sample.tests.map(t=>({stdout:t.output,error:""}));
const missed=full.map((t,i)=>i===2?{stdout:"-1\\n",error:""}:t);
let script=[];
async function simulate(){return script.shift()}
function assignmentArchive(){throw new Error("export should have been blocked")}
(async()=>{
 for(const [role,responses] of [["solution",[missed]],["negative",[full,full]],
                              ["starter",[full,missed,full]],
                              ["negative",[full,[...missed.slice(0,2),{stdout:"",error:"TypeError"}]]]]){
   script=responses;
   const verdict=await preflight(sample,new AbortController().signal,()=>{});
   assert.equal(verdict.passed,false);
   assert.equal(verdict.summary.at(-1).role,role);
   assert.ok(verdict.summary.at(-1).reason);
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
""")
