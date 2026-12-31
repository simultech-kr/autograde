"""Offline edition selector. The selected file never leaves the browser."""
from html import escape
import re
from string import Template

from scripts.portal_compact import guide
from scripts.portal_update.ops_release import VERSION

HINTS = {"macos-arm64": "M 시리즈 Mac", "ubuntu-amd64": "Intel 또는 AMD", "ubuntu-arm64": "ARM 서버",
         "standard": "포털 계정과 수강 명단", "google": "Google 연결 설정 별도"}


def choices(field, options, keys):
    parts = []
    for key, label in options.items():
        if key not in keys:
            continue
        checked = " checked" if (field == "edition" and not parts) or len(keys) == 1 else ""
        parts.append(f'<label><input type="radio" name="{field}" value="{key}"{checked}>'
                     f'<span>{escape(label)}<small>{escape(HINTS[key])}</small></span></label>')
    return "".join(parts)


def render(results, *, version=VERSION, combined=False):
    profiles = {}
    prefix = f"Autograde-Server-{version}" if combined else "Autograde-Compact"
    for filename, row in sorted(results.items()):
        edition, target = row["edition"], row["target"]
        if (edition not in guide._EDITION or target not in guide._TARGET or row["release"] != version
                or filename != f"{prefix}-{edition}-{target}.zip"
                or not re.fullmatch("[a-f0-9]{64}", row["sha256"]) or not 0 < row["size"] <= 160 << 20):
            raise ValueError("설치 파일 이름과 지문을 확인하세요.")
        profiles[edition, target] = f"""
<article data-edition="{edition}" data-target="{target}" data-bytes="{row['size']}">
<div><div><strong>{guide._TARGET[target]} · {guide._EDITION[edition]}</strong>
<small>{filename} · {row['size']/1048576:.1f} MiB</small></div>
<a download href="{filename}" aria-label="{guide._TARGET[target]} {guide._EDITION[edition]} ZIP 받기">ZIP 받기 ↓</a></div>
<details><summary>SHA-256 보기</summary><code>{row['sha256']}</code></details></article>"""
    editions = {e for e, _ in profiles}
    targets = {t for _, t in profiles}
    if not profiles or len(profiles) != len(editions)*len(targets):
        raise ValueError("선택한 판과 서버의 설치 파일이 빠졌습니다.")
    css = guide._STYLE + _EXTRA
    return _PAGE.substitute(brand=guide.BRAND, title=escape(version), style_hash=guide._hash(css),
                            intro='<p>선택한 ZIP 하나에 서버, 설치 설정과 운영 도구가 모두 들어 있습니다.</p>' if combined else '',
                            step=('안에 든 서버 ZIP은 그대로 두세요. 설정을 저장하고 사전 점검을 실행합니다. '
                                  '별도의 채점 이미지와 인증서를 준비하세요. 설치 후에는 <code>OPERATE.html</code>을 엽니다.'
                                  if combined else '장비를 준비하고 안내에 따라 설치합니다. Python과 npm 패키지 외에 채점 이미지, 인증서, 운영 도구를 따로 준비하세요.'),
                            script_hash=guide._hash(_SCRIPT), style=css, script=_SCRIPT,
                            editions=choices("edition", guide._EDITION, editions),
                            targets=choices("target", guide._TARGET, targets),
                            files="".join(profiles.values())).encode()


