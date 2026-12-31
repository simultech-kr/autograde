"""Deterministic instructor downloads for an isolated rehearsal. No course or student inputs."""
from base64 import b64encode
from hashlib import sha256

from . import instructor_trial as trial
from .instructor_trial_files import _archive, build_files

KIT = "Autograde-First-Class.zip"
TYPES = {
    "roster.csv": "text/csv; charset=utf-8",
    "materials.zip": "application/zip",
    "grades.xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

_STYLE = """
:root{font:16px/1.6 system-ui,sans-serif;color-scheme:light dark;--page:#f2f5fa;--paper:white;
--text:#1b2d42;--muted:#47596d;--accent:#124d98;--edge:#cfdbe9}
@media(prefers-color-scheme:dark){:root{--page:#0c1827;--paper:#16283d;--text:#f1f5fb;
--muted:#c2d1e1;--accent:#a3ccff;--edge:#3e526e}}
body{margin:0;background:var(--page);color:var(--text);word-break:keep-all;overflow-wrap:anywhere}
header{background:#142740;color:white;font-weight:700}
header div,main{max-width:52rem;margin:auto;padding:18px clamp(14px,4vw,36px)}
h1{margin:10px 0 4px;letter-spacing:-.04em;font-size:clamp(1.6rem,4vw,2rem)}
main>p{color:var(--muted);margin-top:4px}
.trial-kit{background:var(--paper);padding:clamp(14px,3.5vw,28px);border:1px solid var(--edge);border-radius:8px}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
li+li{border-top:1px solid var(--edge)}
strong{color:var(--accent)}code{font-size:.93em}
@media print{header,.trial-kit .trial-files{display:none}main,.trial-kit{padding:0;border:none}}
""" + trial.KIT_STYLE


def offline_page():
    style = b64encode(sha256(_STYLE.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{style}'; base-uri 'none'; form-action 'none'">
<title>모의 수업 준비 · Autograde</title><style>{_STYLE}</style></head>
<body><header><div>Autograde　/　교수자 실습</div></header>
<main><h1>모의 수업 준비</h1>
<p>학생 두 명으로 수강 등록부터 성적 공개까지 확인합니다. 바깥 ZIP만 풀고 세 파일을 이 안내서와 같은 폴더에 두세요.</p>
{trial.kit_body(offline=True)}
</main></body></html>""".encode()


def build_bundle():
    return _archive({"START.html": offline_page(), **build_files()})


def download(web, form):
    from .platform_service import PlatformBinaryResponse
    from .platform_state import PlatformAccessDenied, PlatformNotFound

    if not trial.can_offer_kit(web):
        raise PlatformAccessDenied()
    if not form:
        name, content, mime = KIT, build_bundle(), "application/zip"
    else:
        name = form.get("file")
        if set(form) != {"file"} or not isinstance(name, str) or name not in TYPES:
            raise PlatformNotFound()
        content, mime = build_files()[name], TYPES[name]
    return PlatformBinaryResponse(200, content, {
        "Content-Type": mime,
        "Content-Disposition": f'attachment; filename="{name}"',
        "X-Autograde-SHA256": sha256(content).hexdigest(),
    })
