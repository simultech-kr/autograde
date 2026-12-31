"""Assemble the R10.49.38 Ubuntu handoff. The same ZIP runs directly or after extraction."""
import argparse
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from typing import NamedTuple
from zipfile import ZipFile, BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_ubuntu_field_4927 as field, build_ubuntu_room as base, field_briefing
from scripts import publication_field_runner, ubuntu_arm_field, ubuntu_room as room
from scripts.classroom_publication_policy import PUBLICATION
from scripts.publication_field_runner import RUNNER

VERSION = "R10.49.38"
NAME = f"Autograde-Ubuntu-Field-{VERSION}"
HERE = Path(__file__).resolve().parent
KITS = {
    "arm64": "8b24860db9967d23dad03c62da489328ef405e819827f016ba02ab22505ef773",
    "amd64": "2872455decc46ecef52873b2f2f93d613793bc920d2c6ddf420fc2f03a6613c1",
}
TEMPLATE = "be501a7bbb86735407a17a6d86371146f38c56266a069d3b87d5e2e1f4c3245e"
PRIOR = "11e0d91eb7b3262b5ceafba4ebf3411ed7bdde9939eaa3dbe11d5ee5dbd7a359"
MEASUREMENTS = {
    "standard-ubuntu-4.json": "06ad178dbfc9c83f4c58e33a604a885ea68bdafe8a05ccb81c17bb8f18f39abe",
    "google-ubuntu-4.json": "0a433770af484531e84ab48b8e9f223cebe7e200fef31ee200fb2dc6f3e0097d",
    "standard-ubuntu-8.json": "1db56fad8233085c8dac99ef4e6d32c1ef74b1caba8e0b2b38a1ce426cb54eee",
    "google-ubuntu-8.json": "1772f28fe50be126626467b10590e6d808063a549e4978d12274eb5311a68b86",
}


class FieldRelease(NamedTuple):
    """All release-dependent data for offline media. No host-side pin overrides."""
    target: int
    kits: dict[str, str]
    prior: str
    prior_name: str
    prior_kits: dict[str, str]

    @property
    def version(self):
        return f"R10.49.{self.target}"

    @property
    def name(self):
        return f"Autograde-Ubuntu-Field-{self.version}"

    def guide(self, part):
        raw = (HERE / f"ubuntu_publication_{part}.md").read_text(encoding="utf-8")
        if self.target != 38:
            raw = raw.replace(VERSION, self.version).replace("field-38", f"field-{self.target}")
            raw = raw.replace("autograde-test-38-", f"autograde-test-{self.target}-")
            if part != "room":
                for edition, pin in PUBLICATION.items():
                    if raw.count(pin) != 1:
                        raise ValueError("서버별 설치 안내의 기준값을 확인하세요.")
                    raw = raw.replace(pin, field.RELEASES[self.target][edition])
        return raw.encode()

    def operator_source(self, source):
        return source


PUBLISHED = FieldRelease(38, KITS, PRIOR, base.NAME, room.KITS)


def load_records():
    location = HERE / "distribution_inputs/classroom-4938"
    records = []
    for name, digest in MEASUREMENTS.items():
        record = json.loads(room.checked(location / name, digest, 65536))
        edition, machine, workers = field_briefing.identity(record, target=38)
        if machine != "aarch64" or name != f"{edition}-ubuntu-{workers}.json":
            raise ValueError("측정 파일명과 시험 장비를 확인하세요.")
        records.append(record)
    return records


def command(*, direct, release=PUBLISHED):
    """Share the exact host checks, CLI, and temporary-directory lifecycle in both entry points."""
    original = room.checked(Path(room.__file__), TEMPLATE, 65536).decode()
    program = original.replace(room.VERSION, release.version)
    program = program.replace("autograde-test-31-", f"autograde-test-{release.target}-")
    program = program.replace("Google 선택판", "Google 연동판")
    for cpu, pin in release.kits.items():
        program = program.replace(room.KITS[cpu], pin)
    if direct:
        read_member = (HERE / "ubuntu_publication_archive.py").read_text(encoding="utf-8")
        head = program[:program.index("def checked(")]
        program = head + read_member + "\n\n\n" + program[program.index("def stage("):]
        program = program.replace("return execute(Path(__file__).resolve(strict=True).parent, args)",
                                  "from zipfile import Path as ArchivePath\n"
                                  "        with ZipFile(sys.argv[0]) as archive:\n"
                                  f'            return execute(ArchivePath(archive, "{release.name}/"), args)')
        program = program.replace("check-lab.py", release.name + ".zip")
    compile(program, "__main__.py" if direct else "check-lab.py", "exec")
    return program.encode()


