"""Package the two Ubuntu CPU kits into one offline, read-only classroom handoff."""
import argparse
from base64 import b64encode
from hashlib import sha256, file_digest
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import field_briefing, ubuntu_arm_field, ubuntu_room as room

NAME = "Autograde-Ubuntu-Field-" + room.VERSION
HERE = Path(__file__).resolve().parent
MEASUREMENTS = {
    ("standard", 4): "c0059b1f8e0d33d4e6ab7e84d6e9dd3531c62a0a447be0fbaa5275f013e3c746",
    ("standard", 8): "512d87801100a61f02e912465953b05d948bbd8798feafa33f2aa75d889a96b7",
    ("google", 4): "a6978dec1c6550f553ac69288c004719cbe5f2e9f42e4e0bcc8bf1c57628d1fa",
    ("google", 8): "bab1dafd125c5e2e72cbe89a2668db749658c1bf9148fbf82e9ad42094f7499a",
}


def operator_page():
    page = (HERE / "ubuntu_room_start.html").read_text(encoding="utf-8")
    return render_page(page)


def render_page(page):
    style = (HERE / "field_briefing.css").read_text(encoding="utf-8")
    page = page.replace("@@style@@", style)
    rules = ["default-src 'none'", "base-uri 'none'", "form-action 'none'"]
    for tag in ("style", "script"):
        if page.count(f"<{tag}>") != 1 or page.count(f"</{tag}>") != 1:
            raise ValueError("통합판의 시작 화면 구성을 확인하세요.")
        source = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
        digest = b64encode(sha256(source.encode()).digest()).decode()
        rules.append(f"{tag}-src 'sha256-{digest}'")
    if page.count("@@policy@@") != 1:
        raise ValueError("시작 화면에 콘텐츠 보안 정책을 지정하세요.")
    csp = '<meta http-equiv="Content-Security-Policy" content="' + "; ".join(rules) + '">'
    return page.replace("@@policy@@", csp).encode()


def measurement_page():
    records = []
    for (edition, workers), pin in MEASUREMENTS.items():
        path = HERE / "distribution_inputs/classroom-4931" / f"{edition}-ubuntu-{workers}.json"
        record = json.loads(room.checked(path, pin, 65536))
        if field_briefing.identity(record, target=31) != (edition, "aarch64", workers):
            raise ValueError("측정 기록과 Ubuntu 시험 조건을 확인하세요.")
        records.append(record)
    page = field_briefing.render(records, target=31, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES)
    details = b'<p class="meta" id="meta"></p>'
    table = b'<tbody id="alternatives"></tbody></table>'
    if page.count(details) != 1 or page.count(table) != 1:
        raise ValueError("결과 화면에 가상 머신 시험 조건을 표시하세요.")
    label = '<p>개발팀 측정 · Ubuntu 24.04 ARM64 가상 머신 · 8 vCPU · 메모리 8 GiB</p>'
    note = '<p>시험 시점에 호스트에서 실행한 다른 작업도 대기 시간에 영향을 줄 수 있습니다.</p>'
    return page.replace(details, details + label.encode()).replace(table, table + note.encode())


def entries(kits, offline):
    yield "README.md", Path(room.__file__).with_suffix(".md").read_bytes()
    yield "check-lab.py", Path(room.__file__).read_bytes()
    yield "START.html", operator_page()
    yield "RESULTS.html", measurement_page()
    for cpu, pin in room.KITS.items():
        label = f"{NAME}-{cpu}.zip"
        raw = room.checked(kits / cpu / label, pin, 72 << 20)
        yield f"{cpu}/{label}", raw
        with ZipFile(BytesIO(raw)) as z:
            for guide in ("START.html", "README.md"):
                yield f"{cpu}/{guide}", z.read(guide)
        for edition, digest in room.BUNDLES[cpu].items():
            bundle = f"ubuntu-{cpu}.zip"
            yield f"offline/{edition}/{bundle}", room.checked(offline / edition / bundle, digest, 120 << 20)


def contents(kits, offline):
    sums = []
    for name, data in entries(kits, offline):
        sums.append(f"{sha256(data).hexdigest()}  {name}\n")
        yield name, data
    yield "SHA256SUMS", "".join(sorted(sums)).encode()


def verify(path, kits, offline):
    verify_members(path, lambda: named_members(kits, offline))


def named_members(kits, offline):
    for name, data in contents(kits, offline):
        yield f"{NAME}/{name}", data


def verify_members(path, members):
    with ZipFile(path) as z:
        names = []
        for key, expected in members():
            info = z.getinfo(key)
            if info.file_size != len(expected) or info.external_attr != 0o100600 << 16 or z.read(key) != expected:
                raise ValueError("배포 ZIP의 파일이 원본과 다릅니다. " + key)
            names.append(key)
        if z.namelist() != names:
            raise ValueError("배포 ZIP의 전체 목록을 확인하세요.")


def build(kits, offline, output, *, check=False):
    return publish(output, lambda: named_members(kits, offline), check=check)


def publish(output, members, *, check=False):
    target = output.absolute()
    if target.suffix != ".zip" or target.is_symlink() or target.parent.resolve(strict=True) != target.parent:
        raise ValueError("실제 경로를 사용해 ZIP을 지정하세요.")
    if check:
        verify_members(target, members)
    else:
        if os.path.lexists(target):
            raise FileExistsError("기존 배포본을 보존하고 새 ZIP 경로를 지정하세요.")
        with TemporaryDirectory(dir=target.parent) as tmp:
            archive = Path(tmp) / "delivery.zip"
            with ZipFile(archive, "x") as z:
                for name, data in members():
                    info = ZipInfo(name)
                    info.create_system = 3
                    info.external_attr = 0o100600 << 16
                    z.writestr(info, data)
            archive.chmod(0o600)
            verify_members(archive, members)
            os.link(archive, target)
    with target.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--kits", required=True, type=Path, help="Parent of amd64/ and arm64/")
    parser.add_argument("--offline", required=True, type=Path, help="Parent of standard/ and google/")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    try:
        print(build(**vars(parser.parse_args())))
    except (OSError, BadZipFile, ValueError, KeyError) as exc:
        parser.exit(1, f"묶음 확인 중단 · {exc}\n")
