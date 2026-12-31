"""Render the reviewed recovery instructions as one offline, script-free operator manual."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import re

_GUIDES = {
    "README.md": ("recovery", "비상 복구", "원본을 잃었고 별도 보관한 복구 자료가 있습니다."),
    "REPLACEMENT.md": ("replacement", "계획 교체", "정지한 원본의 최신 데이터를 읽을 수 있습니다."),
    "INTAKE.md": ("intake", "신규 설치", "빈 서버에 새 수업을 준비합니다."),
}
_ERROR = "비상 복구 안내서의 파일과 문단, 연결할 위치 및 설치판을 확인하세요."
_TOKENS = re.compile(r"`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)]+)\)")
_HEADING = re.compile(r"^(#{1,3}) (.+)$")
_ITEM = re.compile(r"^(?:(\d+)\.|-) (.+)$")
_FENCE = re.compile(r"^( *)```bash$")


def _check(condition):
    if not condition:
        raise ValueError(_ERROR)


def _headings(name, lines):
    """Retain the source runbook's numbered steps as stable links."""
    entries = []
    guide = _GUIDES[name][0]
    counts = {1: 0, 2: 0, 3: 0}
    fence = None
    for line in lines:
        if fence is not None:
            if line == fence:
                fence = None
            continue
        start = _FENCE.fullmatch(line)
        if start:
            fence = start[1] + "```"
            continue
        match = _HEADING.fullmatch(line)
        if not match:
            continue
        level = len(match[1])
        counts[level] += 1
        title = match[2].strip()
        anchor = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
        fragment = ("", guide, f"{guide}-{counts[2]}", f"{guide}-note-{counts[3]}")[level]
        entries.append((level, title, anchor, fragment))
    _check(fence is None and entries and entries[0][0] == 1 and counts[1] == 1 and counts[2]
           and len({a for _, _, a, _ in entries}) == len(entries))
    return entries


def _inline(text, targets):
    # Resolve packaged filenames before escaping. Do not accept arbitrary filesystem URLs.
    output = []
    cursor = 0
    for token in _TOKENS.finditer(text):
        output.append(escape(text[cursor:token.start()]))
        if token[1]:
            output.append("<code>" + escape(token[1]) + "</code>")
        elif token[2]:
            output.append("<strong>" + _inline(token[2], targets) + "</strong>")
        else:
            _check(token[4] in targets)
            output.append(f'<a href="{escape(targets[token[4]])}">{escape(token[3])}</a>')
        cursor = token.end()
    output.append(escape(text[cursor:]))
    return "".join(output)


def _table(lines, targets):
    rows = [[cell.strip() for cell in row[1:-1].split("|")] for row in lines]
    _check(len(rows) >= 3 and all(s.endswith("|") for s in lines)
           and len({len(r) for r in rows}) == 1 and all(re.fullmatch(r":?-{3,}:?", v) for v in rows[1]))
    head = "".join('<th scope="col">' + _inline(v, targets) + "</th>" for v in rows[0])
    body = "".join("<tr>" + "".join("<td>" + _inline(v, targets) + "</td>" for v in r) + "</tr>"
                   for r in rows[2:])
    return f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _command(lines, start, indent):
    body = []
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line == indent + "```":
            _check(body)
            value = escape("\n".join(body))
            return i + 1, ('<div class="command"><span>Bash</span><pre tabindex="0">'
                           f'<code>{value}</code></pre></div>')
        _check(not line.strip() or line.startswith(indent))
        body.append(line[len(indent):])
    raise ValueError(_ERROR)


def _advice(key):
    if key in ("replacement-3", "intake-2"):
        limit = ("전용 준비 도구의 inspect 직전까지 설정을 준비하세요."
                 if key == "replacement-3" else "서명 확인과 Receive.pyz prepare까지만 진행하세요.")
        return (f'<aside class="warn"><strong>비상 복구 중이라면</strong> {limit} '
                '<a href="#recovery-2">비상 복구 2단계로 돌아가기</a></aside>')
    if key == "replacement-5":
        return ('<aside class="warn"><strong>비상 복구 중이라면</strong> 비공개 시험의 1~4번만 확인합니다. '
                '<a href="#recovery-6">비상 복구 6단계로 돌아가기</a></aside>')
    return ""


