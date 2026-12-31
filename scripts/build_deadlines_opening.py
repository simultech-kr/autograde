"""Build the institution handover for both schema 29 editions. No order data or private keys."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_deadlines_desk as previous, build_installed_pack as pack, build_portal_desk as writer
from scripts import build_inspection_desk as inspection, deadlines_components as components
from scripts.build_gradebook_delivery import _private
from scripts.field_review.desk_site import _hash, _once
from scripts.inspection import pages as inspector
from scripts.opening import entry, pages
from scripts.qa_files import _cli_path, _read, _require

RELEASE = previous.VERSION
FOLDER = "Autograde-School-" + RELEASE
REVIEWED = "99fcd73f135b5be21c85227c6f92213e231a23196a1345fd5dc1c249edbbf68e"
ARCHIVE = "a752abb14f66468084989fbd3753480a74244571fb53d1d7b987bcb51aa07f7b"
INSPECTOR = "b0a4dffe3b1e69bb19b3f3e33f052e22009cb09ad7f285b369480086df702bf1"
RECEIVER = "c12674a9700f0147df85956ac44339190d6a466df5b0d8cc9b190933c32d02b5"
ERROR = "학생별 마감판 도우미와 구성 명세, 오프라인 인수 도구, 출력 경로를 확인하세요."


def digest(raw):
    return sha256(raw).hexdigest()


def _application(media, site):
    """Use current inventory identifiers with the reviewed, identical dependency trees."""
    baseline = _read(pack.ASSETS / "baseline.json", 32 << 10)
    _require(components.VERSION == RELEASE and digest(baseline) == pack.BASELINE
             and components.sources.catalogue(media) == pack.catalogue(), ERROR)
    data = components.sources.select(media, json.loads(baseline))
    _require(len(data) == 6 and all(row["installer"] == previous.supplier.INSTALLERS[row["edition"], 2]
                                   for row in data.values()), ERROR)
    selection = json.dumps(data, sort_keys=True, separators=(",", ":"))
    _require(digest(site) == previous.site.PIN and site == previous.site._program(), ERROR)
    with ZipFile(BytesIO(site)) as program:
        _require(program.namelist() == ["__main__.py"], ERROR)
        current = program.read("__main__.py")

    parts = {"__main__.py": inspection.ENTRY, "current_site.py": current,
             "selections.py": ("import json\nPROFILES = json.loads(" + repr(selection) + ")\n").encode()}
    for subdir, files in (
        ("", ()), ("deploy/", ("deployment_config", "installation_profile")),
        ("inspection/", ("cli", "routes")), ("installation_review/", tuple(pack.PRIOR)),
        ("installed_pack/", ("cli", "npm_tree", "wheels")), ("portal_health/", ("engine",)),
    ):
        package = "scripts/" + subdir
        parts[package + "__init__.py"] = b""
        for name in files:
            member = package + name + ".py"
            raw = _read(ROOT / member, 64 << 10)
            if member == "scripts/installed_pack/cli.py":
                raw = _once(raw.decode(), previous.PREVIOUS, RELEASE).replace("운영 이력판", "학생별 마감판").encode()
            parts[member] = raw
    for name, body in parts.items():
        compile(body, name, "exec")
    return pack.archive(parts)


def _rewrap(original, text):
    for tag in ("script", "style"):
        text = _once(text, _hash(original, tag), _hash(text, tag))
    return text.encode()


def _opening():
    original = pages.opening().decode()
    text = original.replace(previous.PREVIOUS, RELEASE)
    text = _once(text, "e0d6c0c18db4", previous.PREVIOUS)
    for key, pin in previous.site.MANIFESTS.items():
        text = _once(text, previous.MANIFESTS[previous.PREVIOUS][key][:16], pin[:16])
    standard, google = (previous.supplier.intake.COUNTS[key] for key in ("standard", "google"))
    text = _once(text, "표준판은 501개, Google 연동판은 502개", f"표준판은 {standard}개, Google 연동판은 {google}개")
    text = _once(text, 'edition === "standard" ? 503 : 504', f'edition === "standard" ? {standard + 2} : {google + 2}')
    text = _once(text, "설치 중단 점검</dt>", "신규 설치 오류 점검</dt>")
    text = _once(text, "갱신 전에 새 백업과 복원 연습을 마치세요.",
                 "갱신 전에 새 백업과 복원 연습을 마치세요. 새 서버를 처음 기동하면 DB가 28에서 29로 이전됩니다. "
                 "<b>이전한 DB를 구판에서 열 수 없습니다.</b>")
    text = _once(text, "서버를 처음 설치한다면 전달받은 폴더를 열고 파일 구성을 확인하세요.",
                 "학교별 발급 확인을 거쳐 <code>ready</code> 폴더에서 설치했다면 <b>설치 후 수업 준비</b>를 선택하세요.")
    text = _once(text, "열기 전에 확인할 자료", "학교별 자료를 받았나요?")
    text = _once(text, "<p>도우미 ZIP의", """<p><code>order</code>와 <code>support</code>가 있다면
      학교별 발급 확인 도구에서 상태를 먼저 확인하세요. 주문 폴더만 따로 준비하지 마세요.</p>
      <p>도우미 ZIP의""")
    text = _once(text, "자리 교대 후 이전 학생 자료가 남지 않는지 확인하세요.</dd></div>",
                 """자리 교대 후 이전 학생 자료가 남지 않는지 확인하세요.</dd></div>
        <div><dt>개인 마감과 점수 공개</dt><dd>별도의 ‘마감 후 공개’ 과제에 두 학생이 제출한 뒤 첫 학생만 45분 연장하세요.
        분반 마감 직후에는 첫 학생만 다시 제출할 수 있고 두 번째 학생만 점수를 볼 수 있습니다.
        첫 학생의 점수는 개인 마감 후에 확인하세요. 재시작 후에도 같은지 대조하세요.</dd></div>""")
    return _rewrap(original, text)


def _prepare(body):
    original = body.decode()
    text = _once(original, "<h1>수업 서버 설치 도우미</h1>",
                 '<a href="START.html">← 처음으로</a><h1>서버 자료 준비와 현장 점검</h1>')
    text = _once(text, "학생별 마감판 · 처음 설치하거나 기존 수업을 갱신한 뒤, 교수자와 함께 확인하세요.",
                 '학생별 마감판 · 두 폴더(portal·offline)로 처음 설치한다면 <a href="START.html">첫 화면에서 오프라인 설치</a>를 선택하세요.')
    text = _once(text, "파일 일치, 내부·HTTPS 연결, 두 좌석 교대, 개인 마감, 점수 공개, 보고서와 점검 이력를",
                 "설치 파일과 패키지, 내부·HTTPS 연결, 두 좌석 교대, 개인 마감, 점수 공개, 보고서와 점검 이력을")
    return _rewrap(original, text)


def _field(raw):
    """Preserve the deadline tasks and bind both diagnostic readers to the same installation."""
    adapted = inspector.adapt("site/START.html", raw, INSPECTOR)
    profile = _private(pages, "06d09386f31acc554d648a709d0e7d26bf5396fe4d27c43ecd4bc0657ef2506c")
    profile.MANIFESTS = previous.site.MANIFESTS
    original = profile.field(adapted).decode()
    text = _once(original, 'require(["3405e7cc80d5", "e0d6c0c18db4"].includes(row.release));',
                 'require(row.release === version);')
    text = _once(text, "운영 이력판 3405e7cc80d5와 수업 준비 점검판 e0d6c0c18db4를", f"학생별 마감판 {RELEASE}만")
    text = _once(text, "기관 평가판 <b>3405e7cc80d5</b>", f"기관 평가판 <b>{RELEASE}</b>")
    text = _once(text, "<h2>1. 서버에서 점검하기</h2>", """<h2>1. 서버에서 점검하기</h2>
