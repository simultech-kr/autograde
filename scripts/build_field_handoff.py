"""Rebuild the room-specific lab check from the reviewed institutional archive."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
import tempfile

if __package__:
    from . import build_portal_field as field, build_portal_station as station
    from .build_installation_review import _publish
    from .installation_review import kit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_portal_field as field
        import build_portal_station as station
        from build_installation_review import _publish
        from installation_review import kit
    finally:
        sys.path.pop(0)


RELEASE = "R10.46"
ARCHIVE = "198ab0589c2bfd43667c58a26913cb1152a579711158d77852f122acaa61a67f"
RUNNER = "af331ff28dd738705794dd4f621c1b0abc877d8771f07ffad9e54c7c5b587020"
LAB = ("Autograde-Python-Lab.zip", 6851871, kit.LAB_SHA256)
OUTPUT = f"Autograde-Field-{RELEASE}.zip"


def _lab(archive):
    data = kit._read(archive.absolute(), 16 << 20)
    if sha256(data).hexdigest() != ARCHIVE:
        raise ValueError("검토한 R10.46 기관 설치 원본을 지정하세요.")
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as package:
        entry = package.getmember("Autograde-Institution-Python/source/release/" + LAB[0])
        if not entry.isfile() or entry.size != LAB[1]:
            raise ValueError("학생용 실습 파일 구성을 확인하세요.")
        with package.extractfile(entry) as f:
            raw = f.read(LAB[1] + 1)
    field.delivery._pinned_entry("student", raw, RELEASE, LAB)
    return raw


def _once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("실습실 점검 화면 버전과 서식을 확인하세요.")
    return source.replace(old, new)


def _configure(page, controller):
    # Keep R10.39 byte-reproducible. Only specialize the envelope, not the
    # shared timing, exact field, failure, retry or conflict rules.
    network = controller["network"]
    network = _once(network, "const keys = ['schema',", "const keys = ['room', 'schema',")
    network = _once(network, "report.schema === 'autograde.station.v1'",
                    "report.schema === 'autograde.station.v2'")
    controller["network"] = _once(
        network, "report.portal_release === 'R10.34'", "report.portal_release === 'R10.46'")
    controller["network"] = _once(
        controller["network"], "const checks = report.checks;",
        "if (report.room !== room.id) throw new Error('wrong_room');\n      const checks = report.checks;")
    model = controller["model"]
    model = _once(model, "const legacy = state?.schema === 'autograde.field.v1';",
                  "const legacy = false;")
    controller["model"] = model.replace("autograde.field.v2", "autograde.field.v3")

    room = _once(controller["room"], "const r = state.room;", "const r = state.room;\n  prepareRequest(r);")
    room = _once(room, '"forget","import-network"', '"forget","import-network","request"')
    room = _once(room, '$("instructions").open = !report;',
                 '$("import-network").classList.toggle("primary", !!report);\n'
                 '  $("request").classList.toggle("primary", !report);')
    controller["room"] = _once(
        room, 'const problem = error.message === "clock"',
        'const problem = error.message === "wrong_room" ? "다른 회차의 결과입니다. 이 회차의 요청서로 다시 점검하세요." :\n'
        '      error.message === "clock"')
    controller["request"] = field._text(field.STATIC / "request.js")

    head, start, tail = page.partition('    <section id="network"')
    _, end, rest = tail.partition('    <section id="tasks"')
    if not start or not end:
        raise ValueError("전산 담당자 안내 영역을 확인하세요.")
    page = head + field._text(field.STATIC / "request.html") + end + rest
    return _once(page, "Autograde · R10.39", "Autograde · R10.46 · 내부 평가용")


def build(archive, *, output=None, check=None):
    if (output is None) == (check is None) or (output and output.name != OUTPUT):
        raise ValueError("새 ZIP 파일명은 " + OUTPUT + "입니다.")
    raw = _lab(archive)
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch).resolve() / "Autograde-Station.pyz"
        info = station.build(path, room=True)
        if info["runner_sha256"] != RUNNER:
            raise ValueError("학생 포털 실행기의 검토 버전을 확인하세요.")
        files = {
            path.name: kit._read(path, 256 << 10),
            LAB[0]: raw,
            "START.html": field._render(field._public_runtime(raw), customize=_configure),
        }
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name, data in sorted(files.items())).encode("ascii")
    payload = field.delivery._pack_preview(files)
    if check:
        if kit._read(check.absolute(), len(payload)) != payload:
            raise ValueError("다시 만든 실습실 점검 ZIP과 일치하지 않습니다.")
    else:
        _publish(output.absolute(), payload)
    return dict(name=OUTPUT, release=RELEASE, bytes=len(payload), sha256=sha256(payload).hexdigest(),
                station_sha256=info["sha256"], lab_sha256=LAB[2], production_approved=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="실습실 점검 화면과 전산 담당자용 도구를 함께 준비합니다.")
    cli.add_argument("--archive", type=Path, required=True)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--check", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(build(args.archive, output=args.output, check=args.check)))
    except (ValueError, OSError) as error:
        cli.error(str(error))
