"""Package reviewed teaching screenshots as an offline, read-only UX walkthrough."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts.build_compact_portal import archive, sums
from scripts.build_portal_components import check
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read, _require

DOCS = ROOT / "docs"
MANIFEST = Path(__file__).with_name("walkthrough55.sha256")
ZIP = "Autograde-Walkthrough-R10.49.55.zip"
PAGES = {
    "START.html": "계정 안내",
    "portal-navigation.html": "역할 비교",
    "portal-section-menu.html": "권한 전환",
    "portal-menu-fit.html": "수업 메뉴",
    "portal-task-return.html": "정렬·복귀",
    "first-class-55.html": "첫 수업",
}
CLASS_PAGES = {
    "START.html": "수업 화면",
    "portal-accounts.html": "로그인·권한",
    "first-class-56.html": "안내문 만들기",
}
CLASS_MANIFEST = Path(__file__).with_name("walkthrough56.sha256")
SESSION_PAGES = {k.replace("-56.html", "-57.html"): v for k, v in CLASS_PAGES.items()}
SESSION_MANIFEST = Path(__file__).with_name("walkthrough57.sha256")
BOARD_MANIFEST = Path(__file__).with_name("walkthrough58.sha256")
BOARD_PAGES = {
    "START.html": "수업 화면",
    "operations.html": "메뉴·운영",
    "portal-accounts.html": "로그인·권한",
    "first-class-58.html": "안내문 만들기",
}
REFRESH_PAGES = {k.replace("-58.html", "-59.html"): v for k, v in BOARD_PAGES.items()}
REFRESH_MANIFEST = Path(__file__).with_name("walkthrough59.sha256")
SEAT_VIEWS = (
    ("menu", "로그아웃하기", "작성한 내용을 저장한 뒤 상단에서 계정·포털 → 로그아웃을 누르세요. "
     "로그인 화면을 확인하고 다른 탭도 닫으세요. 내려받은 성적표와 제출 파일은 따로 정리하세요."),
    ("warning", "만료 안내가 뜰 때", "화면을 보고만 있으면 30분 뒤에 로그인이 끝납니다. "
     "수업을 계속할 때는 계속 사용을 누르고 작성한 내용을 저장하세요. 최대 로그인 시간은 8시간입니다."),
    ("offline", "연결이 끊겼을 때", "수업 내용이 가려지면 새로고침하지 마세요. 연결을 복구한 뒤 다시 확인을 누르세요. "
     "같은 로그인이라면 하던 작업을 이어갈 수 있습니다. 화면이 가려져도 로그아웃된 것은 아닙니다."),
    ("ended", "이전 계정의 탭이 남았을 때", "이전 화면에서 작업을 이어갈 수 없습니다. 로그인 상태 확인을 눌러 "
     "현재 계정을 확인하세요. 본인 계정으로 로그인한 뒤 담당 수업에서 분반을 다시 여세요."),
)


def seat_step(html):
    """Append a keyboard-accessible, script-independent seat guide to the reviewed class tour."""
    step = '<article id="seat" aria-labelledby="seat-title">\n<h2 id="seat-title"><span>교수자</span>공용 PC에서 수업 마치기</h2>\n'
    step += '<p>개인 교수자 계정 기준입니다. 학생 포털과 IDE, 외부 인증 계정은 각각 종료하세요.</p>\n'
    for key, title, help_text in SEAT_VIEWS:
        opened = ' open' if key == 'menu' else ''
        step += f'<details{opened}><summary>{title}</summary><p>{help_text}</p>'
        step += f'<section aria-label="{title} 화면 비교">'
        for device, width in (('PC', 1366), ('휴대폰', 375)):
            file = f"{key}-{width}.png"
            step += (f'<figure><figcaption>{device} · {width}px</figcaption><a href="{file}">'
                     f'<img loading="lazy" src="{file}" alt="{device}에서 본 {title} 화면"></a></figure>')
        step += '</section></details>\n'
    style = """
