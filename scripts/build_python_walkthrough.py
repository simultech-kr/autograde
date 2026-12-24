"""Build a standalone handout using only reviewed teaching pages and installation evidence."""
import argparse
import hashlib
import html
from pathlib import Path
import re


# Only these reviewed recordings can contribute active content to this handout.
RECORDINGS = (
    ("수업 진행", "Python-Demo.html", "a6476d97b55a1512cf4b7c37e3f8001b42d2db308d4d58cee51953954dfd9c4a"),
    ("오답 피드백", "Python-Preview.html", "761efe24c2e24f20fcf91372c8233101cdadcb2769d320562c50b5654e9cc853"),
)
CAPACITY = (
    ("ubuntu-class.html", "954462bba129fd1bb50b269d44bdd2783a9aca57937d4563df0d195265dec0c7"),
    ("mac-class.html", "de122b77f70b000ae283a6da9ea521587d7241398b6091f2079817f7fe051854"),
)
TEACHING = ("수업 설명", "Python-Lesson.html", "bfe1c32278960b3a532ca9be97992ce48802ab1966c04d6b356195c454bc798f")
PRACTICE = ("제출 전 연습", "Python-Practice.html", "d71ea6c8e9638f0336d8dbda841b5a9912a1f7bbeec4a2988433b7bf13354bbc")
PYTHON_TOUR = ("수업 진행", "Python-Demo.html", "a7fa2ccfa81bad6bf348fd4593097b715a04719c75b60ee2ff3af6b91b9e4ae0")
CLASSROOMS = {
    "R9.0": (
        ("ubuntu-class.html", "154fbc9f69cd465cf2b5517ec8cf157042591c7f87a81e704808317c8b7365e1"),
        ("mac-class.html", "f2cb3d3cbe68e8df0e13a8270721a1f777004e127e114f91601203a0c75ba523"),
    ),
    "R8.9": (
        ("ubuntu-class.html", "fbd2b26b58de204a8b08c8ef315349de16fe4968d039d751149733df8635c142"),
        ("mac-class.html", "4afd8479fec20bee932ab8dc3555701a56688b35f7c33afebcda77d9ad5db376"),
    ),
    "R8.5": CAPACITY,
    "R8.6": (
        ("ubuntu-class.html", "d7537a236475ec6d831c285bf1da9f7527dd65214b95c8c210270d68346ac17d"),
        ("mac-class.html", "7d512cfbafe8bdaeea3e52f1ee463a64d9293f1c8349781e0859af0bcdbe5408"),
    ),
}
REPORTS = {
    "R9.0": ("갱신과 복귀", "6efd526edd4e8dda55988ad41aa57716a65774d204486c9d5e55e8f9e3ffd547"),
    "R8.9": ("서버 갱신", "54826271494cd0405e0f18e4319eae646d8099eb3b571fd8c1206306ca904e63"),
    "R8.2": ("서버 복원", "43042718a5426e60ee93859a2955ac837524cf5b6d89328af892559fd5b2ec20"),
    "R8.3": ("서버 갱신", "7ef9ec3635b04b7745085a4777ea4e055dc89adb453ec1af2d0fa932a9e040b7"),
    "R8.4": ("서버 갱신", "d52106197a812af294bcd3b256cf4aa0d9fac9dd9786503a420dbc77c4c44ff6"),
    "R8.5": ("서버 갱신", "f9a5067a745c920a8c94e8b5acf7924393f634f3f20c138c9d85fe40ad0e5bb3"),
    "R8.6": ("서버 갱신", "f66bef940a118d8d327a42f716ee8bf99fd8c7aeff90c2a7a25dbb44874a7131"),
}


def _recording(path: Path, expected: str) -> str:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 << 20:
        raise ValueError(f"Missing or invalid recording: {path.name}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Recording requires review: {path.name}")
    page, count = re.subn("<header>.*?</header>", "", data.decode("utf-8"), flags=re.S)
    if count != 1:
        raise ValueError(f"Unexpected recording layout: {path.name}")
    return page