_PAGE = Template("""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src '$style_hash'; script-src '$script_hash'">
<title>수업 서버 설치본 선택 | Autograde</title><style>$style</style></head>
<body><a class="skip" href="#main">본문으로 이동</a>
<header><div class="bounds">$brand
<nav aria-label="주요 메뉴"><a href="#choose">서버 선택</a><a href="#files">설치 파일</a>
<a href="#check">파일 확인</a><a href="#next">설치 순서</a></nav></div></header>
<div class="bounds layout"><aside aria-label="설치 준비"><div>
<strong>기관 설치형 · 시험판</strong><span>$title</span>
<nav aria-label="설치 준비 단계"><a href="#machine">01　운영체제와 CPU</a><a href="#edition">02　계정 연동</a>
<a href="#download">03　ZIP 받기</a><a href="#verify">04　지문 확인</a></nav>
<a class="manual" href="SHA256SUMS">전체 파일 지문 <span aria-hidden="true">↗</span></a>
</div></aside>
<main id="main" tabindex="-1">
<section id="choose"><p class="label">기관 전산 담당자용 · $title</p>
<h1>수업 서버 설치본 선택</h1>$intro
<p>현재 보고 있는 기기와 설치할 서버가 다르면 <strong>설치할 서버</strong>를 기준으로 선택하세요.</p>
<div id="choices">
<div id="machine"><fieldset hidden><legend>01　운영체제와 CPU</legend><div>$targets</div></fieldset>
<noscript><p>01　설치할 서버의 운영체제와 CPU를 확인하세요.</p></noscript></div>
<div id="edition"><fieldset hidden><legend>02　계정 연동</legend><div>$editions</div></fieldset>
<noscript><p>02　자체 계정은 표준판, 별도 Google 연결 시험은 Google 연동판을 선택하세요.</p></noscript></div>
</div>
<div class="alert"><strong>전산 담당자와 교수자 전용입니다.</strong>
정답과 비공개 채점 파일이 들어 있습니다. 별도 시험 서버에서 모의 자료만 사용하세요. 발행자 서명과 재배포 검토가 남아 있습니다.</div>
</section>
<section id="files"><p class="label" id="download">03　ZIP 받기</p><h2>설치 파일</h2>
<p id="selection" role="status" hidden></p>$files
<a class="jump" href="#choose">서버 선택으로 돌아가기 ↑</a></section>
<section id="check"><p class="label" id="verify">04　지문 확인</p><h2>파일 확인</h2>
<p>받은 ZIP을 풀기 전에 별도로 전달받은 SHA-256과 대조하세요. 같은 폴더에 있는 지문으로는 발행자를 확인할 수 없습니다.</p>
<div id="local" hidden><label for="file">받은 ZIP과 이 목록 비교</label>
<p id="privacy">내 컴퓨터에서만 파일을 읽습니다. 파일을 서버로 전송하지 않습니다.</p>
<input type="file" accept=".zip" id="file" aria-describedby="privacy">
<p id="result" role="status" aria-live="polite"></p></div>
<details><summary>터미널에서 확인하는 방법</summary>
<p>Ubuntu는 <code>sha256sum 파일명.zip</code>, Mac은 <code>shasum -a 256 파일명.zip</code>을 실행하세요.
<code>파일명.zip</code>은 실제 파일 이름으로 바꾸세요. 값이 다르면 압축을 풀지 말고 다시 받으세요.</p></details>
<a class="jump" href="SHA256SUMS">전체 파일 지문 열기 ↗</a></section>
<section id="next"><h2>설치 순서</h2>
<ol><li>관리자만 접근할 수 있는 새 폴더에 선택한 ZIP 전체를 풉니다.</li>
<li>압축을 푼 폴더 안의 <code>START.html</code>을 엽니다. 기종과 판을 한 번 더 확인하세요.</li>
<li>$step</li></ol>
<p>이미 수업을 진행한 서버에서는 이 설치 절차를 반복하지 마세요.</p>
<p>고지문과 별도 참고 자료는 구분해서 확인하세요. ZIP의 <code>NOTICES.txt</code>에는 주요 원문을 담았습니다.
추가 출처와 비교 자료는 <code>review.json</code>의 번호로 R10.49.50 검토 자료에서 찾을 수 있습니다.
자체 서버 프로그램은 이 시험판에서 변경됐습니다.</p>
<a class="jump" href="#main">처음으로 ↑</a></section></main></div>
<script>$script</script></body></html>""")