<p class="tip">갱신 시 새 서버의 첫 기동으로 DB가 29로 이전됩니다. 이전한 DB는 구판으로 열지 마세요.
파일 점검만으로 DB 이전을 확인할 수 없습니다. 첫 기동 뒤 파일과 접속을 확인하고 수업을 검수하세요.</p>""")
    _require(previous.PREVIOUS not in text and "e0d6c0c18db4" not in text
             and all(row[0] in text for row in previous.site.TASKS), ERROR)
    return _rewrap(original, text)


def _intake(media):
    from scripts import build_deadlines_order as offline
    record = offline.publish(media, media / offline.FOLDER, verify=True)
    tool = _read(media / offline.FOLDER / offline.TOOL, 128 << 10)
    _require(record["release"] == RELEASE and record["tool_sha256"] == RECEIVER == digest(tool)
             and record["manifest_sha256"] == previous.supplier.CATALOG
             and record["offline_manifest_sha256"] == offline.CATALOG and not record["orders_created"], ERROR)
    runner = _read(entry.ROOT / "Receive.py", 16 << 10)
    _require(digest(runner) == "a14c101e29a119cb897f55d1d4b7f3b9f78bb93ad5b1f697c78d031310b81fc8", ERROR)
    compile(runner, "Receive.py", "exec")
    return {"Receive.py": runner, "intake/Offline-Intake.pyz": tool}


def files(media):
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir(), ERROR)
    raw = _read(media / (previous.FOLDER + ".zip"), 512 << 10)
    _require(digest(raw) == REVIEWED == previous.ARCHIVE, ERROR)
    with ZipFile(BytesIO(raw)) as z:
        payload = {name.removeprefix(previous.FOLDER + "/"): z.read(name) for name in z.namelist()}
    previous.verify(media / previous.FOLDER, payload)
    app = _application(media, payload.pop("site/" + previous.site.COMMAND))
    _require(digest(app) == INSPECTOR, ERROR)
    payload["site/Inspect.pyz"] = app
    payload["site/START.html"] = _field(payload["site/START.html"])
    payload["prepare.html"] = _prepare(payload["START.html"])
    payload["START.html"] = _opening()
    payload.update(_intake(media))
    del payload["SHA256SUMS"]
    _require(len(payload) == 11, ERROR)
    payload["SHA256SUMS"] = "".join(f"{digest(body)}  {name}\n" for name, body in sorted(payload.items())).encode()
    return payload


def build(media, folder, *, check=False):
    payload = files(media)
    output = _private(writer, "fc13c7a349289d6e95030541ebbda04972b281dc64002c1b11c0a405171ebf5e")
    output.FOLDER, output.VERSION = FOLDER, RELEASE
    output.KITS = previous.KITS
    output.files = lambda _: payload
    archive = output.archive(payload)
    _require(len(archive) <= 512 << 10 and digest(archive) == ARCHIVE, ERROR)
    result = output.build(media, folder, check=check)
    _require(result["zip_sha256"] == ARCHIVE, ERROR)
    return dict(result, orders_created=0, previous=REVIEWED, zip_bytes=len(archive),
                entries={name: digest(body) for name, body in payload.items()})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        report = build(args.media, args.output, check=args.check)
    except (OSError, ValueError, RuntimeError, KeyError, BadZipFile):
        parser.error(ERROR)
    print(json.dumps(report, sort_keys=True, indent=2))
