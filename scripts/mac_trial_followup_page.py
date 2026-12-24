"""Offline reader for the installed Mac catalog and the earlier 10.41.14 supplement."""
from __future__ import annotations

if __package__:
    from . import mac_trial_notices as notices
else:
    import mac_trial_notices as notices

CATALOG = "components-supplement.json"
SBOM = "Autograde-Python-10.41.14-supplement.cdx.json"
REVIEW = "Autograde-review-10.41.14-supplement.json"

_STYLE = """
.jumps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:0 0 12px}
.jumps button{display:flex;align-items:center;justify-content:space-between;gap:4px;text-align:left}
.jumps button:hover,.jumps button[aria-current]{background:var(--selected);border-color:var(--green)}
.jumps strong{font-size:20px;color:var(--green);font-variant-numeric:tabular-nums}
#jump-unknown strong,#jump-notice strong{color:var(--amber)}
#runtimeWarning{padding:8px 10px;margin-top:8px}
.columns{scroll-margin-top:12px}
@media(max-width:740px){
.jumps{gap:6px}
.jumps button{flex-direction:column;text-align:center;font-size:clamp(12px,3.8vw,14px);padding:8px 3px;gap:1px}
}
"""

_NOTICE_TESTS = """const declared=r=>r.evidence?.scope==='declaration';
const missing=r=>!declared(r)&&r.notices.length===0;"""

_FILTERS = """
const added=r=>{
  const p=r.version_proof;
  return p?.kind==='reproduced'&&!!p.receipt_sha256&&p.receipt_sha256===index.supplement.receipt_sha256;
};
const needsNotice=r=>missing(r)||declared(r);
const jumps=document.querySelectorAll('.jumps button');
$('noticeCount').textContent=rows.filter(needsNotice).length+'건';
"""

_JUMP_ACTIONS = """
for(const button of jumps){
  button.disabled=!basis.querySelector('option[value="'+button.value+'"]');
  button.onclick=()=>{
    query.value=group.value='';
    current=condition=null;
    basis.value=button.value;
    filter();
    selected?.focus({preventScroll:true});
    document.querySelector('.columns').scrollIntoView({block:'start'});
  };
}
"""

_DETAIL = """
  const fresh=added(row),copied=fresh&&p.directory==='@vercel/og/satori';
  if(fresh){
    $('basisName').textContent=copied?'이번에 확인한 버전 · 원본 파일 대조':'이번에 확인한 버전 · 빌드 재현';
    $('basisNote').textContent=copied
      ?source+'의 타입 선언 파일과 라이선스 원문이 설치본과 일치합니다. @vercel/og에 포함된 실행 코드는 대조 범위에서 제외했습니다.'
      :source+' 원본을 ncc로 다시 빌드한 결과 파일 '+p.files+'개가 설치본과 모두 일치합니다.';
    if(p.directory==='hash.js/sha256'){
      $('basisNote').textContent=source+'에서 다시 빌드한 코드와 패키지 정보가 설치본과 일치합니다. 고지문은 Next.js가 따로 제공한 LICENSE 파일과 대조했습니다.';
    }
    if(p.directory==='punycode'&&p.runtime&&p.runtime!==p.input_version){
      $('runtimeWarning').textContent='확인한 npm 패키지 버전은 '+p.input_version+'입니다. 실행 코드에는 '+p.runtime+'으로 다르게 표시됩니다.';
      $('runtimeWarning').hidden=false;
    }
  }
"""

_PROOF = """
    const proof=fresh?index.supplement.reproduction:index.web_evidence.reproduction;
    const module=proof.modules[p.directory];
    details.push(fresh?'이번 대조 기록 SHA-256':'기존 대조 기록 SHA-256',p.receipt_sha256,module.spec);
    if(!copied)details.push(proof.plugin.url,proof.plugin.sha256);
    const patch=proof.packages?.[module.spec]?.patch;
    if(patch)details.push('원본에 적용한 Next.js 수정 파일과 SHA-256',patch.path,patch.sha256);
    if(fresh&&p.directory==='hash.js/sha256')details.push('Next.js 고지 원본','packages/next/src/compiled/hash.js/sha256/LICENSE');
    for(const [path,sha] of Object.entries(module.files))details.push(path,sha);
"""


