"""Build or reverify the Classroom technical review without executing installation files."""
import argparse
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_classroom55 as kits
from scripts.classroom55 import distribution_review as review
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read, _require

HERE = Path(__file__).resolve().parent / "classroom55"


def render(exports):
    css = _read(HERE / "distribution.css", 64 << 10).decode()
    js = _read(HERE / "distribution.js", 64 << 10).decode()
    html = _read(HERE / "distribution.html", 32 << 10).decode()
    # Strictly local, including when opened on a network-connected machine.
    digest = base64.b64encode(sha256(js.encode()).digest()).decode()
    # Chrome treats two file:// URLs as different origins. Supply the exact
    # JSON bytes in the page so Save can use a same-document Blob URL.
    payload = {k: v.decode("utf-8") for k, v in exports.items()}
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).replace("<", r"\u003c")
    scope = ""
    if "server_evidence" in json.loads(payload["review.json"]):
        scope = "원본에서 재조립한 설치판 6종의 지문과 서버 검토 항목 43건을 대조했습니다. "
    for key, value in (("STYLE", css), ("SCOPE", scope), ("SCRIPT_HASH", digest),
                       ("SCRIPT", js), ("DATA", data)):
        token = "@@" + key + "@@"
        _require(html.count(token) == 1, "검토 화면 템플릿을 확인하세요.")
        html = html.replace(token, value)
    return html.encode()


def artifacts(report, notices, schemas=None):
    files = {"review.json": review.encoded(report)}
    for cpu in ("amd64", "arm64"):
        bom = review.grader_bom(report, cpu)
        if schemas is not None:
            from scripts.check_mac_trial_sbom import validate_schema
            validate_schema(schemas, bom)
        files[f"grader-linux-{cpu}.cdx.json"] = review.encoded(bom)
    files["START.html"] = render(files)
    expected = {pin for g in report["graders"].values() for pin in g["notices"].values()}
    expected.update(n["sha256"] for v in report["supplement"]["vendors"] for n in v["notices"])
    _require(expected == notices.keys() and len(notices) == report["unique_texts"],
             "고지 원문이 누락됐거나 다른 자료가 포함됐습니다.")
    for pin, data in notices.items():
        _require(kits.digest(data) == pin, "고지 원문의 지문이 다릅니다.")
        files[f"notices/{pin}.txt"] = data
    files["SHA256SUMS"] = kits.sums(files)
    return files


def _folders(output, files):
    roots = {name for name in files if "/" not in name}
    children = {name.split("/")[1] for name in files if name.startswith("notices/")}
    return (receive._directory(output, roots | {"notices"}, subdir="notices"),
            receive._directory(output / "notices", children))


def verify(output, files):
    snapshot = _folders(output, files)
    for name, data in files.items():
        _require(_read(output / name, len(data)) == data, "검토 파일이 원본과 다릅니다. " + name)
    _require(_folders(output, files) == snapshot, "대조 중 검토 폴더가 변경되었습니다.")


def publish(media, output, files, number=59):
    source = review.DIRECTORY if number == 59 else "Autograde-Server-" + kits.selected(number).release.VERSION
    with receive.destination(output, media / source) as stage:
        (stage / "notices").mkdir(mode=0o700)
        for name, data in files.items():
            receive._write(stage / name, data)
        verify(stage, files)


def portable(output, files, *, check, number=59):
    """One internal handoff file. Verify the complete ZIP layout and all member bytes."""
    folder = "Autograde-Classroom-Review-" + kits.selected(number).release.VERSION
    members = {folder + "/" + name: data for name, data in files.items()}
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".ag-review-") as work:
            temp = Path(work) / "review.zip"
            kits.output_zip(temp, members)
            kits.review_zip(temp, members)
            receive._publish(temp, output)
    return kits.review_zip(output, members)


def build(media, supplement, output, *, check=False, schemas=None, number=59):
    media, supplement, output = map(_cli_path, (media, supplement, output))
    archive = output.suffix.lower() == ".zip"
    _require(output.parent.resolve(strict=True) == output.parent
             and (not output.is_relative_to(media) or output.parent == media)
             and (output.exists() if check else not os.path.lexists(output)),
             "원본 폴더 밖에서 새 경로를 사용하세요. 기존 결과를 검사할 때는 --check를 지정하세요.")
    report, texts = review.collect(media, supplement, number)
    files = artifacts(report, texts, _cli_path(schemas) if schemas else None)
    extra = {}
    if "server_evidence" in report:
        extra.update(installer_source="reconstructed", server_inventories=len(report["server_evidence"]["inventories"]))
    if archive:
        extra["archive"] = portable(output, files, check=check, number=number)
    elif check:
        verify(output, files)
    else:
        publish(media, output, files, number)
    return dict(release=report["release"], files=len(files), bytes=sum(map(len, files.values())),
                sha256=kits.digest(files["SHA256SUMS"]), installers=len(report["profiles"]),
                matched=True, mode="check" if check else "build", schema_checked=schemas is not None,
                server_items=len(report["server_review"]), notice_texts=report["unique_texts"],
                helper_files=len(report["helpers"]["seats"]["files"]),
                vendors=report["supplement"]["vendor_count"],
                architectures={cpu: dict(binary_packages=g["debian_package_count"],
                                         source_versions=g["source_count"], image_notices=g["notice_count"])
                               for cpu, g in report["graders"].items()}, **extra, **review.APPROVALS)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", type=int, choices=tuple(review.CATALOGS), default=59, dest="number")
    parser.add_argument("--media", required=True, type=Path, help="배포 자료 상위 폴더")
    parser.add_argument("--supplement", required=True, type=Path, help="Autograde-Pip-Vendor-Review.zip")
    parser.add_argument("--output", required=True, type=Path, help="원본 폴더 밖의 새 검토 폴더 또는 .zip 파일")
    parser.add_argument("--check", action="store_true", help="파일을 쓰지 않고 실물부터 다시 대조")
    parser.add_argument("--schemas", type=Path, help="고정된 CycloneDX 1.6 스키마 3개를 둔 폴더")
    args = parser.parse_args()
    if (not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or os.name != "posix" or os.getuid() == 0):
        parser.error("일반 사용자로 python3.12 -IB 명령을 사용하세요.")
    try:
        print(json.dumps(build(**vars(args)), ensure_ascii=False, sort_keys=True, indent=2))
    except (ValueError, OSError, ImportError, KeyError, TypeError, BadZipFile) as error:
        parser.exit(1, f"검토 자료 대조 중단 · {error}\n")


if __name__ == "__main__":
    main()
