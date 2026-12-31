"""Offline evidence for the installer wrappers and seat checks.

Only repository builders are run. No file from a delivery ZIP is executed.
"""
import ast
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from scripts import build_classroom55 as kits
from scripts import build_classroom55_receipt as receipt
from scripts import build_site55 as site
from scripts.delivery_signature.verify import _require

NUMBER = 59
VERSION = "R10.49.59"
SEATS = f"Autograde-Seats-{VERSION}"
CLI = SEATS + ".pyz"
PAGES = ("START.html", "classroom/START.html", "seats/START.html", "server/START.html")


def _helpers(version):
    return (*PAGES, "check.py", "SHA256SUMS", "seats/SHA256SUMS", f"seats/Autograde-Seats-{version}.pyz")


HELPERS = _helpers(VERSION)


class _Page(HTMLParser):
    """Look for separately supplied resources, excluding ordinary navigation links."""

    def __init__(self):
        super().__init__()
        self.assets = set()
        self.scripts = 0

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.scripts += 1
        for key, value in attrs:
            if (key in ("src", "srcset", "poster", "xlink:href", "srcdoc")
                    or (key == "href" and tag != "a") or (key == "data" and tag == "object")):
                self.assets.add(f"{tag}.{key}")


def _page(raw):
    page = _Page()
    text = raw.decode("utf-8")
    page.feed(text)
    page.close()
    if re.search(r"""@import\b|\bimport\s+['"]|\b(?:url|fetch|import|require|Worker)\s*\(""", text, flags=re.I):
        page.assets.add("CSS or script reference")
    _require(page.scripts == 1 and not page.assets, "안내 페이지의 추가 리소스를 검토하세요.")
    return page.scripts