_CURRENT_NOTE = """
  const fresh=added(row);
  if(fresh){
    $('basisName').textContent='이번에 확인한 버전 · 파일 전체 대조';
    let note=source+'에서 다시 생성한 파일 '+p.files+'개가 설치본과 모두 일치합니다.';
    if(p.patch_commit){
      note='원본 '+p.upstream_version+'에 Next.js 수정 '+p.patch_commit.slice(0,12)+
        '을 반영한 파일 '+p.files+'개가 모두 일치합니다. +next 뒤에는 수정 커밋을 표시합니다.';
    }else if(p.directory==='ci-info'){
      note='Next.js가 지정한 Git 소스에서 재현했습니다. 버전은 이 커밋의 패키지 표기입니다.';
    }else if(p.directory==='lru-cache'){
      note=source+'로 재현한 결과가 설치본과 일치합니다. 이 버전을 직접 지정했다는 빌드 기록은 확인되지 않았습니다.';
    }else if(p.directory==='@next/font'){
      note='Next.js 저장소에 포함된 비공개 패키지입니다. TypeScript 출력 47개, fontkit 번들 1개, 복사본 8개와 패키지 정보가 일치합니다.';
    }
    $('basisNote').textContent=note;
  }
"""

_CURRENT_PROOF = """
    const proof=index.supplement.receipts[p.receipt_sha256]||
      (p.receipt_sha256===index.web_evidence.graph.receipt_sha256
        ?index.web_evidence.graph.reproduction:index.web_evidence.reproduction);
    const module=proof.modules[p.directory];
    details.push(fresh?'이번 대조 기록 SHA-256':'기존 대조 기록 SHA-256',p.receipt_sha256);
    if(module.spec)details.push(module.spec);
    if(p.patch_commit)details.push('원본과 Next.js 수정 근거',module.url,proof.lock.url,proof.lock.sha256,
      p.patch_url,p.patch_sha256,p.patch_commit);
    if(p.source_archive)details.push('원본 소스',p.source_archive,p.source_sha256,p.input_revision);
    if(proof.typescript)details.push('TypeScript '+proof.typescript,proof.compiler,proof.packages[module.spec].source,
      proof.packages[module.spec].sha256,proof.driver_sha256);
    if(proof.plugin&&p.directory!=='@vercel/og/satori')details.push(proof.plugin.url,proof.plugin.sha256);
    const patch=proof.packages?.[module.spec]?.patch;
    if(patch)details.push('Next.js 수정 파일과 SHA-256',patch.path,patch.sha256);
    if(p.directory==='hash.js/sha256')details.push('Next.js 고지 원본','packages/next/src/compiled/hash.js/sha256/LICENSE');
    for(const [path,sha] of Object.entries(module.files))details.push(path,sha);
"""


