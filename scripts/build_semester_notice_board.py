"""Build the R10.19 offline technical notice appendix without modifying the handoff or running the IDE."""
from __future__ import annotations

import argparse
from base64 import b64encode
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from export_semester_materials import _publish
from instructor_release_report import encode, require
from semester_delivery import regular
import semester_notice_declarations as declarations
import semester_notice_orogene as orogene
import semester_notice_paths as paths
import semester_notice_registry as registry
import semester_notice_variants as variants


RELEASE = "R10.19"
REVIEW = "Autograde-Class-Mac-Review-" + RELEASE
FOLDER = "Autograde-IDE-Notice-Notes-" + RELEASE
REVIEW_PIN = "ad83fa7ca7883e80a48ff3f533e643820b65e3710594baf143d14af52611f9e9"
IDE_PIN = "8b78a91cad94e66306e0d20e08d3149f80a28619cbd78747e71206deb46d289b"
SOURCES = {**registry.SOURCES, **orogene.SOURCES}
MIB = 1 << 20


def _fresh(path):
    require(path.is_absolute() and path.parent.resolve(strict=True) == path.parent
            and not os.path.lexists(path), "실제 경로에 새 폴더를 지정하세요.")


def _input(path, limit):
    with regular(path) as (stream, size):
        require(0 < size <= limit, "입력 파일의 크기를 확인하세요.")
        content = stream.read(size + 1)
        require(len(content) == size, "읽는 동안 입력 파일이 바뀌었습니다.")
        return content


def _save(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(content)


def fetch_sources(output):
    """Explicit opt-in network step. Fixed public URLs only. Never send file names or user data."""
    _fresh(output)
    with TemporaryDirectory(dir=output.parent, prefix=".public-notices-") as work:
        staged = Path(work) / "inputs"
        for name, url in SOURCES.items():
            data = subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "--silent", "--show-error",
                                   "--fail", "--connect-timeout", "10", "--max-time", "40",
                                   "--max-filesize", "2200000", url], check=True, timeout=50,
                                  stdout=subprocess.PIPE).stdout
            require(0 < len(data) <= 2200000, f"원본 크기 확인 실패 · {name}")
            _save(staged / name, data)
        _publish(staged, output)


def _review(archive):
    require(sha256(archive).hexdigest() == REVIEW_PIN, "R10.19 기관 검토 ZIP이 다릅니다.")
    contents = {}
    with ZipFile(BytesIO(archive)) as src:
        require(sum(m.file_size for m in src.infolist()) <= 96 * MIB, "검토 자료 크기가 다릅니다.")
        for entry in src.infolist():
            name = entry.filename.removeprefix(REVIEW + "/")
            require(name != entry.filename and name not in contents and re.fullmatch(r"[a-zA-Z0-9_+./-]+", name)
                    and not set(name.split("/")) & {"", ".", ".."}, "원본 검토 자료 경로가 다릅니다.")
            contents[name] = src.read(entry)
    return contents


def _order(items, wanted, group, prefix):
    indexed = {item["location"]: item for item in items}
    require(len(indexed) == len(items) == len(wanted) and indexed.keys() == set(wanted),
            "추가 검토에 누락되거나 중복된 항목이 있습니다.")
    return [dict(indexed[key], id=f"{prefix}{n:02d}", group=group) for n, key in enumerate(wanted, 1)]


def _references(rows, readers):
    extras = set()
    for row in rows:
        require(row["finding"] and row["action"] and row["evidence"], "검토 근거가 빠졌습니다.")
        for proof in row["evidence"]:
            name, source = proof["path"], proof["source"]
            require(source in readers and not set(name.split("/")) & {"", ".", ".."}
                    and name.startswith({"review": "notices/", "supplement": "evidence/", "ide": "Contents/"}[source])
                    and sha256(readers[source](name)).hexdigest() == proof["sha256"], "참조 근거가 일치하지 않습니다.")
            if source == "supplement":
                extras.add(name)
    return extras


def assess(report, read_ide, read_review, read_public):
    require(report["release"] == RELEASE and report["payload"]["ide_version"] == "0.5.37"
            and report["production_approved"] is False and report["license_review_complete"] is False,
            "검토 대상이 다릅니다.")
    extra = {}
    priority = declarations.assess(report, read_ide, read_review)
    priority += registry.assess(report, read_ide, read_review, read_public, extra)
    for item in variants.assess(report, read_ide, read_review):
        if item["location"] == variants.NODE + "package.json":
            item = orogene.enrich(item, read_ide, read_public, extra)
        priority.append(item)
    nested = paths.assess(report, read_ide, read_review)
    require((len(priority), len(nested), len(extra)) == (26, 10, 11), "추가 검토 자료의 수가 다릅니다.")
    rows = _order(priority, [r["location"] for r in report["rows"] if r["attention"]], "우선 검토", "P")
    rows += _order(nested, [name for name, _ in report["unassigned"]], "미연결 경로", "N")
    readers = dict(ide=read_ide, review=read_review, supplement=extra.__getitem__)
    require(_references(rows, readers) == extra.keys(), "추가 근거가 연결되지 않았습니다.")
    return dict(schema="autograde.ide-review-notes.v1", release=RELEASE, production_approved=False,
                license_review_complete=False, publisher_signed=False, ide_sha256=IDE_PIN,
                original_review_sha256=REVIEW_PIN, total=len(rows), priority=len(priority),
                unassigned=len(nested), categories=dict(Counter(r["category"] for r in rows)), rows=rows), extra