def _body(lines, headings, targets):
    cursor = 0
    index = 0
    while cursor < len(lines):
        line = lines[cursor]
        cursor += 1
        if not line.strip():
            continue
        if _HEADING.fullmatch(line):
            level, title, _, key = headings[index]
            index += 1
            if level != 1:
                tag = "h" + str(level + 1)
                yield f'<{tag} id="{key}" tabindex="-1">{_inline(title, targets)}</{tag}>' + _advice(key)
            continue
        start = cursor - 1
        fence = _FENCE.fullmatch(line)
        item = _ITEM.fullmatch(line)
        if fence:
            cursor, command = _command(lines, start, fence[1])
            yield command
        elif line.startswith("|"):
            while cursor < len(lines) and lines[cursor].startswith("|"):
                cursor += 1
            yield _table(lines[start:cursor], targets)
        elif item:
            numbered = item[1] is not None
            tag = "ol" if numbered else "ul"
            first = f' start="{int(item[1])}"' if numbered else ""
            items = []
            while start < len(lines):
                next_item = _ITEM.fullmatch(lines[start])
                if not next_item or bool(next_item[1]) != numbered:
                    break
                if numbered:
                    _check(int(next_item[1]) == int(item[1]) + len(items))
                items.append("<li>" + _inline(next_item[2], targets) + "</li>")
                start += 1
            cursor = start
            yield f"<{tag}{first}>" + "".join(items) + f"</{tag}>"
        else:
            _check("```" not in line)
            yield "<p>" + _inline(line.strip(), targets) + "</p>"
    _check(index == len(headings))


def _article(name, lines, headings, targets):
    key, label, _ = _GUIDES[name]
    title = _inline(headings[0][1], targets)
    links = "".join(f'<a href="#{fragment}">{_inline(text, targets)}</a>'
                    for level, text, _, fragment in headings if level == 2)
    body = "\n".join(_body(lines, headings, targets))
    note = ('<aside class="warn">원본을 잃었다면 이 절차를 처음부터 따라 하지 마세요. '
            '<a href="#recovery">비상 복구 절차로 이동</a></aside>') if key != "recovery" else ""
    return f"""<article id="{key}" aria-labelledby="{key}-title" tabindex="-1">
<div class="top"><span>{label}</span><a href="#home">절차 선택으로 ↑</a></div>
<h2 id="{key}-title">{title}</h2>{note}
<div class="layout"><nav class="toc" aria-label="{label} 목차"><b>이 절차의 순서</b>{links}
<a href="#home">모든 절차 보기 ↑</a></nav>
<div class="content">{body}<a class="back" href="#{key}">{label} 처음으로 ↑</a></div></div></article>"""


_STYLE = """
:root{color-scheme:light dark;--bg:#f3f6fa;--paper:#fff;--text:#14263d;--sub:#476078;--blue:#1246a1;
--tint:#e8f0ff;--border:#c9d7e7;--warn:#fff5de;--attention:#794400}
*{box-sizing:border-box}html{scroll-padding-top:18px}body{margin:0;background:var(--bg);color:var(--text);
font:1rem/1.68 system-ui,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
header,article{background:var(--paper)}header{border-bottom:1px solid var(--border)}
.bar,main,footer{width:min(1152px,100% - 40px);margin:auto}
.bar,.top,.intro{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:14px}
.bar{padding:12px 0}.bar b{font-size:1.2rem;letter-spacing:-.04em}.bar span,footer{color:var(--sub);font-size:.93rem}
a{color:var(--blue);font-weight:650;text-underline-offset:.22em}a:hover{text-decoration-thickness:2px}
a:focus-visible,pre:focus-visible{outline:3px solid var(--blue);outline-offset:3px}
.intro{padding:34px 0 20px}h1,h2,h3,h4,p{margin:0}h1,h2,h3,h4{line-height:1.44;letter-spacing:-.04em}
h1{font-size:clamp(1.75rem,4vw,2.4rem)}h2{font-size:clamp(1.44rem,3vw,1.9rem);margin:8px 0 22px}
h3{font-size:1.38rem;padding-top:19px;margin:34px 0 14px;border-top:1px solid var(--border)}
h4{font-size:1.12rem;margin:24px 0 10px}h3:target,h4:target{color:var(--blue);border-color:var(--blue)}
#open-checklist{display:inline-block;background:#124bb3;color:white;padding:10px 18px;border-radius:6px;text-decoration:none}
.routes{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.routes a{display:flex;flex-direction:column;gap:7px;padding:18px;background:var(--paper);text-decoration:none;
border:1px solid var(--border);border-radius:8px;font-size:1.12rem}
.routes a:hover,.routes a:first-child{border-color:var(--blue)}
.routes span{color:var(--sub);font-size:.98rem;font-weight:400}
.guide,.warn{border-left:4px solid var(--blue);background:var(--tint);padding:14px 18px;margin:18px 0}
.warn{border-color:var(--attention);color:var(--attention);background:var(--warn)}
article{border-radius:10px;padding:clamp(16px,3vw,34px);border:1px solid var(--border);margin-top:22px}
.top{color:var(--blue);font-size:.95rem;font-weight:700}
.layout{display:grid;grid-template-columns:234px minmax(0,1fr);gap:36px;align-items:start}
.toc{position:sticky;top:16px;font-size:.94rem;display:grid;gap:3px}
.toc b{padding:8px 12px;color:var(--sub)}.toc a,.back{display:block;padding:9px 12px;text-decoration:none;border-radius:5px}
.toc a:hover,.back:hover{background:var(--tint);text-decoration:underline}.toc a:last-child,.back{margin-top:14px;border-top:1px solid var(--border)}
.content{min-width:0}p+p,li+li{margin-top:10px}ol,ul{padding-left:1.5em;margin:14px 0}
code{font: .94em/1.6 ui-monospace,Menlo,Consolas,monospace}
:not(pre)>code{background:var(--bg);border-radius:4px;padding:1px 4px}
.command{background:#13243b;color:#f3f7ff;border-radius:7px;margin:16px 0;padding:12px 17px}
.command span{color:#a7cbff;font-size:.84rem;font-weight:700}
pre{margin:6px 0;white-space:pre-wrap;overflow-wrap:anywhere;font-size:.96rem;tab-size:4;user-select:all}
table{width:100%;border-collapse:collapse;table-layout:fixed;font-size:.96rem;margin:16px 0}
th,td{text-align:left;vertical-align:top;padding:11px 12px;border:1px solid var(--border)}th{background:var(--bg)}
td:first-child,th:first-child{width:30%}tbody td:first-child{font-weight:600}
footer{padding:24px 0 36px}
@media(max-width:930px),(max-height:670px){.layout{grid-template-columns:minmax(0,1fr);gap:20px}
.toc{position:static;grid-template-columns:repeat(2,minmax(0,1fr));background:var(--bg);padding:8px}
.toc b{grid-column:1/-1}.toc a:last-child{display:none}}
@media(max-width:700px){.routes,.toc{grid-template-columns:minmax(0,1fr)}.routes{gap:8px}
.routes a{padding:12px 16px;gap:2px}.bar,main,footer{width:calc(100% - 24px)}
.intro{padding-top:18px}.command,.guide,.warn{padding:12px}
th,td{padding:7px;font-size:.91rem}td:first-child,th:first-child{width:27%}
table:has(th:nth-child(3)){font-size:.89rem}.top a{padding-block:8px}pre{font-size:.89rem}}
@media(prefers-color-scheme:dark){:root{--bg:#0f1826;--paper:#172438;--text:#f0f5fc;--sub:#c1cee1;--blue:#a9c6ff;
--tint:#243b5b;--border:#475977;--warn:#44361f;--attention:#ffdb94}.command{background:#081221}}
@page{margin:16mm}
@media print{:root{color-scheme:light;--bg:white;--paper:white;--text:#111;--sub:#222;--blue:#111;--border:#999;
--tint:#fff;--warn:white;--attention:#111}body{font-size:10pt}.bar,main,footer{width:100%}
article{padding:0;border:none;margin:0}article+article{break-before:page}.layout{display:block}
.routes,.toc,.back,#open-checklist,.top a{display:none}.intro{padding:10px 0}
h1{font-size:16pt}h2{font-size:14pt}h3{font-size:12pt;margin-top:15px}.guide,.warn{padding:6px}
h1,h2,h3,h4{break-after:avoid}.command,tr{break-inside:avoid}th,td{padding:5px}
.command,.command span{background:white;color:#111}.command{border:1px solid #999;padding:8px}pre{font-size:9pt}}
"""


