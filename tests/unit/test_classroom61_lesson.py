"""Offline classroom guide and role-only exports from the packaged .61 HTML."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from scripts.classroom61 import lesson

WEB = Path(__file__).resolve().parents[2] / "web"


@pytest.mark.parametrize("edition", [None, True, 61, [], "Google", "standard ", "google\n", "<script>"])
def test_reject_unknown_login_modes(edition):
    with pytest.raises(ValueError):
        lesson.render(edition)


@pytest.mark.parametrize("edition, expected", [
    ("standard", "8bc8f2245debb9408b134891f88dc2bd63a5fedc3c3f7b9ce4e42769e10cc0ef"),
    ("google", "edcc8a7713989248ac1f5713a76b63f2e86038ec2e7e95f29367ec44aa8e5645"),
])
def test_handout_template_has_only_pinned_inline_code(edition, expected):
    raw = lesson.render(edition)
    assert sha256(raw).hexdigest() == expected
    page = raw.decode()
    assert "R10.49.61" in page and page.count("R10.49.") == 1
    assert ("Google 계정으로 계속" in page) == (edition == "google")
    assert ("학번,이메일" in page) == (edition == "google")
    assert re.findall(r'href="([^"]*)"', page) == ["../START.html#classroom", "#teacher", "#student", "#operator"]
    for text in ("운영 상태 다시 확인", "접수번호만 조회", "명단 확인 대기", "공용 좌석 교대",
                 "실행 결과 연결", "Git 저장 완료", "이전 최고점", "읽기 전용", "@media print",
                 "prefers-color-scheme:dark", "connect-src 'none'", "form-action 'none'"):
        assert text in page
    for text in ("unsafe-inline", "unsafe-eval", "localStorage", "sessionStorage", "fetch(",
                 "document.cookie", "XMLHttpRequest", "<iframe", "innerHTML", " src=", " action="):
        assert text not in page
    for tag in ("style", "script"):
        body, = re.findall(rf"<{tag}>(.*?)</{tag}>", page, flags=re.DOTALL)
        pin = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page


DOM = r"""
const assert = require('node:assert/strict');
const {JSDOM} = require('jsdom');
const raw = require('node:fs').readFileSync(0,'utf8');
const dom = new JSDOM(raw,{url:'file:///classroom/START.html#student',runScripts:'outside-only'});
const w = dom.window, doc=w.document, one=selector=>doc.querySelector(selector);
const edition=process.argv[1];
const saved=[];
w.scrollTo=()=>{};
w.Blob=Blob;
w.URL.createObjectURL=file=>{saved.push({file}); return "blob:mock";};
w.HTMLAnchorElement.prototype.click=function(){saved.at(-1).name=this.download;};
w.eval(one("script").textContent);
function change(selector,value,event='input'){
  const node=one(selector);
  node.value=value;
  node.dispatchEvent(new w.Event(event,{bubbles:true}));
}
function apply(portal,ide=''){
  change('#portal',portal);
  change('#ide',ide);
  one('#apply').click();
}
(async()=>{
  assert.equal(one('#method').disabled,edition==='standard');
  assert.equal(one('nav [aria-current=page]').hash,'#student');
  assert.equal(one('#save').textContent,'학생 안내 저장');
  const base='https://portal.campus.test', api=base+':20000';
  const suffix='/app/student?course_key=come2201-26_01';
  for (const invalid of ['http://school.test','https://localhost','https://room.localhost',
      'https://127.0.0.1:20010','https://127.1','https://user:secret@campus.test','https://portal.example.edu',
      base+':18080',base+'/app/student?course_key=_abc',base+'/app/student?course_key='+'a'.repeat(97),
      base+suffix+'&token=secret',base+suffix+'#abc',base+'/instructor']){
    apply(invalid);
    assert.equal(one('#portal').getAttribute('aria-invalid'),'true',invalid);
    one('#save').click();
    assert.equal(saved.length,0);
  }
  for(const invalid of [base+':443','https://127.0.0.1',api+'/v1',base+'/bad?code=secret']){
    apply(base,invalid);
    assert.equal(one('#ide').getAttribute('aria-invalid'),'true',invalid);
    assert.equal(one('.route a'),null);
  }
  for(const mode of edition==='google'?['google','portal']:['portal']){
    change('#method',mode,'change');
    apply(base+':443'+suffix,api);
    assert.equal(one('#teacher .route a').href,base+'/instructor');
    assert.equal(one('#student .route a').href,base+suffix);
    assert.equal(one('#ide-instructions code').textContent,api);
    one('#save').click();
    const {file,name}=saved.at(-1);
    assert.equal(name,'Autograde-student-'+mode+'-R10.49.61.html');
    const html=await file.text();
    const handout=new JSDOM(html).window.document;
    assert(!handout.querySelector('script,form,input,button,nav,#teacher,#operator,[hidden],select'));
    assert.equal(handout.querySelectorAll('a').length,1);
    assert.equal(handout.querySelector('a').href,base+suffix);
    assert.equal(handout.querySelector('a').rel,'noopener noreferrer');
    assert.equal(handout.querySelector('#ide-instructions code').textContent,api);
    assert(html.includes("script-src 'none'"));
    assert.equal(html.includes('Google 계정으로 계속'),mode==='google');
    assert.equal(html.includes('활성화 코드'),mode==='portal');
    for(const privateText of ['../START.html','/instructor','학번,이메일','정답','오답','채점기','ZIP'])
      assert(!html.includes(privateText));
  }
  change('#portal','https://192.168.1.20:20010');
  assert.equal(one('.route a'),null);
  assert(one('#ide-instructions').hidden);
  change('#ide','');
  const before=saved.length;
  one('#save').click();
  assert.equal(saved.length,before); // New address needs a second confirmation.
  one('#save').click();
  const handout=await saved.at(-1).file.text();
  assert(handout.includes('https://192.168.1.20:20010/app/student'));
  assert(!handout.includes(api) && !handout.includes(suffix));
  w.dispatchEvent(new w.Event('pagehide'));
  assert(!one('#portal').value && !one('#ide').value && !one('.route a'));
})().catch(error=>{console.error(error);process.exitCode=1;}).finally(()=>w.close());
"""


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_only_the_student_role_and_selected_login_leave_the_worksheet(edition):
    node = shutil.which("node")
    if not node or not (WEB / "node_modules/jsdom").is_dir():
        pytest.skip("Node and the web project's jsdom are required")
    subprocess.run([node, "-e", DOM, edition], input=lesson.render(edition),
                   check=True, timeout=15, cwd=WEB)
