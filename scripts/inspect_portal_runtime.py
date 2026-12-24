"""Compare browser runtimes in verified R10.39–R10.41 Mac handoffs, offline."""
from __future__ import annotations

import argparse
import base64
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import struct
import sys
import tarfile
import zlib
from zipfile import BadZipFile, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import build_portal_delivery as delivery
    from installation_review import kit
finally:
    sys.path.pop(0)

# Only trusted, local build sources. No code in the input folder runs here.
WORKSHOP = HERE.parent / "examples/python-workshop"
BROWSER = runpy.run_path(str(WORKSHOP / "browser/runtime.py"))
NOTICES = runpy.run_path(str(WORKSHOP / "semester/browser_notices.py"))
SUPPORTED = (delivery.CHECK_RELEASE, delivery.RECOVERY_RELEASE, delivery.RESUME_RELEASE)
COURSE_SHELL = "560c076de7dad22c810c649193175e8ae9eee8f521db68dbd55c9094868f8b3c"
EXTRAS = ("bzip2", "hacl", "karamel", "cpython-blake2", "blake2")
STUDIO_NOTICES = "autograde/workshops/faculty/studio_notices.json"
FULL_DIGEST = "40ce3caf1d297a8a29604deb964316e51974e7854255a734b8f90f01e1f951ff"
KIT_NAME = "Autograde-Institution-Python.tar.gz"
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def canonical(items) -> str:
    return digest(json.dumps(items, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def block(page: bytes, name: str) -> dict:
    opening = f'<script type="application/json" id="{name}">'.encode()
    require(page.count(opening) == 1, "실행 자료 블록의 개수를 확인하세요.")
    raw, end, _ = page.split(opening, 1)[1].partition(b"</script>")
    require(end, "실행 자료 블록이 완전하지 않습니다.")
    return kit._json(raw)


def components(data):
    # The worker contains two upstream JS files and our wrapper. Do not
    # attribute the entire worker to either file or count lock records as wheels.
    binaries = {key: data[key].encode() for key in ("worker", "bridge")}
    binaries.update({k: base64.b64decode(v, validate=True) for k, v in data["assets"].items()})
    return [{"name": name, "bytes": len(raw), "sha256": digest(raw)}
            for name, raw in sorted(binaries.items())]


def read_runtime(page, kind, title, location):
    data = block(page, "runtime" if kind == "editor" else "data")
    NOTICES["verify_runtime"](data)
    items = data["notices"]
    expected = 9 if kind == "server" else 14
    require(len(items) == expected and (expected == 9 or canonical(items) == FULL_DIGEST),
            "해당 실습 화면의 고지 수 또는 내용이 다릅니다.")
    return dict(id=kind, title=title, location=location, page_sha256=digest(page),
                notices=len(items), notices_sha256=canonical(items)), items, components(data)


def server_sources(raw):
    # The containing ZIP is already pinned. Read only the three named tar members
    # in memory and match the supplement against the actual installable wheel.
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        def read(name):
            member = archive.getmember("Autograde-Institution-Python/source/" + name)
            require(member.isfile() and 0 < member.size <= 16 << 20, "설치 구성 파일을 확인하세요.")
            return archive.extractfile(member).read()

        stock = read(kit.LAB)
        supplement = read("src/" + STUDIO_NOTICES)
        wheel = read(WHEEL)
    kit._check_lab(stock)
    with ZipFile(BytesIO(wheel)) as z:
        require(z.read(STUDIO_NOTICES) == supplement, "서버 원본과 설치 패키지의 추가 고지가 다릅니다.")
    with ZipFile(BytesIO(stock)) as z:
        page = z.read(kit.PAGE)
    require(json.loads(supplement) == NOTICES["extra_notices"](), "서버에 포함된 추가 고지가 다릅니다.")
    return page, dict(archive_sha256=digest(raw), stock_zip_sha256=digest(stock),
                      supplemental_file=STUDIO_NOTICES, supplemental_file_sha256=digest(supplement),
                      wheel_file=WHEEL, wheel_sha256=digest(wheel))


def server_evidence(raw, root, lab_digest, release):
    with ZipFile(BytesIO(raw)) as archive:
        report = kit._json(archive.read(root + "/review.json"))
        server = archive.read(root + "/" + KIT_NAME)
        require(report["release"] == release and report["host"] == "macOS-arm64"
                and report["kit_sha256"] == digest(server) and report["student_sample_sha256"] == lab_digest,
                "설치본과 자료실의 대조 기록이 다릅니다.")
        rows = [c for c in report["components"] if c["group"] == "학생 실습실"]
        require(len(rows) == len(BROWSER["NOTICES"]) == 9, "설치본의 원본 고지 수를 확인하세요.")
        for row, (key, title, source, pin) in zip(rows, BROWSER["NOTICES"], strict=True):
            member = f"notices/browser/{key}.txt"
            require(row["name"] == title and row["sha256"] == kit.PAGE_SHA256 and row["notices"] == [member]
                    and row["location"] == "https://raw.githubusercontent.com/" + source
                    and report["files"][member] == pin == digest(archive.read(root + "/" + member)),
                    "설치본의 학생 실습실 고지 원문을 확인하세요.")
    return server_sources(server)


def notice_files(items):
    records, files = [], {}
    for index, item in enumerate(items):
        data = item["text"].encode()
        source = item["url"]
        if index < 9:
            key, title, path, pin = BROWSER["NOTICES"][index]
            require(item["title"] == title and digest(data) == pin, "기본 고지 원문이 다릅니다.")
            source = "https://raw.githubusercontent.com/" + path
        else:
            key = EXTRAS[index - 9]
        name = f"notices/{key}.txt"
        files[name] = data
        records.append(dict(key=key, title=item["title"], url=item["url"], source=source,
                            path=name, sha256=digest(data), bytes=len(data), supplemental=index >= 9))
    return records, files


def inspect(folder):
    release, files = delivery._verified_files(folder, server_uname="arm64")
    require(release in SUPPORTED, "R10.39~R10.41 Apple Silicon Mac 자료실을 선택하세요.")
    pins = delivery.RELEASES[release]
    rows = [{"role": role, "name": name, "bytes": size, "sha256": pin}
            for role, (name, size, pin) in pins.items()]
    # Use only the verified memory snapshot, including previews recreated from
    # the instructor ZIP and checked byte-for-byte against the standalone ZIP.
    student = files["student/" + pins["student"][0]]
    with ZipFile(BytesIO(student)) as archive:
        page = archive.read(kit.PAGE)
    exercise = block(files["preview/Autograde-Python-Teaching.html"], "exercise")
    embedded = base64.b64decode(exercise["lab"], validate=True)
    require(embedded == page, "교수자 시연 안의 학생 실습실이 학생용 파일과 다릅니다.")
    public, items, assets = read_runtime(page, "student", "학생용 자전거 실습", kit.PAGE)
    studio, other, binaries = read_runtime(files["preview/MAKE-LESSON.html"], "editor", "교수자 과제 편집기",
                                            "MAKE-LESSON.html")
    require(other == items and binaries == assets, "교수자 편집기와 학생 실습실의 실행 환경이 다릅니다.")
    name = pins["institution"][0]
    stock, source = server_evidence(files["institution/" + name], name.removesuffix(".zip"), digest(student), release)
    installed, originals, base = read_runtime(stock, "server", "서버 기본 실습 템플릿",
                                             f"{kit.LAB}!/{kit.PAGE}")
    require(originals == items[:9] and base == assets, "설치본과 학생용 실행 환경이 다릅니다.")
    records, texts = notice_files(items)
    report = dict(schema="autograde.portal-runtime-inventory.v1", release=release,
                  host="macOS-arm64", manifest_sha256=digest(files["verification/delivery.json"]),
                  pyodide=BROWSER["VERSION"], python=BROWSER["PYTHON"],
                  source_archive=dict(url=BROWSER["PACKAGE_URL"], sha512=BROWSER["SHA512"]),
                  artifacts=rows, server=source, components=assets, pages=[
                      installed, public, dict(public, id="teaching", title="교수자 자전거 시연 안의 실습",
                                             location="Autograde-Python-Teaching.html#exercise.lab"), studio],
                  notices=records, notices_sha256=canonical(items), supplemental_sha256=canonical(items[9:]),
                  runtime_match=True, license_review_complete=False, publisher_verified=False,
                  production_approved=False)
    return report, texts


def _course_page(raw):
    """Only accept the server's single, bounded DEFLATE member. Never extract to disk."""
    name = kit.PAGE.encode()
    start, stop = 30 + len(name), len(raw) - 22 - 46 - len(name)
    require(stop > start, "ZIP")
    crc, packed, size = struct.unpack_from("<III", raw, 14)
    require(packed == stop - start and 0 < size <= 24 << 20, "ZIP")
    fields = struct.pack("<5H3I2H", 20, 0, 8, 0, 33, crc, packed, size, len(name), 0)
    directory = (b"PK\x01\x02\x14\x03" + fields + struct.pack("<3H2I", 0, 0, 0, 0o100644 << 16, 0) + name)
    end = struct.pack("<4s4H2IH", b"PK\x05\x06", 0, 0, 1, 1, len(directory), stop, 0)
    require(raw[:start] == b"PK\x03\x04" + fields + name and raw[stop:] == directory + end, "ZIP")
    stream = zlib.decompressobj(-15)
    page = stream.decompress(memoryview(raw)[start:stop], size + 1)
    require(len(page) == size and stream.eof and not stream.unused_data and zlib.crc32(page) == crc, "ZIP")
    return page


def verify_course(handoff: Path, path: Path):
    """Verify only the public shell and runtime. Do not record lesson-specific identifiers."""
    report, _ = inspect(kit.regular_path(handoff))
    require(report["release"] == delivery.RESUME_RELEASE, "과제 ZIP 대조에는 R10.41 자료실이 필요합니다.")
    try:
        page = _course_page(kit._read(path, 8 << 20))
        marker = b'<script type="application/json" id="data">{"lessons":'
        start = page.index(marker) + len(marker)
        stop = page.index(b',"worker":', start)
        require(0 < stop - start <= 640 << 10, "lesson")
        shell = sha256(memoryview(page)[:start])
        shell.update(memoryview(page)[stop:])
        require(shell.hexdigest() == COURSE_SHELL, "shell")
        # The sole variable range must be inert, script-safe public data.
        raw = page[start:stop]
        lessons = json.loads(raw.decode(), object_pairs_hook=kit._unique)
        require(b"<" not in raw and isinstance(lessons, list) and len(lessons) == 1, "lesson")
        lesson = lessons[0]
        require(isinstance(lesson, dict) and list(lesson) == ["id", "topic", "title", "task", "starter", "cases"]
                and lesson["id"] == "assigned" and lesson["topic"] == "수업 과제"
                and all(isinstance(lesson[k], str) for k in ("title", "task", "starter"))
                and isinstance(lesson["cases"], list) and 1 <= len(lesson["cases"]) <= 5
                and all(isinstance(case, dict) and list(case) == ["name", "input", "output"]
                        and all(isinstance(v, str) for v in case.values())
                        for case in lesson["cases"]), "lesson")
        _, items, binaries = read_runtime(page, "course", "", "")
        require(binaries == report["components"] and canonical(items) == report["notices_sha256"], "runtime")
    except (OSError, ValueError, TypeError, KeyError, RecursionError, zlib.error):
        raise ValueError("공개 연습 ZIP의 형식, 실행 환경 또는 고지를 확인하세요.") from None
    return dict(release=report["release"], course_shell_sha256=COURSE_SHELL, runtime_match=True,
                components=len(binaries), notices=len(items), notices_sha256=report["notices_sha256"],
                license_review_complete=False, publisher_verified=False, production_approved=False)


CSS = """*{box-sizing:border-box}body{margin:0;background:#f4f7fb;color:#172a43;font:16px/1.65 system-ui,sans-serif;
word-break:keep-all;overflow-wrap:anywhere}main{margin:auto;max-width:980px;padding:26px 22px 50px}
header,.summary,.row,summary{display:flex;align-items:center;justify-content:space-between;gap:14px}
header{padding-bottom:16px;border-bottom:1px solid #cbd6e3;font-size:14px}header strong{font-size:20px}
h1{font-size:clamp(26px,4.5vw,40px);line-height:1.3;margin:30px 0 10px;letter-spacing:-.04em}
h2{font-size:22px;margin:32px 0 8px}h3,p{margin:8px 0 14px}h3{font-size:17px}
header span,.tag{font-size:14px;color:#754100;background:#fff1d4;padding:4px 10px;border-radius:5px}
a{color:#064bbd;text-underline-offset:4px}a:focus-visible,summary:focus-visible{outline:3px solid #1855b7;outline-offset:2px}
.summary{margin-top:20px;display:grid;grid-template-columns:repeat(3,1fr)}
.summary div,section{background:white;border:1px solid #d2dcea;border-radius:10px;padding:18px}
.summary div{font-size:15px}.summary strong{display:block;font-size:23px;color:#076050}
.row,summary{padding:12px 0}.row strong,summary span{color:#1354af;white-space:nowrap}
details+details,.row+.row{border-top:1px solid #e0e6f1}
summary{cursor:pointer;color:#172a43;font-weight:650}summary span{font-weight:500;font-size:14px}
summary span::before{content:'펼치기 ＋'}details[open] summary span::before{content:'접기 －'}
code,pre{font:14px/1.55 ui-monospace,monospace;overflow-wrap:anywhere;word-break:break-all}
code{display:block;margin:4px 0 10px}pre{padding:14px;background:#f2f6fa;white-space:pre-wrap;word-break:normal;
max-height:390px;overflow:auto}small{font-size:14px;color:#40536a}section{padding:8px 20px}li+li{margin-top:.5em}
footer{margin-top:26px;font-size:14px}footer a{display:inline-block;margin:0 15px 8px 0}
@media(max-width:640px){main{padding:16px 14px}.summary{grid-template-columns:1fr;gap:8px}
.summary div{display:flex;align-items:center;justify-content:space-between;padding:10px 14px}.summary strong{font-size:19px}
section{padding:4px 12px}header{gap:6px;flex-wrap:wrap}h2{font-size:19px}body{font-size:15px}pre{font-size:13px}}
@media print{body{background:white}main{padding:0}pre{max-height:none;overflow:visible}.summary div,.row{break-inside:avoid}}"""


def notice_bundle(texts):
    """Save all notices at once, without downloading fifteen files in a burst."""
    stream = BytesIO()
    with ZipFile(stream, "w") as bundle:
        for path in sorted(texts):
            info = ZipInfo(path)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            bundle.writestr(info, texts[path])
    return stream.getvalue()


def render(report, texts):
    release = escape(report["release"])
    pairing = (f" {release} 서버용 자료실에는 교수자용 Classroom R10.39가 포함되어 있습니다."
               if release in (delivery.RECOVERY_RELEASE, delivery.RESUME_RELEASE) else "")
    if release == delivery.RESUME_RELEASE:
        pairing += (" 서버는 과제별 연습 ZIP에 기본 고지 9건과 추가 고지 5건을 함께 넣습니다."
                    " 실제로 내려받은 연습 ZIP은 --course-zip으로 별도 대조하세요.")

    def download(name):
        # file:// links can open a sibling text file instead of saving it.
        # Embed the verified bytes so the page also works on its own.
        payload = notice_bundle(texts) if name.endswith(".zip") else texts[name]
        body = base64.b64encode(payload).decode("ascii")
        return f'href="data:application/octet-stream;base64,{body}" download="{Path(name).name}"'

    style = base64.b64encode(sha256(CSS.encode()).digest()).decode()
    pages = "".join(f'<div class="row"><div><b>{escape(item["title"])}</b>'
                    f'<br><small>{escape(item["location"])}</small></div><strong>고지 {item["notices"]}건</strong></div>'
                    for item in report["pages"])
    files = "".join(f'<b>{escape(row["name"])}</b> · {row["bytes"]:,} B<code>{row["sha256"]}</code>'
                    for row in report["artifacts"] + report["components"])
    notices = []
    for index, item in enumerate(report["notices"], start=1):
        title, path = escape(item["title"]), item["path"]
        notices.append(f'<details><summary>{index:02}　{title}<span aria-hidden="true"></span></summary>'
                       f'<small>출처</small><code>{escape(item["source"])}</code>'
                       f'<small>원문 SHA-256</small><code>{item["sha256"]}</code>'
                       f'<a {download(path)} aria-label="{title} 원문 저장">원문 저장</a>'
                       f'<pre tabindex="0" lang="en">{escape(texts[path].decode())}</pre></details>')
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{style}'; base-uri 'none'; form-action 'none'">
<title>Python 실행 환경과 고지 원문 · Autograde {release}</title><style>{CSS}</style></head>
<body><main><header><strong>autograde</strong><span>기관 검토용 · {release}</span></header>
<h1>Python 실행 환경과 고지 원문</h1>
<p>학생용 실습, 교수자 시연과 과제 편집기, Apple Silicon Mac 서버에 포함된 브라우저 실행 파일을 대조했습니다.{pairing}</p>
<div class="summary"><div>실행 구성 파일<strong>5개 일치</strong></div><div>기본 고지<strong>9건</strong></div>
<div>추가 고지<strong>5건</strong></div></div>
<h2>자료마다 고지 수가 다른 이유</h2>
<p>서버 기본 템플릿에 고지 9건이 있습니다. 학생용 자전거 실습과 교수자용 두 화면은 여기에 5건을 더 담았습니다.
서버의 추가 고지 5건은 별도의 과제 편집기 파일에 들어 있습니다. 서버 원본과 설치 패키지에서 같은 내용을 확인했습니다.</p>
<section>{pages}<details><summary>실행 파일과 배포 ZIP의 SHA-256<span aria-hidden="true"></span></summary>
<p>Pyodide {report["pyodide"]} · Python {report["python"]} · 실행 코드 2개와 자료 3개를 비교했습니다.</p>
{files}</details></section>
<h2>기본 고지 9건</h2><p>제목을 선택하면 원문과 출처를 확인하고 개별 파일을 저장할 수 있습니다.</p>
<p><a {download(f"Autograde-Browser-Notices-{release}.zip")}>고지 14건과 구성 목록 한 번에 저장 (ZIP)</a></p>
<section>{''.join(notices[:9])}</section>
<h2>추가 고지 5건</h2><section>{''.join(notices[9:])}</section>
<h2>배포 전 별도 확인</h2>
<ul><li>이 기록은 배포 파일에 들어 있는 고지 원문과 브라우저 실행 자료를 대조한 결과입니다.
각 고지의 적용 범위와 소스 제공 조건은 별도로 검토하세요.</li>
<li>기관 서버의 다른 구성 요소와 채점기, 실행 중인 학교 서버, 교수자가 별도로 만든 과제 파일은 검사 범위에 포함되지 않습니다.</li>
<li>공급자 서명, 재배포 조건 확인과 기관 인수 승인이 남아 있습니다.</li></ul>
<footer><a {download("inventory.json")}>구성 목록 저장 (JSON)</a>
검토 폴더의 SHA256SUMS에서 파일별 검증값을 확인하세요.</footer></main></body></html>
""".encode()


def evidence(folder):
    report, files = inspect(folder)
    files["inventory.json"] = (json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    files["START.html"] = render(report, files)
    files["SHA256SUMS"] = "".join(f"{digest(data)}  {path}\n" for path, data in sorted(files.items())).encode()
    return files


def run(handoff: Path, output: Path, *, check=False):
    root, target = kit.regular_path(handoff), kit.regular_path(output)
    require(not target.is_relative_to(root) and not root.is_relative_to(target),
            "자료실과 분리된 폴더를 선택하세요.")
    if not check:
        require(not os.path.lexists(target) and target.parent.is_dir(), "기존 경로 밖에 새 폴더를 지정하세요.")
    files = evidence(root)
    if not check:
        # All inputs and generated bytes have passed before touching the target.
        target.mkdir(mode=0o700)
        (target / "notices").mkdir(mode=0o700)
        for name in sorted(files, key=lambda n: (n == "START.html", n)):
            path = kit.regular_path(target / name)
            with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(files[name])
    delivery._check_tree(target, files)
    return dict(release=kit._json(files["inventory.json"])["release"],
                files=len(files), inventory_sha256=digest(files["inventory.json"]),
                page_sha256=digest(files["START.html"]), notices=14, production_approved=False,
                license_review_complete=False, publisher_verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="R10.39~R10.41 브라우저용 Python 실행 자료와 고지를 대조합니다.",
                                     allow_abbrev=False)
    parser.add_argument("--handoff", type=Path, required=True, help="검증할 Apple Silicon Mac 자료실")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="생성할 새 검토 폴더")
    action.add_argument("--check", type=Path, help="기존 검토 폴더를 자료실과 다시 대조")
    action.add_argument("--course-zip", type=Path, help="R10.41 공개 연습 ZIP의 실행 환경과 고지만 대조")
    args = parser.parse_args()
    try:
        result = (verify_course(args.handoff, args.course_zip) if args.course_zip
                  else run(args.handoff, args.output or args.check, check=args.check is not None))
        print(json.dumps(result))
    except (OSError, BadZipFile, tarfile.TarError, KeyError, TypeError, RecursionError, ValueError) as exc:
        message = str(exc) if type(exc) is ValueError else "자료실, 검토 폴더와 파일 구성을 확인하세요."
        parser.error(message)
