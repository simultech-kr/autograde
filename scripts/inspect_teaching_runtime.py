"""Offline browser-runtime evidence for approved sets of evaluation archives.

Keep the older Mac portal reader intact. No input program is executed or
extracted. Only digest-pinned distribution bytes enter the nested readers.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts import inspect_portal_runtime as portal, mac_lab_lineage as lineage
finally:
    sys.path.pop(0)


RELEASE = "R10.49.5"
CLASSROOM = "R10.49.11"
PREVIOUS_CLASSROOM = "R10.49.10"
ARCHIVES = {
    "student": ("Autograde-Python-Practice-Addition.zip", 6_819_883,
                "4d8affec780216eb7593bf3cbe742079114695c66287f924dc4f6ec4d0c2a49b"),
    "teaching": ("Autograde-Python-Teaching-R10.49.5-Instructor-Only.zip", 21_832_052,
                 "d6dcb6b3ac3b342103494670aa78b5eb5608586909335bb215252f8fb17813ed"),
    "institution": ("Autograde-Python-Institution-R10.49.5.zip", 114_524_537,
                    "fc556854ea495dc9ede30e8b0de337bfd0773e3bc24879b62882ce6cbe3e3d38"),
}
# Pin the exact set of distributed artifacts for each release. A server-only update can
# reuse the reviewed teaching archives but must explicitly pin the new ZIP.
APPROVED_EDITIONS = {
    RELEASE: ARCHIVES,
    PREVIOUS_CLASSROOM: {
        "student": ("student/Autograde-Student-Decimal.zip", 6_820_404,
                    "75ef3a22956715cfe16fb3bd998c21cb52dc078ccd7259d9f31ff234bf031498"),
        "cafe": ("preview/Autograde-Cafe.html", 18_292_201,
                 "10db5b997e75f9c377300478e22091986ce2032926ec8514b01723f94f26fc45"),
        "teaching": ("Autograde-Python-Instructor-Only.zip", 14_878_843,
                     "f32295a86678cf7d4a59fdb45e3f779b028fabeb2b42ed6a8eb1090a73968668"),
        "institution": ("operations/Autograde-Python-Institution-R10.49.10.zip", 114_634_249,
                        "53d49d48e144152ac10e82009f1185119951eaf1ef35dfb3d5a3b22b594c6fef"),
    },
    "R10.49.7": {
        "student": ARCHIVES["student"],
        "teaching": ("Autograde-Python-Teaching-R10.49.7-Instructor-Only.zip", 29_030_508,
                     "0d6734d4f0f8751f593b141524f50db9637f9afa2491942be45f84556218aa45"),
        "institution": ("Autograde-Python-Institution-R10.49.7.zip", 114_560_716,
                        "bc054b4faa02172619280ddf296106ae6ab883b4c4547841d79edd629e885424"),
    },
    "R10.49.6": {
        "student": ARCHIVES["student"],
        "teaching": ("Autograde-Python-Teaching-R10.49.6-Instructor-Only.zip", 28_847_030,
                     "b427110ef3e474154b4db4cf939ad9b504884ca1f9e01660e8b8e61c180db358"),
        "institution": ("Autograde-Python-Institution-R10.49.6.zip", 114_541_273,
                        "676bfaa95c6f4a68346f3b3d1abb9322f0cd4bc1e14288cd5929d1d83a388113"),
    },
}
APPROVED_EDITIONS[CLASSROOM] = {
    **APPROVED_EDITIONS[PREVIOUS_CLASSROOM],
    "institution": (f"operations/Autograde-Python-Institution-{CLASSROOM}.zip", 114_639_202,
                    "72b8c04a1135c7e122524ac5a122ee4ea4cd3c5ff995943a43e38158450d6ea7"),
}
PAGE = portal.kit.PAGE
PAGES = (
    ("student", PAGE, "학생용 덧셈 연습", "data"),
    ("teaching", "practice/" + PAGE, "교수자용 묶음의 덧셈 연습", "data"),
    ("teaching", "authoring/instructor-only/MAKE-LESSON.html", "교수자 과제 편집기", "runtime"),
    ("teaching", "authoring/workshop/lesson.html", "자전거 대여료 시연", "lab-data"),
)


def _archives(release):
    portal.require(release in APPROVED_EDITIONS, "검증값이 등록된 배포판을 선택하세요.")
    return APPROVED_EDITIONS[release]


def _read(root, role, release=RELEASE):
    name, size, pin = _archives(release)[role]
    raw = portal.kit._read(root / name, size)
    portal.require(len(raw) == size and portal.digest(raw) == pin, f"{name}의 크기 또는 SHA-256이 다릅니다.")
    return raw


def _page(raw, marker):
    data = portal.block(raw, marker)
    portal.NOTICES["verify_runtime"](data)
    # verify_runtime also accepts the nine-entry stock server template.
    # This release requires the full supplement in every user-facing page.
    portal.require(len(data["notices"]) == 14 and portal.canonical(data["notices"]) == portal.FULL_DIGEST,
                   "학생·교수자 화면에 고지 14건이 모두 있어야 합니다.")
    tree = lineage.lab._embedded(data)
    return data["notices"], portal.components(data), tree


def teaching_pages(root, release):
    """Read the pinned pages shown to teachers and students without running the HTML."""
    with (ZipFile(BytesIO(_read(root, "student", release))) as student,
          ZipFile(BytesIO(_read(root, "teaching", release))) as teacher):
        portal.require(student.namelist() == [PAGE], "학생용 파일 구성을 확인하세요.")
        public = student.read(PAGE)
        if release in (PREVIOUS_CLASSROOM, CLASSROOM):
            yield "student", PAGE, "학생용 Decimal 연습", "data", public
            yield "cafe", "Autograde-Cafe.html", "학생용 카페 3주 실습", "data", _read(root, "cafe", release)
            yield "teaching", "MAKE-LESSON.html", "교수자 과제 편집기", "runtime", teacher.read("MAKE-LESSON.html")
            yield "teaching", "practice.html", "자전거 대여료 시연", "runtime", teacher.read("practice.html")
        else:
            portal.require(teacher.read("practice/" + PAGE) == public, "두 덧셈 실습 HTML이 다릅니다.")
            for role, location, title, marker in PAGES:
                yield role, location, title, marker, public if role == "student" else teacher.read(location)


def inspect(root, release=RELEASE):
    pages, servers = [], {}
    for role, location, title, marker, raw in teaching_pages(root, release):
        current = _page(raw, marker)
        if role == "student":
            reference = current
        portal.require(current == reference, "교수자와 학생의 브라우저 실행 자료가 다릅니다.")
        pages.append(dict(role=role, title=title, location=location, page_sha256=portal.digest(raw), notices=14))

    items, components, tree = reference
    with ZipFile(BytesIO(_read(root, "institution", release))) as institution:
        for edition, label in (("standard", "표준판"), ("google", "Google 선택판")):
            path = edition + "/" + portal.KIT_NAME
            server = institution.read(path)
            stock, servers[edition] = portal.server_sources(server)
            record, original, assets = portal.read_runtime(stock, "server", label + " 서버 템플릿",
                                                          path + "!/" + portal.kit.LAB + "!/" + PAGE)
            portal.require(original == items[:9] and components == assets, "기관 서버와 학생의 실행 자료가 다릅니다.")
            pages.append(dict(record, role="institution", edition=edition))
        # This is the same digest-pinned stock ZIP in both editions.
        with tarfile.open(fileobj=BytesIO(server), mode="r:gz") as archive:
            stock_zip = archive.extractfile("Autograde-Institution-Python/source/" + portal.kit.LAB).read()
        sources = lineage.inspect_lab(stock_zip)

    notices, texts = portal.notice_files(items)
    report = dict(schema="autograde.teaching-runtime.v1", release=release,
                  pyodide=portal.BROWSER["VERSION"], python=portal.BROWSER["PYTHON"],
                  distribution=[dict(role=k, name=n, bytes=s, sha256=h)
                                for k, (n, s, h) in _archives(release).items()],
                  pages=pages, components=components, server_templates=servers,
                  upstream=dict(url=portal.BROWSER["PACKAGE_URL"], sha512=portal.BROWSER["SHA512"],
                                files=lineage.lab.FILES, tree_sha256=tree, fetched=False),
                  source_references=sources, notices=notices, notices_sha256=portal.FULL_DIGEST,
                  runtime_match=True, production_approved=False, publisher_verified=False,
                  license_review_complete=False)
    texts["inventory.json"] = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    return report, texts


STYLE = portal.CSS + """
.row>div,summary{min-width:0}a[download]{display:inline-flex;align-items:center;min-height:44px}
.major{background:#16499d;color:white;padding:7px 14px;border-radius:7px;text-decoration:none}
.major:hover{text-decoration:underline}summary:focus-visible,a:focus-visible{outline-offset:2px}
@media(prefers-color-scheme:dark){body{background:#101a28;color:#e9f0fd}.summary div,section{background:#17263a;
border-color:#435372}a,.row strong,summary span{color:#a5c8ff}.summary strong{color:#83ddc1}
small{color:#bfcede}summary{color:inherit}pre{background:#0e1727}a:focus-visible,summary:focus-visible{outline-color:#90beff}}
"""


def render(report, texts):
    # The review page is self-contained. Only the 14 texts and the public inventory are downloadable.
    def link(name, label, raw, style=""):
        return (f'<a class="{style}" download="{name}" href="data:application/octet-stream;base64,'
                f'{b64encode(raw).decode()}">{escape(label)}</a>')

    release = report["release"]
    _archives(release)
    intro = ("학생용 Decimal·카페 연습과 교수자용 편집기·자전거 시연에서 같은 Python 실행 자료를 확인했습니다."
             if release in (PREVIOUS_CLASSROOM, CLASSROOM) else "학생에게 전달하는 덧셈 실습과 교수자 묶음 속 덧셈 실습이 같은 파일임을 확인했습니다.")
    delivery = "학생용 연습 ZIP"
    count = "파일<strong>4개" if release in (PREVIOUS_CLASSROOM, CLASSROOM) else "ZIP<strong>3개"
    rows = "".join(f'<div class="row"><div><b>{p["title"]}</b><br><small>{p["location"]}</small></div>'
                   f'<strong>고지 {p["notices"]}건</strong></div>' for p in report["pages"])
    files = "".join(f'<b>{row["name"]}</b> · {row["bytes"]:,} B<code>{row["sha256"]}</code>'
                    for row in report["distribution"] + report["components"])
    entries = []
    for i, row in enumerate(report["notices"], start=1):
        raw = texts[row["path"]]
        save = link(Path(row["path"]).name, row["title"] + " 원문 저장", raw)
        entries.append(f'<details><summary>{i:02}　{escape(row["title"])}<span aria-hidden="true"></span></summary>'
                       f'<small>출처</small><code>{escape(row["source"])}</code><small>SHA-256</small>'
                       f'<code>{row["sha256"]}</code>{save}<pre tabindex="0" lang="en">{escape(raw.decode())}</pre></details>')
    archive = link(f"Autograde-Browser-Notices-{release}.zip", "고지 14건과 구성 목록 저장 (ZIP)",
                   portal.notice_bundle(texts), "major")
    manifest = link("inventory.json", "구성 목록 저장 (JSON)", texts["inventory.json"])
    style = b64encode(sha256(STYLE.encode()).digest()).decode()
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{style}'; base-uri 'none'; form-action 'none'">
<title>브라우저 Python 실행 자료 · Autograde {release}</title><style>{STYLE}</style></head>
<body><main><header><strong>Autograde</strong><span>기관 검토용 · {release}</span></header>
<h1>Python 실습 고지와 실행 자료</h1>
<p>{intro}
교수자용 ZIP에는 정답이 포함되므로 학생에게는 {delivery}만 전달하세요.</p>
<p>{archive}</p>
<div class="summary"><div>대조한 배포 {count}</strong></div><div>실행 구성<strong>5개 일치</strong></div>
<div>고지 원문<strong>14건</strong></div></div>
<h2>실습 화면과 서버 템플릿</h2>
<p>학생과 교수자가 사용하는 네 화면에는 기본 고지 9건과 추가 고지 5건이 있습니다. 두 서버 설치판은
기본 템플릿에 9건을 넣고 추가 5건은 별도 파일에 둡니다. 서버 소스와 설치용 wheel에 든 추가 고지가 일치했습니다.</p>
<section>{rows}<details><summary>파일별 SHA-256<span aria-hidden="true"></span></summary>
<p>Pyodide {report["pyodide"]} · Python {report["python"]} · 실행 코드 2개와 자료 3개를 대조했습니다.</p>
{files}</details></section>
<h2>기본 고지 9건</h2><section>{''.join(entries[:9])}</section>
<h2>추가 고지 5건</h2><section>{''.join(entries[9:])}</section>
<h2>검토 범위와 남은 확인 사항</h2>
<ul><li>저장소에 고정한 검증값과 대조했습니다. 외부 원본을 다시 내려받지 않았습니다.</li>
<li>Stackframe 이식본과 musl, LLVM compiler-rt 수정본은 정확한 버전 확인이 필요합니다.
구성 목록에 비교에 사용한 소스와 근거를 기록했습니다.</li>
<li>서버의 다른 구성 요소, 채점기와 교수자가 새로 만든 과제는 검사 범위에서 제외했습니다.
배포자 서명, 고지 적용 범위와 소스 제공 조건은 별도 검토가 필요합니다.</li></ul>
<footer>{manifest}</footer></main></body></html>""".encode()


def run(handoff, target, check=False, *, release=RELEASE):
    root, target = map(portal.kit.regular_path, (handoff, target))
    packaged = check and release in (PREVIOUS_CLASSROOM, CLASSROOM) and target == root / "review"
    portal.require(packaged or not (target.is_relative_to(root) or root.is_relative_to(target)), "별도 경로를 선택하세요.")
    report, files = inspect(root, release)
    files["START.html"] = render(report, files)
    files["SHA256SUMS"] = "".join(f"{portal.digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    if check:
        portal.delivery._check_tree(target, files)
    else:
        portal.delivery._publish_tree(target, files)
    return dict(release=release, pages=len(report["pages"]), notices=len(report["notices"]),
                inventory_sha256=portal.digest(files["inventory.json"]), production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=APPROVED_EDITIONS, default=RELEASE)
    parser.add_argument("--handoff", required=True, type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", type=Path)
    action.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.handoff, args.check or args.output,
                             check=args.check is not None, release=args.release)))
    except (ValueError, OSError, KeyError, BadZipFile, tarfile.TarError) as error:
        parser.error(str(error) if type(error) is ValueError else "검토 파일과 경로 구성을 확인하세요.")