def render(data):
    template = (HERE / "semester_notice_board.html").read_text("utf-8")
    for tag in ("style", "script"):
        block, = re.findall(rf"<{tag}>(.*?)</{tag}>", template, re.S)
        template = template.replace("@" + tag.upper() + "@", b64encode(sha256(block.encode()).digest()).decode())
    obj = json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    require(template.count("@DATA@") == 1 and data["production_approved"] is False, "검토 화면을 확인하세요.")
    return template.replace("@DATA@", obj.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")).encode()


def _package(output, files):
    _fresh(output)
    names = sorted(files)
    sums = "".join(f"{sha256(files[k]).hexdigest()}  {k}\n" for k in names).encode()
    with TemporaryDirectory(dir=output.parent, prefix=".notice-board-") as work:
        staged = Path(work) / "staged"
        staged.mkdir(mode=0o700)
        packed = staged / (FOLDER + ".zip")
        with ZipFile(packed, "x", compression=ZIP_DEFLATED) as bundle:
            for name, data in [*((k, files[k]) for k in names), ("SHA256SUMS", sums)]:
                require(re.fullmatch(r"[a-zA-Z0-9_+./-]+", name) and not set(name.split("/")) & {"", ".", ".."},
                        "근거 파일 경로가 올바르지 않습니다.")
                _save(staged / FOLDER / name, data)
                info = ZipInfo(FOLDER + "/" + name, date_time=(2000, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100600 << 16
                bundle.writestr(info, data, compress_type=ZIP_DEFLATED)
        packed.chmod(0o600)
        digest = sha256(packed.read_bytes()).hexdigest()
        _publish(staged, output)
    return digest


def build(review, ide, cache, output):
    _fresh(output)
    require(not output.is_relative_to(cache), "검토 결과는 공개 자료 폴더 밖에 만드세요.")
    original = _review(_input(review, 8 * MIB))

    def public(name):
        require(name in SOURCES, "예상하지 않은 공개 파일입니다.")
        return _input(cache / name, 2200000)

    with regular(ide) as (stream, size):
        require(0 < size < 700 * MIB, "IDE 파일 크기를 확인하세요.")
        digest = sha256()
        for block in iter(lambda: stream.read(MIB), b""):
            digest.update(block)
        require(digest.hexdigest() == IDE_PIN, "R10.19 IDE 원본이 다릅니다.")
        stream.seek(0)
        with ZipFile(stream) as source:
            @lru_cache(maxsize=64)
            def ide_member(path):
                info = source.getinfo("Autograde IDE.app/" + path)
                require(info.file_size <= 16 * MIB and not info.is_dir(), "IDE 근거 파일을 확인하세요.")
                return source.read(info)

            data, extras = assess(json.loads(original["report.json"]), ide_member, original.__getitem__, public)
    files = {"review/" + name: raw for name, raw in original.items()}
    files.update(extras)
    files["notes.json"] = encode(data)
    files["REVIEW-NOTES.html"] = render(data)
    return dict(release=RELEASE, production_approved=False, checks=len(data["rows"]), categories=data["categories"],
                board_sha256=sha256(files["REVIEW-NOTES.html"]).hexdigest(), archive_sha256=_package(output, files))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path, help="공개 근거 폴더")
    parser.add_argument("--fetch-only", action="store_true", help="공개 근거만 새 폴더로 내려받고 종료")
    for option in ("ide", "review", "out"):
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args()
    try:
        if args.fetch_only:
            if args.ide or args.review or args.out:
                parser.error("공개 파일을 받을 때는 --cache와 --fetch-only만 지정하세요.")
            fetch_sources(args.cache.absolute())
            print(f"공개 자료 {len(SOURCES)}개 저장 · 검토본 생성 단계에서 원본 대조 필요")
        elif args.ide and args.review and args.out:
            print(json.dumps(build(args.review.absolute(), args.ide.absolute(), args.cache.absolute(), args.out.absolute()),
                             ensure_ascii=False, sort_keys=True))
        else:
            parser.error("오프라인 검사에는 --review, --ide, --cache, --out을 지정하세요.")
    except (OSError, BadZipFile, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"근거 자료 생성 보류 · {exc}\n")
