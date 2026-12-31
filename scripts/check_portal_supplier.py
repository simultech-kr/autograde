"""Compare the current review media before issue. No key material, orders or network."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_desk as desk, build_readiness_delivery as supplier
from scripts.institution_receiving.receive import _write, _publish
from scripts.portal_components.readiness_inventory import inventory
from scripts.qa_files import _cli_path, _read, _require

INDEX = "00-Autograde-" + desk.VERSION + ".html"
DESK_ZIP = "37706ecaa34000f5d6617ff5b49d42137d03c5dd7ca821b82366de54a445abf1"
DESK_SUMS = "6090cb824ac1dcb2da50eda082bff053194816e9db0179193d312f2354c676a2"
SEAT_RECORD = "cf202e8a70cb6103555b3bad8fb5260911b95b10c03d0d48057eb7467960ce38"
SEATS = {
    "Autograde-IDE-Mac-0.5.46-0ecfa4d7": "Mac IDE 0.5.46",
    "Autograde-IDE-Ubuntu-0.5.41-663f9fe8": "Ubuntu IDE 0.5.41",
    "Autograde-IDE-WSL2-0.5.41-7eb5a8e7": "WSL2 IDE 0.5.41",
    "Autograde-VSCode-0.5.46-bc8ea4dd": "VS Code 확장 0.5.46",
}
EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
ERROR = "설치·갱신 ZIP, 인수 목록, 통합 도구가 같은 검토판인지 확인하세요."
SEAT_ERROR = "좌석용 안내서와 파일 목록을 확인하세요."
INDEX_ERROR = "해당 검토판의 공급사 화면이 없거나 내용이 다릅니다. 원본을 확인하세요."


def data(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def digest(raw):
    return sha256(raw).hexdigest()


def seats(media):
    raw = _read(ROOT / "docs/testing/assets/grade176/media.sha256", 32 << 10)
    _require(digest(raw) == SEAT_RECORD, SEAT_ERROR)
    pins = {name: pin for pin, name in (line.split("  ", 1) for line in raw.decode().splitlines())}
    pages = {}
    for folder, title in SEATS.items():
        page = "README.txt" if "VSCode" in folder else "START.html"
        for name in (page, "SHA256SUMS"):
            path = folder + "/" + name
            _require(digest(_read(media / path, 512 << 10)) == pins[path], SEAT_ERROR)
        pages[folder + "/" + page] = title
    return pages


def inspect(media):
    release = supplier.publish(media, media / supplier.FOLDER, verify=True)
    folder = media / desk.FOLDER
    proof = desk.build(media, folder, check=True)
    manifest = _read(folder / "intake/delivery.json", 1 << 20)
    _require(release["release"] == desk.VERSION and proof["zip_sha256"] == DESK_ZIP
             and proof["sums_sha256"] == DESK_SUMS and digest(manifest) == supplier.CATALOG
             == release["manifest_sha256"], ERROR)
    packages = {row["name"]: row["sha256"] for row in json.loads(manifest)["artifacts"]}
    inventories = {}
    for edition in EDITIONS:
        name = supplier.intake.server(edition)
        path = media / supplier.intake.PORTAL / name
        row = inventory(_read(path, 16 << 20), edition)
        _require(row["zip_sha256"] == packages[name] and row["release"] == desk.VERSION, ERROR)
        inventories[edition] = row
    _require(all(inventories["standard"][key] == inventories["google"][key]
                 for key in ("web", "lab", "vendor", "wheel")), ERROR)
    summary = dict(release=desk.VERSION, media_verified=True, packages=packages,
                   catalog_sha256=supplier.CATALOG, desk_zip_sha256=DESK_ZIP, desk_sums_sha256=DESK_SUMS,
                   inventory_sha256={ed: digest(data(row)) for ed, row in inventories.items()},
                   orders_created=0, delivery_signature_checked=False, full_sbom=False,
                   license_review_complete=False, redistribution_approved=False, production_approved=False)
    return summary, inventories


def table(title, headings, rows):
    head = "".join('<th scope="col">' + escape(item) + "</th>" for item in headings)
    body = "".join("<tr>" + "".join("<td>" + escape(str(item)) + "</td>" for item in row)
                   + "</tr>" for row in rows)
    return (f"<details><summary>{escape(title)}</summary><table><thead><tr>{head}</tr></thead>"
            f"<tbody>{body}</tbody></table></details>")


def render(summary, inventories, links):
    common = inventories["standard"]
    vendor = common["vendor"]
    python = ""
    base = {r["name"] for r in common["python"]["requirements"] if r["applicable"]}
    for edition, title in EDITIONS.items():
        req = inventories[edition]["python"]
        rows = req["requirements"]
        python += table(f'{title} · CPython 3.12 적용 {req["applicable_count"]}개 / 전체 {len(rows)}개',
                        ("패키지", "버전", "적용 범위"),
                        ((r["name"], r["version"], "제외" if not r["applicable"] else "공통" if r["name"] in base else "연동판 전용") for r in rows))
    packages = common["web"]["packages"]
    web = table(f"웹 패키지 · 잠금 파일 {len(packages)}건", ("패키지", "버전", "선언", "구분"), (
        (r["path"].removeprefix("node_modules/"), r["version"], r["license_declaration"] or "미표기",
         " · ".join(key for key, flag in [("직접", r["direct"]), ("개발", r["dev"]),
                                           ("선택", r["optional"])] if flag) or "간접") for r in packages))
    items = common["lab"]["notices"]
    notices = table(f"실습 자료와 서버에 담긴 고지 {len(items)}건", ("수록 위치", "고지 제목"),
                    (("실습 HTML" if "#data" in n["source"] else "서버 wheel", n["title"]) for n in items))
    files = "".join(f"<dt>{escape(name)}</dt><dd><code>{pin}</code></dd>"
                    for name, pin in summary["packages"].items())
    guides = "".join(f'<a href="{escape(name)}">{escape(title)} ↗</a>' for name, title in links.items())
    css = _read(desk.ASSETS / "desk.css", 32 << 10).decode().replace("\r\n", "\n")
    css += _read(desk.ASSETS / "supplier.css", 8 << 10).decode().replace("\r\n", "\n")
    return _read(desk.ASSETS / "supplier.html", 16 << 10).decode().format(
        css=css, css_hash=b64encode(sha256(css.encode()).digest()).decode(),
        version=desk.VERSION, tool=desk.FOLDER, zip_pin=DESK_ZIP, sums_pin=DESK_SUMS,
        catalog=supplier.CATALOG, files=files, guides=guides, python=python, web=web, notices=notices,
        upstream=escape(vendor["upstream"]), original=escape(vendor["original"]),
        replacement=escape(vendor["replacement"])).encode()


def verify(media, *, index=None, edition=None):
    _require(index in (None, "create", "check") and (edition is None or not index and edition in EDITIONS), ERROR)
    summary, inventories = inspect(media)
    if edition:
        return inventories[edition]
    if index:
        links = seats(media)
        page = render(summary, inventories, links)
        path = media / INDEX
        if index == "create":
            _require(not os.path.lexists(path), "해당 버전의 화면이 이미 있습니다. --check-index를 사용하세요.")
            with TemporaryDirectory(dir=media, prefix=".ag-supplier-") as temp:
                stage = Path(temp) / INDEX
                _write(stage, page)
                _require(_read(stage, len(page)) == page, INDEX_ERROR)
                _publish(stage, path)
        _require(_read(path, len(page)) == page, INDEX_ERROR)
        summary.update(index_sha256=digest(page), seat_guides_checked=len(links), seat_binaries_checked=False)
    return summary


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--inventory", choices=EDITIONS)
    for action in ("create", "check"):
        mode.add_argument("--" + action + "-index", dest="index", action="store_const", const=action)
    args = cli.parse_args()
    os.umask(0o077)
    try:
        sys.stdout.buffer.write(data(verify(args.media, index=args.index, edition=args.inventory)))
    except (OSError, ValueError, KeyError, RuntimeError, BadZipFile) as error:
        cli.error(f"{error if type(error) is ValueError else ERROR} 발행을 중단했습니다.")