def _capacity_page(directory, pins):
    first, second = (re.sub(r"<title>[^<]*</title>", "<title>동시 제출</title>",
                            _recording(directory / name, digest), count=1) for name, digest in pins)
    head, separator, body = first.partition("<main>")
    if not separator or second.partition("<main>")[0] != head:
        raise ValueError("Unexpected comparison layout")
    switch = """
<style>
.choice{display:flex;align-items:center;justify-content:center;gap:6px;padding:14px 8px 0}
.choice label{display:flex;align-items:center;gap:7px;cursor:pointer;padding:8px 14px;
background:white;border:1px solid var(--line);border-radius:8px;font-size:14px;font-weight:650}
.choice label:has(:checked){color:#174eb6;background:#edf4ff;border-color:#4570c8}
.choice input{margin:0;accent-color:#174eb6}
.choice:has(#mac:checked)~#room-ubuntu,.choice:has(#ubuntu:checked)~#room-mac{display:none}
@media(max-width:380px){.choice label{font-size:13px;padding:9px}}
</style>
<div class="choice" role="radiogroup" aria-label="시험 환경 선택">
<label><input type="radio" id="ubuntu" name="room" aria-controls="room-ubuntu" checked>Ubuntu · 40명</label>
<label><input type="radio" id="mac" name="room" aria-controls="room-mac">Mac · 60명</label>
</div>"""
    return (head + switch + '<main id="room-ubuntu">' + body.partition("</main>")[0] +
            '</main><main id="room-mac">' + second.partition("<main>")[2])


def _faculty_tour(lessons: Path, evaluation: Path) -> bytes:
    """Keep simulated course work separate from the two recorded installation trials."""
    def template(name):
        return Path(__file__).with_name(name).read_text(encoding="utf-8")

    def lesson(recording):
        _, filename, pin = recording
        return _recording(lessons / filename, pin)

    release = "R9.0"
    title, digest = REPORTS[release]
    topics = [
        ("오답 검증", template("python_validation_walkthrough.html")),
        (PRACTICE[0], lesson(PRACTICE)),
        ("과제 수령", template("python_assignment_walkthrough.html")),
        ("제출과 정산", lesson(PYTHON_TOUR)),
        (RECORDINGS[1][0], lesson(RECORDINGS[1])),
        (TEACHING[0], lesson(TEACHING)),
        (title, _recording(evaluation / "Python-Readiness.html", digest)),
        ("동시 제출", _capacity_page(evaluation, CLASSROOMS[release])),
    ]
    tabs, options, frames = [], [], []
    for n, (name, content) in enumerate(topics):
        if n in (0, 6):
            tabs.append("<p>" + ("수업 실습" if n == 0 else "운영 시험 기록") + "</p>")
        caption = ("모의 수업" if n < 6 else "설치 시험 기록") + " · " + release
        tabs.append(f'<button type="button" aria-label="{name}" aria-pressed="{str(not n).lower()}" '
                    f'data-caption="{caption}" aria-controls="s{n}"><span>{n+1:02}</span>{name}</button>')
        options.append(f'<option value="{n}">{n+1:02} · {name}</option>')
        if n == 7:
            content = content.replace(".choice label{display:", ".choice label{color:#173c70;display:", 1)
        attr = "hidden data-content" if n else "srcdoc"
        frames.append(f'<iframe id="s{n}" title="{name}" sandbox="allow-scripts" '
                      f'{attr}="{html.escape(content, quote=True)}"></iframe>')
    return (template("python_faculty_tour.html").replace("<!-- topics -->", "".join(tabs))
            .replace("<!-- choices -->", "".join(options))
            .replace("<!-- screens -->", "\n".join(frames)).encode())