def _imports(sources):
    """Check static imports against packaged Python files and the interpreter."""
    modules = {name[:-3].replace("/", ".").removesuffix(".__init__") for name in sources}
    _require(all(name.endswith(".py") for name in sources), "점검 도구에 Python 외의 파일이 있습니다.")
    standard = set()
    for name, raw in sources.items():
        for node in ast.walk(ast.parse(raw, filename=name)):
            if isinstance(node, ast.Import):
                names = [part.name for part in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    _require(node.level == 1 and "/" in name, "상대 경로의 대상을 확인하세요.")
                    parent = name.rsplit("/", 1)[0].replace("/", ".")
                    names = [parent + "." + item for item in
                             ([node.module] if node.module else [part.name for part in node.names])]
                else:
                    names = [node.module]
            else:
                continue
            for module in names:
                if module in modules:
                    continue
                root = module.split(".")[0]
                _require(root in sys.stdlib_module_names, f"추가 Python 구성 요소를 확인하세요. {name}")
                standard.add(root)
    return standard


def _seats(media, number=NUMBER):
    folder = "Autograde-Seats-" + kits.selected(number).release.VERSION
    cli = folder + ".pyz"
    # Reproduce the wrapper, version substitution and package index, then
    # compare with the standalone seat ZIP and the independently pinned hash.
    content = site.files(release=number)
    archive = folder + ".zip"
    rebuilt = content.pop(archive)
    _require(kits.checked(media / folder / archive, kits.SEATS[number], 256 << 10) == rebuilt,
             "좌석 점검 도구가 원본 코드와 다릅니다.")
    with ZipFile(BytesIO(content[cli])) as z:
        files = {name: z.read(name) for name in z.namelist()}
        _require(len(z.infolist()) == len(files) == 12, "좌석 점검 도구의 구성 파일을 확인하세요.")
    standard = _imports(files)
    seats = dict(zip_sha256=kits.digest(rebuilt), pyz_sha256=kits.digest(content[cli]),
                 archive=archive, program=cli, builder="scripts/build_site55.py",
                 files={name: kits.digest(raw) for name, raw in files.items()},
                 stdlib_imports=sorted(standard))
    return content, seats


def _package(media, name, row, target, edition, details, seats, number=NUMBER):
    # The inputs to assemble include the original teacher guide, server
    # setup page and the actual seat archive. review_zip checks every byte
    # of the result, including ZIP metadata, against the delivered product.
    source = kits.catalog.install(edition, target, number)
    server_pin = kits.selected(number).release.DELIVERIES[source]
    _require(isinstance(details, dict) and details.get("source_server_sha256") == server_pin
             and details.get("grader_cpu") == target.split("-")[1], "서버 원본과 대상 장비를 확인하세요.")
    files = kits.assemble(media, target, edition, number)
    if number == 59:
        actual = kits.review_zip(receipt.source(media, "classroom", name, number), files)
    else:
        # The current release assembles selected ZIPs on demand. Verify the
        # entire serialization against the separately pinned receiver manifest.
        pin, size = kits.serialize(files)
        actual = {"sha256": pin, "bytes": size}
    helpers = _helpers(kits.selected(number).release.VERSION)
    _require({p for p in files if not p.startswith(("grader/", "server/"))} == set(helpers) - {"server/START.html"},
             "추가 도구 및 고지 파일 구성을 확인하세요.")
    _require(actual["sha256"] == row["sha256"] == details.get("zip_sha256")
             and actual["bytes"] == row["size"]
             and details.get("files") == {k: kits.digest(v) for k, v in files.items()},
             "설치 ZIP과 구성 목록을 다시 확인하세요.")
    _require(all(files["seats/" + file] == body for file, body in seats.items()),
             "설치 ZIP의 좌석 점검 도구가 배포 원본과 다릅니다.")
    return dict(zip_sha256=actual["sha256"], edition=edition, target=target, source_server_sha256=server_pin,
                files={k: details["files"][k] for k in helpers},
                inline_scripts={p: _page(files[p]) for p in PAGES},
                checker_stdlib_imports=sorted(_imports({"check.py": files["check.py"]})))


def collect(media: Path, components: dict, number=NUMBER) -> dict:
    """Bind all six archive identities to reviewed inputs and repo sources."""
    _require(type(number) is int and number in (59, 60), "검토할 설치판 번호를 확인하세요.")
    version = kits.selected(number).release.VERSION
    manifest = receipt.manifests(number)["classroom"]
    rows = {row["name"]: row for row in json.loads(manifest)["artifacts"]}
    listing = components.get("packages")
    _require(components.get("schema") == f"autograde.classroom{number}.components.v1"
             and components.get("release") == version
             and components.get("sums_sha256") == receipt.INDEXES[number]
             and all(components.get(k) is False for k in ("full_sbom", "signed", "production_approved",
                                                        "redistribution_approved", "license_review_complete"))
             and isinstance(listing, dict) and set(listing) == set(rows) and len(rows) == 6,
             f"{version} 통합판 6종의 구성 목록이 필요합니다.")
    seats, seat_record = _seats(media, number)
    packages = {}
    imports = set(seat_record["stdlib_imports"])
    for target in kits.guide.TARGETS:
        for edition in kits.guide.EDITIONS:
            name = f"Autograde-Classroom-{version}-{edition}-{target}.zip"
            entry = _package(media, name, rows[name], target, edition, listing[name], seats, number)
            packages[name] = entry
            imports.update(entry["checker_stdlib_imports"])
    return dict(
        schema=f"autograde.classroom{number}.helpers.v1", release=version,
        manifest_sha256=kits.digest(manifest), packages=packages, seats=seat_record,
        sources={"START.html": "scripts/classroom55/guide.py",
                 "classroom/START.html": "scripts/classroom55/pages.py",
                 "server/START.html": "scripts/classroom55/pages.py",
                 "check.py": "scripts/classroom55/check.py",
                 "seats/START.html": "scripts/site55/guide.py"},
        original_guide_sha256=kits.selected(number).guide,
        stdlib_imports=sorted(imports), external_imports=[], external_assets=[],
        dedicated_notice_files=[], review_required=True, production_approved=False,
        redistribution_approved=False, license_review_complete=False,
        scope=[
            "설치 ZIP 6종 안의 좌석 점검 도구, 설치 검사기, 안내 화면 4종과 지문 목록을 대조했습니다.",
            "Python 정적 import와 HTML 리소스 선언 및 일부 CSS·스크립트 참조를 확인했습니다. 동적 실행은 확인하지 않았습니다.",
            "추가 도구 전용 고지 파일은 없습니다. 자체 코드와 내장 스크립트의 출처 및 별도 고지 필요 여부를 확인하세요.",
            "서버 내부, 채점기, 현장 Python·Docker·브라우저, 설치 ZIP 밖의 수령·갱신 도구는 이 범위에서 제외합니다.",
        ],
    )
