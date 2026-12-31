"""New-install R10.49.45 kit, including an offline viewer for a recovery drill."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from html import unescape
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import pack_quiz_classroom as old
from scripts import python_source_4945 as release

NAME = "Autograde-Python-Setup-R10.49.45"
HERE = ROOT / "scripts"
pin = old.previous.pin
SERVER = {
    "README.md": "7b0926be964db61bee7137e3d52bd613f8fa1580272bcd92e2bf011c475a6928",
    "CHECK.json": "26d20e28f0adf856adc7ffb875551a1cc1c5df7aa7811403b2272c3e3a5249df",
    **{f"server/{edition}.tar.gz": digest for edition, (_, digest) in release.ARCHIVES.items()},
}
RECOVERY = {
    "python_source_4930.py": release.ENGINE,
    "python_source_4945.py": "371bf9e3b743ead52f965aeb62175143410968869c7d0de5b9e975d5532c1b4f",
    "python_source_base_4945.json": release.BASE_HASH,
}
SUPPORT = {
    "RECOVER.md": "85608c340dd53187e7ae1861ec03c562caddce559e2b9c117bae8990f788cc04",
    "check.html": "c6f4530062357530052eff91f2df6ba260935b6f4f495044cc19979949e19923",
    "operator.html": "d7ce1484d23dcb4faf5307d914b6f4121266acc7f2c75fb40ef3be8c776ce68b",
    "check.js": "c4d108ce516e04918be075c04efbf59b82fb8c1e9f0dc2a5ab934c47a99d5345",
}
OPERATOR = "e6c97a100e4bcb7cc65ffa96f8f71d73646e103fba6669f26375006b09bedebf"


def once(source, before, after):
    if source.count(before) != 1:
        raise ValueError("설치 안내의 교체 위치를 확인하세요.")
    return source.replace(before, after)


def support(name):
    return pin(HERE / "quiz_restore_handoff" / name, SUPPORT[name])


def dashboard():
    script = support("check.js")
    result = support("check.html").decode()
    for key, value in (("PIN", b64encode(sha256(script).digest()).decode()), ("STYLE", old.asset("style.css")),
                       ("JS", script.decode())):
        result = once(result, "__" + key + "__", value)
    return result.encode()


def runbook(markdown):
    # Pinned HTML fragment from Pandoc (GFM). Compare every shell block with
    # the operator guide so the printed and browser instructions stay aligned.
    content = support("operator.html").decode()
    commands = re.findall(r"```bash\n(.*?)\n```", markdown.decode(), re.S)
    shown = re.findall(r'<pre class="bash"><code>(.*?)</code></pre>', content, re.S)
    if not (len(commands) == 9 and commands == [unescape(command) for command in shown]):
        raise ValueError("운영 안내의 명령이 서로 다릅니다.")
    content = content.replace('<pre class="bash">', '<pre class="bash" tabindex="0">')
    content = re.sub(r'<section id="([1-5])-[^"]+" class="level2">', r'<section id="step-\1" class="level2">', content)
    if not all(content.count(f'id="step-{i}"') == 1 for i in range(1, 6)):
        raise ValueError("운영 절차 5단계를 확인하세요.")
    content = once(content, "<h2>4. 대체 서버에만 복원</h2>", """<h2>4. 대체 서버에만 복원</h2>
<p class="warn">정기 점검을 마쳤다면 <a href="#step-5">5단계에서 접속을 확인</a>하세요.
기존 데이터에 문제가 있어 새 장비로 옮길 때만 아래 절차를 사용합니다.</p>""")
    content = once(content, '<section id="step-4"', """
<nav><a href="CHECK.html">3단계 결과 점검과 인쇄 →</a><a href="#step-5">접속 재개 점검으로 이동</a></nav>
<section id="step-4" """.rstrip())
    return ("""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>백업·복원 운영 절차 · Autograde Python</title><style>""" + old.asset("style.css") + """
main,.wrap{max-width:990px} .level1{background:none;border:0;padding:0;margin:0}
.level3{background:var(--bg);border-radius:8px;margin:14px 0;padding:14px}
pre code{color:inherit;font-size:14px} table{width:100%;table-layout:fixed;border-collapse:collapse;margin:20px 0}
th,td{text-align:left;vertical-align:top;padding:10px;border-bottom:1px solid var(--line)}
th{background:var(--soft)}th:first-child{width:36%}h2,h3{margin-bottom:12px}
#step-4{border:2px solid var(--warn)}.level1>p:first-of-type{margin-top:10px}
@media print{section{break-inside:auto}pre,tr{break-inside:avoid}header a{display:none}}
@media(max-width:540px){table,tbody,tr,td{display:block}thead{display:none}td:first-child{font-weight:bold;
padding-bottom:0;border:0}pre{padding:10px}td{padding-left:0;padding-right:0}}
</style></head><body id="top"><header><div class="wrap"><span class="brand">Autograde Python</span>
<a href="START.html#backup">← 첫 수업 준비</a></div></header><main>
<p class="kicker">Ubuntu 24.04 · 전산 담당자</p><nav aria-label="운영 절차">
<a href="#step-1">1. 설치 확인</a><a href="#step-2">2. 중지와 백업</a><a href="#step-3">3. 복원 연습</a>
<a href="#step-4">4. 대체 서버 복원</a><a href="#step-5">5. 접속 확인</a></nav>""" + content +
            """<nav><a href="CHECK.html">점검표 열기</a><a href="#top">처음으로 ↑</a>
