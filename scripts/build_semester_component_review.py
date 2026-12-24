"""Create the offline notice sidecar for the independently verified R10.23 Mac trial."""
from __future__ import annotations

import argparse
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from instructor_release_payload import _verified_source


NAME = "Autograde-Class-Notices-R10.23"
REVIEW = "Autograde-Class-Mac-Review-R10.20/"
REVIEW_SIZE = 4_292_367
REVIEW_PIN = "ba2369d71dd6450eedfd9f572f1864929a89e1a2799d7f62285f2fa7c1e8f213"
REPORT_SIZE = 1_021_491
REPORT_PIN = "b6d9496aa836b7c06c2a9032a3f8d310825633f967f53101d84e596e1fec4afb"
APP_PIN = "0fb08d978218e0131dad85e1980b340b5fcfe02b069374d506f902d15ec86cef"
REPORT_NAME = "component-continuity.json"
HTML = HERE / "semester_component_review.html"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _validate(report):
    require(report["schema"] == "autograde.mac.component-continuity.v1" and report["release"] == "R10.23"
            and report["baseline"]["review_sha256"] == REVIEW_PIN and report["baseline"]["notice_root"] == REVIEW
            and report["application"]["sha256"] == APP_PIN
            and all(report[key] is False for key in
                    ("production_approved", "license_review_complete", "publisher_signed", "notarized")),
            "검토 대상과 승인 상태를 확인하세요.")
    rows = report["components"]
    require(len(rows) == 1423 and sum(bool(row["attention"]) for row in rows) == 26
            and sum(row["status"] == "자체 제품" for row in rows) == 5 and len(report["unassigned"]) == 10,
            "검토 행의 범위가 다릅니다.")
    cited = {path for row in rows for _, path in row["links"]} | {path for _, path in report["unassigned"]}
    require(len(cited) == 682 and cited == report["notices"].keys()
            and len({p.casefold() for p in cited}) == len(cited)
            and all(re.fullmatch(r"notices/(?:[A-Za-z0-9_+.-]+/)*[A-Za-z0-9_+.-]+\.txt", path)
                    and not {".", ".."}.intersection(path.split("/")) for path in cited),
            "검토한 고지 원문만 포함할 수 있습니다.")


def _entries(source, checks):
    # Source archive has been independently authenticated. Never copy its
    # directory entries, permissions, HTML, unassigned payloads or binaries.
    with ZipFile(source) as archive:
        counts = Counter(archive.namelist())
        for name, digest in sorted(checks.items()):
            original = REVIEW + name
            require(counts[original] == 1, "고지 원문 누락 또는 중복")
            raw = archive.read(original)
            require(sha256(raw).hexdigest() == digest and raw.decode("utf-8").strip() and b"\0" not in raw,
                    "고지 원문의 내용이 다릅니다.")
            yield name, raw


def _card(row):
    unassigned = row["group"] == "미연결"
    priority, own = bool(row["attention"]), row["status"] == "자체 제품"
    categories = ["unassigned" if unassigned else "all"]
    if priority:
        categories.append("priority")
    if own:
        categories.append("own")
    badges = "".join(f'<span class="tag">{escape(t)}</span>' for t in row["attention"])
    group = escape(row["group"])
    name = escape(row["name"])
    links = "".join(
        f'<li><a href="{escape(path)}" target="_blank" rel="noopener noreferrer" '
        f'aria-label="{name} · {escape(label)} 원문 새 탭에서 열기">{escape(label)} ↗</a></li>'
        for label, path in row["links"])
    files = f'<ul>{links}</ul>' if links else '<p>자체 제품으로 분류했습니다. 이용 조건을 담당자와 확인하세요.</p>'
    note = f'<p>{escape(row["note"])}</p>' if row["note"] else ""
    label = escape(row["label"] or "별도 확인")
    version = escape(row["version"])
    return (f'<details data-scope="{" ".join(categories)}" data-group="{group}">'
            f'<summary><span><strong>{name}</strong> {version}<small>{group}</small></span>'
            f'<span>{label}<small>{escape(row["status"])}</small></span><span>{badges}</span></summary>'
            f'<div class="detail"><code dir="ltr">{escape(row["location"])}</code>{note}{files}</div></details>')


def render(report):
    rows = sorted(report["components"], key=lambda item: (not item["attention"], item["name"].casefold()))
    standalone = [dict(group="미연결", attention=[], status="연결 확인", name=path.rsplit("/", 1)[-1],
                       location=path, links=[("고지 원문", key)], note="", version="", label="")
                  for path, key in report["unassigned"]]
    groups = Counter(r["group"] for r in rows)
    options = "".join(f'<option value="{escape(k)}">{escape(k)} ({count:,})</option>'
                      for k, count in sorted(groups.items()))
    page = HTML.read_text(encoding="utf-8")
    for tag in ("style", "script"):
        section, = re.findall(fr"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(section.encode()).digest()).decode()
        page = page.replace(f"@{tag}@", digest)
    return (page.replace("@APP_PIN@", APP_PIN).replace("@GROUPS@", options)
            .replace("@ROWS@", "".join(_card(r) for r in rows + standalone)).encode())


def _put(bundle, path, data):
    entry = ZipInfo(f"{NAME}/{path}", (2000, 1, 1, 0, 0, 0))
    entry.create_system = 3
    entry.external_attr = (stat.S_IFREG | 0o600) << 16
    bundle.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def build(baseline_review, report, output):
    output = Path(output).absolute()
    require(output.name == NAME + ".zip" and not os.path.lexists(output)
            and output.parent.resolve(strict=True) == output.parent, f"비어 있는 새 경로에 {NAME}.zip을 지정하세요.")
    with _verified_source(report, REPORT_SIZE, REPORT_PIN, "구성요소 대조 결과") as stream:
        data = stream.read()
    verified = json.loads(data)
    _validate(verified)
    with TemporaryDirectory(dir=output.parent) as private:
        staged = Path(private) / "notices.zip"
        checks = {}

        def add(archive, path, content):
            _put(archive, path, content)
            checks[path] = sha256(content).hexdigest()

        with (_verified_source(baseline_review, REVIEW_SIZE, REVIEW_PIN, "이전 기관 검토 ZIP") as raw,
              ZipFile(staged, "x") as archive):
            add(archive, "START.html", render(verified))
            add(archive, REPORT_NAME, data)
            for path, content in _entries(raw, verified["notices"]):
                add(archive, path, content)
            _put(archive, "SHA256SUMS", "".join(f"{pin}  {name}\n" for name, pin in sorted(checks.items())).encode())
        staged.chmod(0o600)
        result = dict(sha256=sha256(staged.read_bytes()).hexdigest(), size=staged.stat().st_size,
                      notices=len(verified["notices"]), files=len(checks) + 1, production_approved=False)
        os.link(staged, output)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("baseline-review", "report", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.baseline_review, args.report, args.output)))
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))