def operator_page(*, direct_hash=None, release=PUBLISHED):
    source = (HERE / "ubuntu_room_start.html").read_text(encoding="utf-8")
    source = source.replace(room.VERSION, release.version).replace("Google 선택판", "Google 연동판")
    if direct_hash:
        if not re.fullmatch("[0-9a-f]{64}", direct_hash):
            raise ValueError("통합 ZIP의 기준값을 확인하세요.")
        intro = source.index('<p class="before">')
        end = source.index("</p>", intro) + 4
        source = (source[:intro] + '<p class="before">별도 시험 장비에서 <b>' + release.name +
                  '.zip</b>을 받은 폴더의 터미널을 여세요. 압축을 풀 필요가 없습니다.<br>'
                  '기관에서 별도로 받은 SHA-256과 아래 기준값을 대조하세요. 복사한 명령은 ZIP이 일치할 때만 실행됩니다.'
                  '<br><code class="digest">' + direct_hash + '</code></p>' + source[end:])
        source = source.replace('</style>', '.before code.digest{white-space:normal;overflow-wrap:anywhere}</style>')
        source = source.replace("check-lab.py", release.name + ".zip")
        check = "echo '" + direct_hash + " *" + release.name + ".zip' | sha256sum -c - && "
        source = source.replace("const base = 'python3.12", 'const base = "' + check + '" + \'python3.12')
        source = source.replace("'sha256sum -c SHA256SUMS && ' + base", "base")
        source = source.replace("white-space:nowrap", "white-space:normal;overflow-wrap:anywhere")
        if check not in source:
            raise ValueError("명령에 파일 확인 단계를 적용하지 못했습니다.")
    return base.render_page(release.operator_source(source))


def measurement_page(records):
    if len(records) != 4 or {field_briefing.identity(item, target=38) for item in records} != {
        (edition, "aarch64", workers) for edition in PUBLICATION for workers in (4, 8)
    }:
        raise ValueError("표준판과 Google 연동판의 Ubuntu ARM64 결과 4개를 확인하세요.")
    page = field_briefing.render(records, target=38, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES)
    marker = b'<p class="meta" id="meta"></p>'
    if page.count(marker) != 1:
        raise ValueError("측정 환경을 표시할 위치를 확인하세요.")
    return page.replace(marker, marker + (
        '<p>개발팀 측정 · Ubuntu 24.04 ARM64 가상 머신 · 8 vCPU · 8 GiB · 모의 학생 20명</p>'
        '<p>시험용 서버 안에서 점수 조회에 성공할 때까지 걸린 시간입니다. '
        '실제 교내망 지연과 브라우저 화면 표시 시간은 포함되지 않습니다.</p>').encode())


def members(kits, offline, report, *, release=PUBLISHED):
    yield "__main__.py", command(direct=True, release=release)
    sums = []

    def emit(name, data):
        sums.append(f"{sha256(data).hexdigest()}  {name}\n")
        return f"{release.name}/{name}", data

    yield emit("check-lab.py", command(direct=False, release=release))
    yield emit("README.md", release.guide("room"))
    yield emit("START.html", operator_page(release=release))
    yield emit("RESULTS.html", report)
    for cpu, pin in release.kits.items():
        data = room.checked(kits / (cpu + ".zip"), pin, 72 << 20)
        yield emit(f"{cpu}/{release.name}-{cpu}.zip", data)
        with ZipFile(BytesIO(data)) as archive:
            servers = field.RELEASES[release.target]
            expected_files = {"QA3.pyz": field.runner_hash(release.target),
                              **{f"server/{k}.tar.gz": v for k, v in servers.items()}}
            for name, expected in expected_files.items():
                if sha256(archive.read(name)).hexdigest() != expected:
                    raise ValueError(f"{cpu} 수업 점검기 또는 서버 원본을 확인하세요.")
            for name in ("START.html", "README.md"):
                yield emit(f"{cpu}/{name}", archive.read(name))
        for edition, expected in room.BUNDLES[cpu].items():
            item = f"{edition}/ubuntu-{cpu}.zip"
            yield emit("offline/" + item, room.checked(offline / item, expected, 120 << 20))
    yield f"{release.name}/SHA256SUMS", "".join(sorted(sums)).encode()