<a href="BACKUP.md">원문 받기</a></nav></main></body></html>""").encode()


def guide_and_start(raw):
    # Reuse the checked six-step classroom guide. Recovery belongs to the
    # administrator's section and must not interrupt the teacher's lesson.
    sections = raw.decode().split("\n## ")
    if len(sections) != 10 or not sections[3].startswith("운영자 · 수업을 복원하기 전에\n"):
        raise ValueError("설치 안내의 장 구성을 확인하세요.")
    body = old.lesson("\n## ".join(sections[:3] + sections[4:]))
    body = once(body, "먼저 `START.html",
                "수업 백업 절차는 BACKUP.md, 복원 연습 결과는 CHECK.html에서 확인하세요.\n먼저 "
                "`START.html")
    start = old.welcome(body)
    start = once(start, "기관 평가판 · R10.49.44", "기관 평가판 · R10.49.45")
    start = once(start, "R10.49.44 · 공용 실습실", "R10.49.45 · 공용 실습실")
    nav = '<a href="#recovery">원본 대조</a>'
    start = once(start, nav, '<a href="#backup">수업 백업</a>' + nav)
    recovery = '<section id="recovery">'
    start = once(start, recovery, """<section id="backup">
<div class="row"><h2>수업 백업과 복원 연습</h2><a href="#top">처음으로 ↑</a></div>
<p>채점이 끝나면 서버에 저장한 학생 코드와 성적, 교수자 과제를 백업합니다.
수업 보관이나 삭제는 학생 정보를 파기하는 별도 작업입니다.</p>
<p class="warn">설치 ZIP에는 학생의 코드와 점수가 없습니다. 복원 연습에서 최신 데이터와 대조하고,
수업을 보관하거나 삭제한 뒤에는 파기 이전 자료가 되살아나지 않도록 최신 파기 이력을 관리하세요.</p>
<nav aria-label="복원 연습"><a href="BACKUP.html">1. 전산 담당자용 절차</a>
<a href="CHECK.html">2. 점검 결과 확인과 인쇄 →</a></nav>
</section>
""" + recovery)
    return body.encode(), start.encode()


def assemble(folder):
    files = {name: pin(folder.absolute() / name, digest) for name, digest in SERVER.items()}
    files["README.md"], files["START.html"] = guide_and_start(files["README.md"])
    files["BACKUP.md"] = pin(ROOT / "docs/operations/python-quiz-recovery-operator.md", OPERATOR)
    files["BACKUP.html"] = runbook(files["BACKUP.md"])
    files["CHECK.html"] = dashboard()
    for name, digest in RECOVERY.items():
        files["recovery/" + name] = pin(HERE / name, digest)
    files["recovery/RECOVER.md"] = support("RECOVER.md")
    # The six screen captures still show the original .44 class. Retain
    # attribution and identify the new server version independently.
    files["Python-Class.html"] = once(old.walkthrough(), "기관 평가판 R10.49.44 ·",
                                      "R10.49.45 수업 안내 · R10.49.44에서 촬영한 화면입니다.").encode()
    prepare = old.prepare().decode()
    for edition, (_, digest) in release.ARCHIVES.items():
        name = f"server/{edition}.tar.gz"
        prepare = once(prepare, old.PINS[name] + "  " + name, digest + "  " + name)
    files["prepare.sh"] = prepare.encode()
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name, data in sorted(files.items())).encode("ascii")
    return files


def pack(folder, output):
    output = output.absolute()
    if (output.name != NAME + ".zip" or output.parent.resolve(strict=True) != output.parent
            or os.path.lexists(output)):
        raise ValueError("기존 파일을 보존하세요. 새 파일이 필요합니다. " + NAME + ".zip")
    files = assemble(folder)
    with TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / output.name
        with ZipFile(path, "x") as z:
            for name, data in sorted(files.items()):
                item = ZipInfo(NAME + "/" + name)
                item.create_system = 3
                item.external_attr = 0o100600 << 16
                item.compress_type = ZIP_STORED if name.endswith(".gz") else ZIP_DEFLATED
                z.writestr(item, data)
        with ZipFile(path) as z:
            if len(files) != len(z.namelist()) or any(z.read(NAME + "/" + n) != b for n, b in files.items()):
                raise ValueError("ZIP에 들어간 파일과 원본이 다릅니다.")
        digest = sha256(path.read_bytes()).hexdigest()
        path.chmod(0o600)
        os.link(path, output)
    return digest


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(pack(args.server, args.output), args.output.name, sep="  ")