def render(lessons: Path, evaluation: Path, release: str = "R8.2") -> bytes:
    if release == "R9.0":
        return _faculty_tour(lessons, evaluation)
    tabs = []
    screens = []
    if release not in REPORTS:
        raise ValueError("Unreviewed evaluation release")
    label, digest = REPORTS[release]
    sources = [*RECORDINGS, (label, "Python-Readiness.html", digest)]
    has_teaching = release in {"R8.6", "R8.9"}
    has_handoff = release == "R8.9"
    if has_teaching:
        sources[0] = PYTHON_TOUR
        sources.insert(2, TEACHING)
    if has_handoff:
        sources.insert(1, ("과제 공유", "python_assignment_walkthrough.html", None))
    if release in CLASSROOMS:
        sources.append(("동시 제출", None, None))
    for i, (title, filename, expected) in enumerate(sources):
        if filename is None:
            page = _capacity_page(evaluation, CLASSROOMS[release])
        elif has_handoff and i == 1:
            # Only this local, fixed template may be embedded without a recording pin.
            page = Path(__file__).with_name("python_assignment_walkthrough.html").read_text("utf-8")
        else:
            source = lessons if filename in {PYTHON_TOUR[1], RECORDINGS[1][1]} else evaluation
            page = _recording(source / filename, expected)
        if not (has_handoff and i == 1):
            page = page.replace("</style>", "main{padding-top:18px} @media(min-width:900px) and "
                                "(max-height:730px){main{padding-top:10px}} </style>", 1)
        caption = f"합성 수업 · 서버 시험 {release}" if i >= 2 else "Python 입문 · 합성 예시 R8.1"
        attributes = ""
        if has_teaching:
            if i == 0:
                caption = "Python 입문 · 수업 예시 R8.6"
            if filename == TEACHING[1]:
                caption = "Python 입문 · 설명 예시 R8.6"
            short = ("수업", "피드백", "설명", "서버", "제출")
            if has_handoff:
                if i < 4:
                    caption = "Python 입문 · 오프라인 시연"
                short = ("수업", "공유", "피드백", "설명", "서버", "제출")
            short = short[i]
            attributes = f' aria-label="{title}" data-short="{short}"'
        tabs.append(f'<button type="button"{attributes} data-caption="{caption}" aria-pressed="{str(i == 0).lower()}" aria-controls="s{i}">'
                    f'<span>0{i+1}</span>{title}</button>')
        attr = "hidden data-content" if i else "srcdoc"
        screens.append(f'<iframe title="{title}" id="s{i}" sandbox="allow-scripts" '
                       f'{attr}="{html.escape(page, quote=True)}"></iframe>')
    shell = Path(__file__).with_name("python_classroom_walkthrough.html").read_text("utf-8").strip()
    if release == "R8.5":
        shell = shell.replace("max-width:915px", "max-width:1060px").replace(
            "max-width:750px", "max-width:835px")
    if has_teaching:
        shell = shell.replace("Python 입문 · 합성 예시 R8.1", "Python 입문 · 오프라인 시연" if has_handoff
                              else "Python 입문 · 수업 예시 R8.6")
        shell = shell.replace("max-width:915px", "max-width:1180px").replace(
            "max-width:750px", "max-width:940px")
        shell = shell.replace("</style>", """
nav button{min-height:44px}
@media(max-width:480px){
 nav button{font-size:0;gap:0;min-width:0;padding:4px 1px}
 nav button::after{content:attr(data-short);font-size:14px}
}
@media(max-width:350px){header small{font-size:10px}}
@media(prefers-color-scheme:dark){
 header,body{background:#111e30;color:#edf4ff}
 header{border-color:#3d506a}button,small{color:#ccd9ee}
 button:hover{background:#263955}button[aria-pressed=true]{background:#bee0ff;color:#09233c}
 button:focus-visible{outline-color:#ffcd85}
}
</style>""", 1)
    if has_handoff:
        shell = shell.replace("max-width:1180px", "max-width:1380px").replace(
            "max-width:940px", "max-width:1110px").replace("max-width:480px", "max-width:650px")
        shell = shell.replace("</style>", """
@media(max-width:395px){
 header>div{width:96%} nav{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:1px}
 nav button::after{font-size:13px}nav button{padding:0;letter-spacing:-.04em}
}
@media(prefers-color-scheme:dark){.choice label{color:#173c70}}
</style>""", 1)
    return shell.replace("<!-- topics -->", "".join(tabs)).replace(
        "<!-- screens -->", "\n".join(screens)).encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lessons", type=Path, required=True)
    parser.add_argument("--evaluation", type=Path, required=True)
    parser.add_argument("--release", choices=REPORTS, default="R8.2")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    document = render(args.lessons, args.evaluation, args.release)
    with args.output.open("xb") as stream:
        stream.write(document)
    print(hashlib.sha256(document).hexdigest())
