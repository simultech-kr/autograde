"""Standalone operator guide and local viewer for the .51 service report."""
import json
import re
from string import Template

from scripts.portal_compact import guide
from scripts.portal_setup import diagnose


def render(version="R10.49.51", *, package=None) -> bytes:
    if not re.fullmatch(r"R[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("잘못된 운영 도구 버전입니다.")
    messages = diagnose.MESSAGES | {
        "installation": "설치 완료 기록과 대상 경로를 확인하세요. 중단된 폴더 위에 다시 설치하지 마세요.",
        "integrity": "설치 상태 대조에 실패했습니다. 기존 파일과 기록을 보존하고 원본 ZIP과 설치판을 확인하세요.",
        "configuration": "설치에 사용한 설정 파일과 원본 ZIP이 같은 설치본의 것인지 확인하세요.",
        "timeout": "점검 시간이 초과됐습니다. 서버 부하와 실행 상태를 확인하세요.",
        "interrupted": "점검이 중단됐습니다. 다른 작업이 끝난 뒤 새 점검표를 만드세요.",
        "invalid_input": "명령의 인수와 작업 폴더를 확인하세요.",
        "operation_failed": "실행 계정과 파일 접근 권한을 확인하세요.",
        "busy": "진행 중인 작업이 끝난 뒤 점검하세요. 잠금 파일은 직접 삭제하지 마세요.",
    }
    style = guide._STYLE + _STYLE
    if package:
        style += package.style
    routes = diagnose.ROUTES
    template = _PAGE
    if version == "R10.49.61":
        routes = {**routes, "instructor_login": ("교수자 로그인 준비", *routes["instructor_login"][1:])}
        template = Template(_PAGE.template.replace(
            '<h2 id="practice-title">복원 연습</h2>',
            '<h2 id="practice-title">복원 연습</h2><p>가입·수강 신청과 배정 상태, 공식 접수·채점·공개 건수, '
            'IDE 작업 저장본과 확장 배포 이력을 확인합니다. 이력이 다르면 원본을 보존하고 마지막 변경 이후의 백업을 확인하세요.</p>'
        ).replace("같은 설치판과 경로", "같은 기관 ID, 설치판과 절대 경로").replace(
            "복원이 끝나면 중지 상태에서 새 백업을 만드세요. 서버를 시작하고 새 점검표를 만든 뒤 교수자와 모의 학생이 다시 로그인해 최신 제출물과 점수를 확인하세요.",
            "복원 후 중지 상태에서 새 백업과 복원 연습을 마치세요. 시험망에서 기동하고 점검표를 다시 만드세요. 교수자와 모의 학생이 "
            "로그인과 MFA, IDE 저장본 다시 열기, 확장 승인 목록, 최신 제출과 실제 채점을 확인하세요."))
    script = guide.NAVIGATION + _SCRIPT.substitute(
        version=version,
        routes=json.dumps(routes, ensure_ascii=False),
        messages=json.dumps(messages, ensure_ascii=False))
    return template.substitute(brand=guide.BRAND.replace("설치 안내", "운영 안내"),
                            switcher=package.links("OPERATE.html") if package else "",
                            manual="OPERATE.md" if package else "README.md",
                            version=version,
                            style_hash=guide._hash(style), style=style,
                            script_hash=guide._hash(script), script=script).encode()


_PAGE = Template("""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src '$style_hash'; script-src '$script_hash'">
<title>수업 서버 운영 | Autograde</title><style>$style</style></head>
<body><a class="skip" href="#main">본문으로 이동</a>
<header><div class="bounds">$brand
<nav aria-label="주요 메뉴"><a href="#status">상태 점검</a><a href="#backup">백업</a>
<a href="#rehearse">복원 연습</a><a href="#restore">복원</a></nav></div></header>
<div class="bounds layout">
<aside aria-label="운영 안내"><div>
<strong>기관 설치형 · 시험판</strong><span>$version</span>
<nav aria-label="운영 순서"><a href="#report">01　접속 경로 확인</a>
<a href="#save">02　수업 자료 보관</a>
<a href="#practice">03　백업 검증</a>
<a href="#recover">04　새 서버에서 복원</a></nav>
<a class="manual" href="$manual">운영 안내 원문 <span aria-hidden="true">↗</span></a>
</div></aside>
<main id="main" tabindex="-1">$switcher
<section id="status" aria-labelledby="title">
<p class="label" id="report">01　기관 전산 담당자용 · $version</p>
<h1 id="title">수업 서버 운영</h1>
<p>서버에서 저장한 점검표로 포털과 IDE 연결을 확인하세요. 이 화면은 파일을 외부로 보내거나 서버를 변경하지 않습니다.</p>
<noscript><p class="alert">파일을 열려면 JavaScript를 켜세요. 아래 명령은 터미널에서 사용할 수 있습니다.</p></noscript>
<div hidden id="viewer">
<div class="actions"><input id="file" type="file" accept=".json,application/json" hidden>
<button id="choose" type="button">점검표 열기</button><button id="sample" type="button">문제 예시 보기</button>
<button id="clear" type="button" hidden>비우기</button></div>
<small>status.json만 선택하세요. 설정 파일, 비밀번호, 백업 파일은 열지 마세요.</small>
<div class="result" id="summary" role="status" aria-atomic="true"></div>
<div id="details" hidden>
<dl><div><dt>통과한 항목</dt><dd id="total"></dd></div><div><dt>서버 내부</dt><dd id="local"></dd></div>
<div><dt>공개 HTTPS</dt><dd id="remote"></dd></div></dl>
<div id="todo" hidden><strong>먼저 확인할 항목</strong><ul></ul></div>
<details id="matrix"><summary>경로별 판정 16개 확인</summary>
<div class="matrix" id="grid" role="table" aria-label="서버 내부 및 HTTPS 경로별 판정"></div></details></div>
</div>
<h3>점검표 만들기</h3>
<p>시험 장비에서 설치 계정으로 터미널을 엽니다. 작업 폴더에는
<code>Autograde-Operate.pyz</code>, <code>classroom.json</code>과 설치에 쓴 원본 서버 ZIP을 두세요.
별도로 받은 지문과 배포 자료를 대조하세요. <a href="SHA256SUMS">파일별 지문 목록</a>으로 복사 오류를 확인할 수 있습니다.</p>
<div class="command"><code>python3.12 -ISB Autograde-Operate.pyz status --json &gt; status.json</code></div>
<p>이미 같은 이름의 파일이 있다면 새 이름을 사용하세요. 터미널에서 바로 확인하려면 아래 명령을 사용하세요.</p>
<div class="command"><code>python3.12 -ISB Autograde-Operate.pyz status</code></div>
</section>
<section id="backup" aria-labelledby="backup-title"><p class="label" id="save">02　수업 자료 보관</p>
<h2 id="backup-title">백업 만들기</h2>
<p>모의 수업을 마치고 새 제출을 닫습니다. 채점이 끝났는지 확인한 뒤 서버와 자료를 쓰는 모든 작업을 중지하세요.</p>
<p>설치 폴더 밖에 전용 비공개 폴더를 만들고 예시 경로를 바꾸세요.</p>
<div class="command"><code>python3.12 -ISB Autograde-Operate.pyz backup --destination /private/vault</code></div>
<p>백업 파일과 SHA-256 지문을 분리해 보관하세요. 백업에는 개인 정보와 과제 자료가 포함될 수 있습니다. 지원 요청에 첨부하지 마세요.</p>
</section>
<section id="rehearse" aria-labelledby="practice-title"><p class="label" id="practice">03　백업 검증</p>
<h2 id="practice-title">복원 연습</h2>
<p>실제 복원 전에 백업과 최신 자료를 대조합니다. 서버와 자료 변경 작업이 계속 중지돼 있는지 확인하세요.</p>
<ul><li><code>FILE</code>은 백업 파일의 절대 경로입니다.</li>
<li><code>HASH</code>는 백업과 별도로 보관한 SHA-256 지문입니다.</li>
<li><code>LATEST</code>는 중지한 원본 서버의 최신 <code>data</code> 폴더입니다. 새 장비에서는 이를 별도 비공개 폴더에 복사해 지정하세요. 백업을 푼 폴더로 대체하지 마세요.</li></ul>
<div class="command"><code>python3.12 -ISB Autograde-Operate.pyz rehearse --archive FILE --sha256 HASH --compare-data-root LATEST</code></div>
<p>대조에 실패하면 복원을 중단하세요. 수업 보관과 삭제 이력, 계정과 접근 권한 변경을 확인하세요. 최신 자료가 없다면 담당자와 복구 가능 범위를 검토하세요.</p>
</section>
<section id="restore" aria-labelledby="restore-title"><p class="label" id="recover">04　새 서버에서 복원</p>
<h2 id="restore-title">검증한 백업으로 수업 복원</h2>
<p class="alert"><strong>새 장비에서 처음 설치한 직후에만 진행하세요.</strong>
기존 서버와 같은 설치판과 경로를 사용합니다. 새 서버에서 관리자 생성과 서비스 시작 전에만 복원할 수 있습니다.
실제 운영 자료로 시험하지 마세요.</p>
<p>복원 연습 결과와 대상 서버를 확인한 뒤 <code>SNAPSHOT_ID</code>를 검증한 백업의 식별자로 바꾸세요.
이 명령은 새 서버에 자료를 씁니다.</p>
<div class="command"><code>python3.12 -ISB Autograde-Operate.pyz restore --archive FILE --sha256 HASH --compare-data-root LATEST --confirm SNAPSHOT_ID</code></div>
<p>복원이 끝나면 중지 상태에서 새 백업을 만드세요. 서버를 시작하고 새 점검표를 만든 뒤 교수자와 모의 학생이 다시 로그인해 최신 제출물과 점수를 확인하세요.</p>
<p><a href="$manual">운영 안내 원문</a></p><a class="jump" href="#status">상태 점검으로 돌아가기 ↑</a>
</section>
</main></div><script>$script</script></body></html>""")

_STYLE = """
.actions{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin:20px 0 10px}
#choose{background:var(--accent);color:var(--card);border-color:var(--accent)}
#choose:hover{text-decoration:underline;text-underline-offset:4px}
.result{margin-top:20px;padding:16px;background:var(--tint);border-radius:8px}
.result strong{display:block;color:var(--accent);margin-bottom:4px}
.result[data-issue=true]{background:var(--wash)}
.result[data-issue=true] strong{color:var(--warning)}
#todo{margin-bottom:12px}
details{border-block:1px solid var(--line)}
summary{color:var(--accent);font-weight:650;padding:10px 0;min-height:44px;cursor:pointer}
.row{display:grid;grid-template-columns:minmax(0,1fr) repeat(2,minmax(0,24%));gap:6px;
align-items:center;border-top:1px solid var(--line);padding:10px 0;font-size:15px}
.row:first-child{font-size:14px;color:var(--muted)}
.row span:not(:first-child){text-align:center}
.failed{color:var(--warning);background:var(--wash);border-radius:5px;font-weight:650}
@media(max-width:460px){.actions{gap:6px}.row{font-size:14px}.actions button{font-size:14px}}
@media print{.actions{display:none}}
"""

_SCRIPT = Template(r"""
const routes = $routes, messages = $messages, names = Object.keys(routes);
const scopes = ['internal','https'];
const isObject = value => !!value && typeof value === 'object' && !Array.isArray(value);
const element = (tag, text) => {
  const item = document.createElement(tag);
  item.textContent = text;
  return item;
};
function validate(doc) {
  if (!isObject(doc) || doc.schema !== 'autograde.operations.v1' || doc.release !== '$version' ||
      doc.action !== 'status' || doc.production_approved !== false || typeof doc.ok !== 'boolean' ||
      typeof doc.code !== 'string') throw Error();
  if (!['ready','internal','https'].includes(doc.code)) {
    if (doc.ok || 'internal' in doc || 'https' in doc ||
        ('checks' in doc && (!Array.isArray(doc.checks) || doc.checks.length))) throw Error();
    return;
  }
  if (!Array.isArray(doc.checks) || doc.checks.length !== 16) throw Error();
  let expected = 'ready';
  for (const scope of scopes) {
    const group = doc[scope];
    if (!isObject(group) || Object.keys(group).length !== 8) throw Error();
    for (const key of names) {
      const passed = group[key];
      if (typeof passed !== 'boolean') throw Error();
      const rows = doc.checks.filter(row => isObject(row) && row.code === scope+'_'+key);
      if (rows.length !== 1 || rows[0].status !== (passed ? 'pass' : 'error')) throw Error();
      if (expected === 'ready' && !passed) expected = scope;
    }
  }
  if (doc.code !== expected || doc.ok !== (expected === 'ready')) throw Error();
}
function summary(title, message, issue=false) {
  const box = byId('summary');
  box.dataset.issue = String(issue);
  box.replaceChildren(element('strong', title), element('div', message));
  markCurrent();
}
function clearResult() {
  byId('details').hidden = byId('todo').hidden = byId('clear').hidden = true;
  byId('matrix').open = false;
  byId('grid').replaceChildren();
  byId('todo').querySelector('ul').replaceChildren();
  for (const id of ['total','local','remote']) byId(id).textContent = '';
}
function display(doc, sample=false) {
  validate(doc);
  byId('clear').hidden = false;
  if (!doc.internal) {
    const hint = Object.hasOwn(messages,doc.code) ? messages[doc.code] :
      '터미널의 오류 항목과 설치 안내를 확인한 뒤 새 점검표를 만드세요.';
    summary('서비스 판정 보류', hint, true);
    return;
  }
  const list = byId('todo').querySelector('ul');
  const row = texts => {
    const line = document.createElement('div');
    line.className = 'row';
    line.setAttribute('role','row');
    const header = !byId('grid').childElementCount;
    texts.forEach((text, index) => {
      const item = element('span',text);
      item.setAttribute('role',header ? 'columnheader' : index ? 'cell' : 'rowheader');
      if (text === '조치') item.className = 'failed';
      line.append(item);
    });
    byId('grid').append(line);
  };
  row(['점검 항목','내부','HTTPS']);
  for (const key of names) {
    row([routes[key][0], ...scopes.map(scope => doc[scope][key] ? '통과' : '조치')]);
  }
  for (const [idx,scope] of scopes.entries()) {
    for (const key of names) {
      if (doc[scope][key] || (idx && !doc.internal[key])) continue;
      const [label, internal, proxy] = routes[key];
      let hint = idx ? proxy : internal;
      if (key.endsWith('_portal')) hint += ' CSS와 JavaScript 정적 파일도 확인하세요.';
      list.append(element('li', (idx ? 'HTTPS' : '내부') + ' · ' + label + ' — ' + hint));
    }
  }
  const [internal,https] = scopes.map(scope=>names.filter(key=>doc[scope][key]).length);
  byId('total').textContent = (internal+https)+' / 16';
  byId('local').textContent = internal+' / 8';
  byId('remote').textContent = https+' / 8';
  byId('details').hidden = false;
  byId('todo').hidden = !list.childElementCount;
  const title = (sample ? '예시 · ' : '저장한 점검표 · ') +
     (doc.ok ? '접속 경로 통과' : doc.code === 'internal' ? '내부 서비스 조치 필요' : 'HTTPS 조치 필요');
  summary(title, messages[doc.code], !doc.ok);
}
let generation = 0;
function reset() {
  generation++;
  clearResult();
  summary('점검표를 선택하세요', '저장 당시의 상태를 보여 줍니다. 현재 상태를 확인하려면 새 점검표를 만드세요.');
}
byId('choose').onclick = () => byId('file').click();
byId('clear').onclick = () => {reset(); byId('choose').focus();};
byId('sample').onclick = () => {
  reset();
  const doc = {schema:'autograde.operations.v1',release:'$version',production_approved:false,
    action:'status',code:'https',ok:false,internal:{},https:{},checks:[]};
  for (const scope of scopes) for (const key of names) {
    const passed = scope !== 'https' || key !== 'api_route';
    doc[scope][key] = passed;
    doc.checks.push({code:scope+'_'+key,status:passed?'pass':'error'});
  }
  display(doc,true);
};
byId('file').onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = '';
  const stamp = ++generation;
  clearResult();
  summary('점검표 확인 중', '파일 형식을 확인합니다.');
  try {
    if (file.size > 65536 || !file.size) throw Error();
    const text = new TextDecoder('utf-8', {fatal:true}).decode(await file.arrayBuffer());
    if (generation !== stamp) return;
    // JSON.parse keeps the last copy of each key. Reject ambiguous reports.
    const doc = JSON.parse(text);
    const keys = s => s.replace(/"(?:[^"\\]|\\.)*"/g,'').split(':').length;
    if (keys(text) !== keys(JSON.stringify(doc))) throw Error();
    display(doc);
  } catch {
    if (generation !== stamp) return;
    clearResult();
    summary('점검표를 열 수 없습니다', '이 판의 status --json 명령으로 만든 원본 파일을 선택하세요.', true);
  }
};
byId('viewer').hidden = false;
reset();
""")