_EXTRA = """
fieldset{padding:0;border:0;min-width:0;margin:22px 0 0}
legend{padding:0;font-weight:700;color:var(--ink);margin-bottom:9px}
fieldset>div{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:10px}
fieldset label{display:flex;gap:10px;align-items:center;padding:14px 11px;border:1px solid var(--line);
margin:0;border-radius:8px;cursor:pointer;line-height:1.5}
fieldset label:has(:checked){border-color:var(--accent);background:var(--tint);color:var(--accent)}
fieldset input{flex:0 0 18px;min-height:18px;margin:0;padding:0;accent-color:var(--accent)}
fieldset small{margin-top:3px}
.alert{margin-top:22px}
article{margin-top:18px;padding-top:18px;border-top:1px solid var(--line)}
article>div{display:flex;justify-content:space-between;align-items:center;gap:12px}
article strong{font-size:18px;color:var(--ink)}
article a{display:block;flex-shrink:0;padding:10px 19px;text-align:center;border-radius:7px;
color:#fff;background:#1b51b6;text-decoration:none;font-weight:700}
article a:hover{background:#103d92}
summary{cursor:pointer;font-weight:650;color:var(--accent);padding:10px 0}
details code{user-select:all;word-break:break-all}
#selection,#result{font-weight:600;color:var(--accent)}
#result[data-state=error]{color:var(--warning);background:var(--wash);padding:12px}
#local{margin-top:20px}
#local label{margin:0}
#privacy{margin:4px 0 10px}
input[type=file]{width:100%;max-width:100%;padding:10px}
@media(max-width:780px){
    fieldset>div{grid-auto-flow:row;grid-auto-columns:auto}
    article>div{align-items:stretch;flex-direction:column}
    fieldset label{padding:10px}
}
"""

_SCRIPT = guide.NAVIGATION + r"""
const id = byId;
const cards = [...document.querySelectorAll('article')];
const file = id('file'), result = id('result');
let active, seq = 0;
function message(text, state='idle') {
  result.textContent = text;
  result.dataset.state = state;
}
function choose() {
  seq++;
  const value = name => document.querySelector('input[name='+name+']:checked')?.value;
  for (const card of cards) {
    card.hidden = card.dataset.target !== value('target') || card.dataset.edition !== value('edition');
    card.querySelector('details').open = false;
  }
  active = cards.find(a => !a.hidden);
  id('selection').classList.toggle('sr', !!active);
  id('selection').textContent = active ? active.querySelector('strong').textContent + ' 선택됨' :
    '먼저 설치할 서버의 운영체제와 CPU를 선택하세요.';
  file.value = '';
  file.disabled = !active;
  message(active ? '비교할 파일을 선택하세요.' : '먼저 설치할 서버를 선택하세요.');
  markCurrent();
}
file.addEventListener('change',async () => {
  const n = ++seq, chosen = file.files[0];
  if (!active || !chosen) return message('비교할 파일을 선택하세요.');
  const fail = () => message('이 설치본과 일치하지 않습니다. 선택한 서버와 판을 확인하고 ZIP을 다시 받으세요.', 'error');
  if (chosen.size !== Number(active.dataset.bytes)) return fail();
  message('파일을 확인하고 있습니다.');
  try {
    const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', await chosen.arrayBuffer()));
    if (n !== seq) return;
    const actual = Array.from(bytes, b => b.toString(16).padStart(2,'0')).join('');
    if (actual !== active.querySelector('code').textContent) return fail();
    message('목록과 일치합니다. 별도로 받은 SHA-256도 확인하세요.', 'match');
  } catch {
    if (n === seq) message('파일을 읽지 못했습니다. 터미널에서 직접 확인하세요.', 'error');
  }
});
document.querySelectorAll('fieldset').forEach(group => group.hidden = false);
id('selection').hidden = false;
id('local').hidden = !window.crypto?.subtle;
id('choices').addEventListener('change',choose);
addEventListener('pageshow',choose);
choose();
"""