def template(added, unknown, reviews, *, installed=False, release="10.41.14") -> str:
    """Adapt the original offline reader before render() hashes its CSS and JavaScript."""
    notices.check(all(type(n) is int and n >= 0 for n in (added, unknown, reviews)))
    notices.check(release in ("10.41.14", "10.45.0", "10.46.0", "10.46.1", "10.47.0", "10.48.0", "10.48.1"))
    current = release in ("10.45.0", "10.46.0", "10.46.1", "10.47.0", "10.48.0", "10.48.1") and not installed
    sbom, review = (s.replace("10.41.14", release) for s in (SBOM, REVIEW))
    page = notices.TEMPLATE.read_text(encoding="utf-8")
    jumps = f"""<div class="jumps" role="group" aria-label="검토 항목 바로 보기">
<button id="jump-rebuilt" value="rebuilt" aria-controls="list detail">버전 추가 확인 <strong>{added}건</strong></button>
<button id="jump-unknown" value="unknown" aria-controls="list detail">버전 미확인 <strong>{unknown}건</strong></button>
<button id="jump-notice" value="notice" aria-controls="list detail">고지 원문 검토 <strong id="noticeCount"></strong></button>
</div>"""

    # The released notice page, its downloads and its CSP must remain unchanged.
    def replace(old, new):
        nonlocal page
        notices.check(page.count(old) == 1, "고지 화면 양식이 바뀌었습니다. 보완본의 표시 항목을 확인하세요.")
        page = page.replace(old, new)

    if not installed:
        replace("<title>오픈소스 고지", f"<title>구성 명세 보완본 · {release}")
        replace("<h1>오픈소스 고지</h1>", "<h1>구성 명세 보완본</h1>")
    replace("</style>", _STYLE + "</style>")
    replace('<div class="coverage">', jumps + '\n<div class="coverage">')
    if installed:
        action = f"배포 전 버전과 고지 원문 {reviews}건을 확인하세요."
        replace("기관 검토용 SBOM은 하위 의존성을 일부만 포함합니다. ", "하위 의존성을 일부만 포함합니다. ")
        replace("저장 범위는 검색 조건에 영향을 받지 않습니다.", "검색해도 전체 목록을 저장합니다.")
    else:
        action = (f"검토할 항목이 {reviews}건 남았습니다. 미확인 버전은 제작 기록과 대조하고 "
                  "배포 전에 누락된 고지 전문을 확보하세요.")
    replace('<strong id="inventory"></strong>',
            f'<strong id="inventory"></strong><p id="nextActions">{action}</p>')
    replace("검토 목록에는 버전이나 고지 원문 확인이 필요한 항목이 담깁니다. ", "")
    if not installed:
        replace("설치 폴더의 notices에서 components.json과 Autograde-Python.cdx.json을 확인할 수 있습니다.",
                f"보완본 폴더의 {CATALOG}, {sbom}, {review} 파일을 확인하세요.")
    replace('aria-label="버전 확인 근거" data-all><option value="">모든 버전 근거',
            'aria-label="검토 범위와 버전 근거" data-all><option value="">모든 항목')
    replace(_NOTICE_TESTS, "")
    replace("const basisOptions={unknown:", _NOTICE_TESTS + _FILTERS +
            "const basisOptions={rebuilt:'이번에 확인한 버전',notice:'고지 원문 검토',unknown:")
    replace("function hasBasis(r,key){", """function hasBasis(r,key){
  if(key==='rebuilt')return added(r);
  if(key==='notice')return needsNotice(r);""")
    replace("function filter(){", """function filter(){
  for(const button of jumps){
    if(button.value===basis.value)button.setAttribute('aria-current','true');
    else button.removeAttribute('aria-current');
  }""")
    replace("doc.onchange=read;", _JUMP_ACTIONS + "doc.onchange=read;")
    replace('<p id="basisNote"></p>', '<p id="basisNote"></p><p class="warning" id="runtimeWarning" hidden></p>')
    replace("  $('trace').hidden=!p;", """  $('trace').hidden=!p;
  $('runtimeWarning').textContent='';
  $('runtimeWarning').hidden=true;""")
    replace("  const refs=p.references", _DETAIL + "  const refs=p.references")
    replace("""    const proof=index.web_evidence.reproduction;
    details.push('추가 대조 기록 SHA-256',p.receipt_sha256,proof.plugin.url,proof.plugin.sha256);
    for(const [path,sha] of Object.entries(proof.modules[p.directory].files))details.push(path,sha);""", _PROOF)
    if installed:
        # The two receipts are distinct, even though they ship inside one catalog.
        replace("index.supplement.receipt_sha256", "index.web_evidence.graph.receipt_sha256")
        replace("index.supplement.reproduction", "index.web_evidence.graph.reproduction")
        return page
    if current:
        replace("p.receipt_sha256===index.supplement.receipt_sha256",
                "Object.hasOwn(index.supplement.receipts,p.receipt_sha256)")
        replace(_DETAIL, _DETAIL.replace("if(fresh){", "if(older){").replace(
            "const fresh=added(row),copied=fresh", "const older=p.receipt_sha256===index.web_evidence.graph.receipt_sha256,copied=older"
        ).replace("이번에 확인한 버전", "이전 대조 기록") + _CURRENT_NOTE)
        replace(_PROOF, _CURRENT_PROOF)
    replace("'components.json'", f"'{CATALOG}'")
    replace("'Autograde-Python-'+index.release+'.cdx.json'", f"'{sbom}'")
    replace("'Autograde-review-'+index.release+'.json'", f"'{review}'")
    return page