main>nav{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));grid-auto-rows:1fr}
main>nav span{flex:none;min-width:2ch}
@media(max-width:920px){main>nav{grid-template-columns:repeat(2,minmax(0,1fr))}}
#seat details{border-top:1px solid #94a7bc;margin-top:14px}
#seat summary{cursor:pointer;padding:14px 0;min-height:48px;font-weight:650}
#seat summary:focus-visible{outline:3px solid #c77124;outline-offset:2px}
#seat summary+p{margin:0}
#seat img{width:auto;max-width:100%;max-height:500px}
#seat figure a{display:inline-block;max-width:100%}
#seat section{grid-template-columns:minmax(0,1fr) minmax(0,1fr);max-width:940px}
@media(max-width:810px){#seat section{grid-template-columns:minmax(0,1fr)}}
"""
    _require(all(html.count(t) == 1 for t in ("</style>", "</nav>", "</main>")), "Check seat guide layout")
    return (html.replace("</nav>", '<a href="#seat"><span>10</span>수업 마치기</a>\n</nav>')
            .replace("</style>", style + "</style>")
            .replace("</main>", step + "</article>\n</main>")
            .replace("첫 수업에서 재제출까지", "첫 수업부터 수업을 마칠 때까지")
            .replace("Chrome에서 모의 수업으로 검증한 화면입니다.", "01~09는 R10.49.56, 10은 R10.49.57 모의 수업 화면입니다."))
STYLE = """
html{scrollbar-gutter:stable}
body>.reviewer-bar{display:grid;grid-template-columns:1fr repeat(6,112px);align-items:center;
 width:min(1220px,92%);max-width:none;margin:0 auto;padding:10px 0;gap:0;border-bottom:1px solid #adbfd5;
 color:#162b48;font:600 15px/22px system-ui,sans-serif;letter-spacing:0;word-break:keep-all}
.reviewer-bar>strong{font:700 17px/26px system-ui,sans-serif;letter-spacing:-.4px}
.reviewer-bar>a{box-sizing:border-box;display:grid;place-items:center;text-align:center;min-height:46px;
 padding:4px 0;color:inherit;background:none;text-decoration:none;border:0;border-radius:0;border-bottom:3px solid transparent}
.reviewer-bar>a[aria-current]{color:#1550aa;border-color:currentColor}
.reviewer-bar>a:focus-visible{outline:3px solid #2272cb;outline-offset:-3px}
.reviewer-bar>a:hover{text-decoration:underline;text-underline-offset:4px}
@media(max-width:1000px){body>.reviewer-bar{grid-template-columns:repeat(6,minmax(0,1fr));font-size:14px}
 .reviewer-bar>strong{grid-column:1/-1;font-size:15px}}
@media(max-width:640px){body>.reviewer-bar{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(prefers-color-scheme:dark){body>.reviewer-bar{color:#e5efff;border-color:#435461}
 .reviewer-bar>a[aria-current]{color:#a9cbff}.reviewer-bar>a:focus-visible{outline-color:#ffc580}}
@media print{body>.reviewer-bar{display:none}}
"""


def render(name, raw, *, pages=PAGES, account="START.html"):
    html = raw.decode()
    html, n = re.subn(r'<nav class="review-tabs".*?</nav>', '', html, flags=re.S)
    _require(n == int(name in ("portal-navigation.html", "portal-task-return.html", "portal-section-menu.html"))
             and html.count("<body>") == 1 and "</style>" in html, "Check header structure")
    html = html.replace('<link rel="stylesheet" href="portal-review.css">', "")
    if name == "portal-navigation.html":
        html = html.replace("<h1>역할별 포털 화면</h1>", "<h1>이전 판의 역할별 화면</h1>")
        html = html.replace('<p id="review">', '<p>메뉴 변경을 비교하는 과거 화면입니다. 현재 교수자는 개인 계정으로 로그인합니다.</p><p id="review">')
    html = html.replace('<a href="portal-task-return.md">시험 기록</a>', '<a href="portal-menu-fit.html">수업 메뉴 비교</a>')
    html = html.replace('<a href="../architecture/portal-information-architecture.md">메뉴 구조</a>',
                        '<a href="portal-navigation.html">이전 역할별 메뉴</a>')
    if name in (account, "portal-menu-fit.html"):
        # Replace the standalone wordmark with the shared header.
        html, count = re.subn(r"<header><strong>Autograde</strong><span>[^<]+</span></header>", "", html)
        _require(count == 1, "Check standalone wordmark")
    if name == account:
        default = "|| views[0];"
        _require(html.count(default) == 1, "Check initial login example")
        html = html.replace(default, '|| (matchMedia("(max-width:640px)").matches ? views[1] : views[0]);')
        box = "max-width:1472px;margin:auto;padding:0 clamp(16px,3vw,44px);"
        _require(html.count(box) == 1, "Check the account page margins")
        html = html.replace(box, "margin:0;")
        html = html.replace("<body>", '<body><div class="account-review">').replace("</body>", "</div></body>")
        html = html.replace("</style>", ".account-review{" + box + "}</style>", 1)
    style = STYLE
    if pages in (CLASS_PAGES, SESSION_PAGES, BOARD_PAGES, REFRESH_PAGES):
        if pages in (SESSION_PAGES, BOARD_PAGES, REFRESH_PAGES) and name == "START.html":
            html = seat_step(html)
        html = html.replace("portal-section-menu.html#access", "START.html#course")
        html = html.replace("portal-menu-fit.html#practice", "START.html#roster-wait")
        # Keep the original masthead for printed and separately saved handouts.
        style = STYLE.replace("repeat(6,112px)", "repeat(3,134px)").replace("repeat(6,minmax", "repeat(3,minmax")
        style += """
@media screen{.reviewer-bar+header{display:none}
body>.reviewer-bar{width:min(1440px,94vw)}.reviewer-bar>a{min-width:0}}
"""
        if pages in (BOARD_PAGES, REFRESH_PAGES):
            style = style.replace("repeat(3,134px)", "repeat(4,124px)").replace("repeat(3,minmax", "repeat(4,minmax", 1)
            style = style.replace("repeat(3,minmax", "repeat(2,minmax")
        if name == "START.html":
            style += """
@media(prefers-color-scheme:dark){body{background:#111d2e;color:#e0edff}
p,figcaption,footer,label:not([hidden]){color:#c7d9f1}
article,nav a,select{background:#192a40;color:#e1edff;border-color:#4a6584}
nav a:hover{background:#304767}nav a[aria-current]{background:#275caa}
a{color:#acccff}h2 span{color:#d4e7ff;background:#244368}}
"""
        elif name == "operations.html":
            if pages == REFRESH_PAGES:
                scores = _read(Path(__file__).with_name("walkthrough_scores.html"), 16 << 10).decode()
                html, count = re.subn(r'<section id="operations">.*?</section>', lambda _: scores, html, flags=re.S)
                _require(count == 1, "Check the operations section")
                html = html.replace('<a href="#operations">관리자</a><a href="#small">작은 화면</a>',
                                    '<a href="#scores">채점·점수</a><a href="#operations">관리자</a>')
                html = html.replace('"mobile.png"', '"operations-mobile.png"')
                html = html.replace('합성 수업을 사용한 개발 화면입니다.', '연습용 수업으로 촬영한 화면입니다.')
                style += """
.score-screens{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,1fr);align-items:start;gap:16px}
@media(max-width:720px){.score-screens{grid-template-columns:minmax(0,1fr)}
.score-screens a:last-child{max-width:375px;justify-self:center}}
@media print{fieldset .score-screens{grid-template-columns:minmax(0,3fr) minmax(0,1fr)}}
"""

            html = re.sub(r'((?:href|src)=")([a-z0-9-]+\.png")', r'\1ops-\2', html)
            html = html.replace("../portal57/tour/START.html", "START.html")
            html = html.replace('../capacity57/index.html">모의 수업 대기열', 'START.html#latest-submit">재제출 결과')
            html = html.replace("<header><div><strong>Autograde</strong>", "<header><div>")
            style += """
@media screen{body>.reviewer-bar+header{display:block}header nav{min-height:48px;width:100%}
header nav a{flex:1;text-align:center;justify-content:center}header div{max-width:1250px}}
@media(max-width:640px){header nav{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0}}
"""
        elif name == account:
            html = html.replace("시험 계정으로 촬영한 화면입니다.", "R10.49.55 시험 계정으로 촬영한 로그인·분반 배정 예시입니다.")
        else:
            # Do not copy the review navigation styles into the student handout.
            html = html.replace("head > title,head > style", "head > title,head > style:not([data-review])")
        style = '</style><style data-review>' + style
    bar = '<div class="reviewer-bar" role="navigation" aria-label="포털 화면 안내"><strong>Autograde · 모의 수업 화면</strong>'
    for dest, title in pages.items():
        active = ' aria-current="page"' if dest == name else ''
        bar += f'<a href="{dest}"{active}>{title}</a>'
    return html.replace("</style>", style + "</style>", 1).replace("<body>", "<body>\n" + bar + "</div>").encode()


def files(number=55):
    _require(type(number) is int and number in (55, 56, 57, 58, 59), "Unknown release")
    pages, manifest, account = {
        55: (PAGES, MANIFEST, "START.html"),
        56: (CLASS_PAGES, CLASS_MANIFEST, "portal-accounts.html"),
        57: (SESSION_PAGES, SESSION_MANIFEST, "portal-accounts.html"),
        58: (BOARD_PAGES, BOARD_MANIFEST, "portal-accounts.html"),
        59: (REFRESH_PAGES, REFRESH_MANIFEST, "portal-accounts.html"),
    }[number]
    # Only the individually reviewed fixtures. Never scan local user screenshots.
    items = {}
    for row in _read(manifest, 32768).decode("ascii").splitlines():
        pin, name = row.split("  ")
        _require(re.fullmatch(r"(?:testing|guide)/(?:[a-z0-9-]+/)*[a-zA-Z0-9-]+\.(?:html|png|json)", name),
                 "Unexpected asset")
        raw = _read(DOCS / name, 2 << 20)
        _require(sha256(raw).hexdigest() == pin, name)
        target = name.split("/", 1)[1]
        if number == 55 and target == "portal-accounts.html":
            target = "START.html"
        if number >= 57 and target.startswith(("assets/faculty-idle/", "assets/faculty-turnover/")):
            target = target.rsplit("/", 1)[-1]
        if number == 59 and target.startswith("assets/score-refresh/"):
            target = "ops-" + target.removeprefix("assets/score-refresh/")
        if number >= 58 and target.startswith("assets/operations-live/"):
            leaf = target.removeprefix("assets/operations-live/")
            target = "operations.html" if leaf == "index.html" else "ops-" + leaf
        if number >= 56 and target.startswith("assets/first-course-portal/"):
            target = target.removeprefix("assets/first-course-portal/")
            if target == "index.html":
                target = "START.html"
        _require(target not in items, "Duplicate")
        if target in pages:
            raw = render(target, raw, pages=pages, account=account)
        elif number >= 56:
            _require(re.fullmatch(r"(?:assets/faculty-accounts/)?[a-z0-9-]+\.png", target), "Unknown example")
        else:
            _require(target.startswith("assets/") and target.endswith((".png", ".json")), "Unknown page")
        items[target] = raw
    _require(pages.keys() <= items.keys(), "Missing page")
    for name in pages:
        for dest in re.findall(r'(?:href|src)="([^"#]+)', items[name].decode().split("<script>")[0]):
            _require(dest in items, "Missing asset " + dest)
    items["SHA256SUMS"] = sums({k: sha256(v).hexdigest() for k, v in items.items()})
    items[f"Autograde-Walkthrough-R10.49.{number}.zip"] = archive(items)
    return items


def repository_pages(items, number=57):
    """Reuse the reviewed image originals so repository tours do not need a duplicate PNG set."""
    _require(type(number) is int and number in (57, 58, 59), "Unknown repository tour")
    manifest, pages = {
        57: (SESSION_MANIFEST, SESSION_PAGES), 58: (BOARD_MANIFEST, BOARD_PAGES),
        59: (REFRESH_MANIFEST, REFRESH_PAGES),
    }[number]
    targets = {}
    for row in _read(manifest, 32768).decode("ascii").splitlines():
        _, source = row.split("  ")
        if source.endswith(".png"):
            relative = source.removeprefix("testing/assets/")
            name = ("assets/" + relative if relative.startswith("faculty-accounts/")
                    else relative.split("/")[-1])
            if relative.startswith(("operations-live/", "score-refresh/")):
                name = "ops-" + name
            _require(name in items and name not in targets, source)
            targets[name] = "../../" + relative
    result = {}
    for name in pages:
        page = items[name].decode()
        for target, path in targets.items():
            page = page.replace(f'"{target}"', f'"{path}"')
        if name == "START.html":
            picker = "const file = screen.value +"
            _require(page.count(picker) == 1, "Check the relative screen selector")
            page = page.replace(picker, "const file = '../../first-course-portal/' + screen.value +")
        result[name] = page.encode()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--release", type=int, choices=(55, 56, 57, 58, 59), default=55)
    parser.add_argument("--doc-pages", action="store_true", help="Link the repository's existing test screenshots")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    items = files(args.release)
    if args.doc_pages:
        if args.release not in (57, 58, 59):
            parser.error("--doc-pages requires --release 57, 58 or 59")
        pages = repository_pages(items, args.release)
        if not args.check:
            _require(args.output.resolve() == args.output, "원본 문서 경로를 확인하세요.")
            args.output.mkdir(mode=0o700)
            for name, raw in pages.items():
                receive._write(args.output / name, raw)
        check(args.output, pages)
        print(json.dumps({"release": f"R10.49.{args.release}", "pages": len(pages), "repository_only": True}))
        return
    filename = f"Autograde-Walkthrough-R10.49.{args.release}.zip"
    if not args.check:
        with receive.destination(args.output, DOCS) as dest:
            for name, raw in items.items():
                path = dest / name
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                receive._write(path, raw)
    check(args.output, items)
    print(json.dumps(dict(pages=sum(k.endswith(".html") for k in items), archive=filename, sha256=sha256(items[filename]).hexdigest(),
                          synthetic=True, screenshots=sum(k.endswith(".png") for k in items),
                          bytes=len(items[filename]), production_approved=False), indent=2, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