def build(kits, offline, output, *, check=False):
    report = measurement_page(load_records())
    return base.publish(output, lambda: members(kits, offline, report), check=check)


def reuse_media(source, server, stage, *, release=PUBLISHED):
    """Reuse only the native graders and locked wheel/npm caches. Never take the old application."""
    runner = stage / "QA38.pyz"
    make_runner = {49: publication_field_runner.lab_program, 50: publication_field_runner.ux_program}
    runner.write_bytes(make_runner.get(release.target, publication_field_runner.program)())
    kits = stage / "kits"
    offline = stage / "offline"
    kits.mkdir()
    with source.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != release.prior:
            raise ValueError(f"의존성 원본은 검증한 {release.prior_name} 통합 ZIP을 사용하세요.")
        stream.seek(0)
        with ZipFile(stream) as previous:
            for cpu, expected in release.kits.items():
                original = previous.read(f"{release.prior_name}/{cpu}/{release.prior_name}-{cpu}.zip")
                if sha256(original).hexdigest() != release.prior_kits[cpu]:
                    raise ValueError("원본 채점기 묶음을 확인하세요.")
                grader = stage / f"{cpu}.pyz"
                with ZipFile(BytesIO(original)) as parts:
                    grader.write_bytes(parts.read("grader.pyz"))
                guide = stage / f"{cpu}.md"
                guide.write_bytes(release.guide(cpu))
                built = field.archive(server, runner, grader, guide, target=release.target, arch=cpu)
                if sha256(built).hexdigest() != expected:
                    raise ValueError(f"재생성한 {cpu} 시험 도구가 검토본과 다릅니다.")
                (kits / f"{cpu}.zip").write_bytes(built)
                for edition, pin in room.BUNDLES[cpu].items():
                    file = f"{edition}/ubuntu-{cpu}.zip"
                    raw = previous.read(f"{release.prior_name}/offline/{file}")
                    if sha256(raw).hexdigest() != pin:
                        raise ValueError("운영체제와 서버 판에 맞는 의존성을 확인하세요.")
                    (offline / edition).mkdir(parents=True, exist_ok=True)
                    (offline / file).write_bytes(raw)
    return kits, offline


def handoff(source, server, output, *, release=PUBLISHED, report=None):
    """Publish the original ZIP alongside a one-command, checksum-first instruction page."""
    output = output.absolute()
    if os.path.lexists(output) or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("실제 경로에 아직 없는 배포 폴더를 지정하세요.")
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        kits, offline = reuse_media(source, server, stage, release=release)
        dest = stage / "delivery"
        dest.mkdir()
        archive = dest / (release.name + ".zip")
        if report is None:
            if release != PUBLISHED:
                raise ValueError("시험판에 맞는 측정 기록이 필요합니다.")
            report = measurement_page(load_records())
        digest = base.publish(archive, lambda: members(kits, offline, report, release=release))
        with ZipFile(archive) as media:
            for file in ("README.md", "RESULTS.html", "arm64/START.html", "arm64/README.md",
                         "amd64/START.html", "amd64/README.md"):
                local = dest / file
                local.parent.mkdir(exist_ok=True)
                local.write_bytes(media.read(f"{release.name}/{file}"))
        (dest / "START.html").write_bytes(operator_page(direct_hash=digest, release=release))
        (dest / (archive.name + ".sha256")).write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        if os.path.lexists(output):
            raise FileExistsError("이미 생성된 배포 폴더입니다.")
        dest.rename(output)
    return digest


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("source", "server", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    try:
        args = parser.parse_args()
        print(handoff(**vars(args)), NAME + ".zip")
    except (ValueError, OSError, KeyError, BadZipFile) as e:
        parser.exit(1, f"통합판 확인 중단 · {e}\n")