def render(docs: dict[str, bytes], release: str, page: str) -> bytes:
    _check(set(docs) == set(_GUIDES) and re.fullmatch("[0-9a-f]{12}", release)
           and page == f"Autograde-Ubuntu-Recovery-{release}.html")
    targets = {name: name for name in (page, "restore.html", "readiness.html", "receive.html", "handover.html")}
    sources = {}
    for name, (key, _, _) in _GUIDES.items():
        lines = docs[name].decode("utf-8").splitlines()
        headings = _headings(name, lines)
        sources[name] = (lines, headings)
        targets[name] = "#" + key
        for _, _, anchor, fragment in headings:
            targets[name + "#" + anchor] = "#" + fragment
    routes = "".join(f'<a href="#{key}">{label} ↓<span>{hint}</span></a>' for key, label, hint in _GUIDES.values())
    guides = "\n".join(_article(name, *source, targets) for name, source in sources.items())
    style = b64encode(sha256(_STYLE.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="ko">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{style}'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>Autograde · 수업 서버 복구 안내 · {release}</title>
<style>{_STYLE}</style></head>
<body id="home"><header><div class="bar"><b>Autograde</b><span>Ubuntu 24.04 · Python 기관 검토판 {release} · 표준판 및 Google 연동판</span></div></header>
<main><div class="intro"><h1>수업 서버 복구 안내</h1>
<a id="open-checklist" href="{page}">비상 복구 점검표 열기</a></div>
<nav class="routes" aria-label="운영 절차">{routes}</nav>
<div class="guide"><strong>작업 전에</strong> 두 서버를 동시에 공개하지 마세요. 이 파일은 복구 도구의 안내서입니다.
본문에서 설치용 <code>START.html</code>을 가리킬 때는 수령 후 생성되는 <code>autograde-new/START.html</code>을 여세요.
명령을 한 단계씩 실행하고 결과가 다르면 중지하세요.</div>
{guides}</main>
<footer>이 안내서는 오프라인에서 읽을 수 있습니다. 복구 실행과 운영 공개 승인은 기관 담당자가 진행합니다.</footer>
</body></html>""".encode("utf-8")
