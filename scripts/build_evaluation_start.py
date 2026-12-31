"""Build or verify the offline institutional trial home beside the selected release's kits."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import stat
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts.delivery_signature.verify import _regular, _require
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read

RELEASE = "R10.49.57"
OUTPUT = f"Autograde-Start-{RELEASE}.html"
TEMPLATE = HERE / "evaluation_start.html"
PINS = HERE / "evaluation57.sha256"
BOARD_PINS = HERE / "evaluation58.sha256"
REFRESH_PINS = HERE / "evaluation59.sha256"
FIELD_PINS = HERE / "evaluation60.sha256"
ROOM_PINS = HERE / "evaluation61.sha256"
SUPPORTED = (57, 58, 59, 60, 61)
KITS = tuple(f"Autograde-{part}-{RELEASE}" for part in (
    "Classroom", "Guide", "Intake", "Portal-Update", "Provenance", "Receipt",
    "Review", "Seats", "Server", "Sources", "Walkthrough",
))


def inventory(number):
    _require(type(number) is int and number in SUPPORTED, "지원하는 기관 평가판을 선택하세요.")
    version = f"R10.49.{number}"
    if number == 61:
        parts = ("CheckCopy", "Classroom", "Continuity", "Guide", "Portal-Update", "Receipt",
                 "Review", "Seats", "Server", "Sources", "Station")
        return version, tuple(f"Autograde-{part}-{version}" for part in parts), ROOM_PINS
    if number == 60:
        # The .60 classroom archives are built one at a time, on demand.
        # Their independent review is shipped instead of six duplicate archives.
        parts = ("Classroom-Review", "Guide", "Intake", "Portal-Update", "Provenance",
                 "Receipt", "Review", "Seats", "Server", "Sources")
        return version, tuple(f"Autograde-{part}-{version}" for part in parts), FIELD_PINS
    pins = {57: PINS, 58: BOARD_PINS, 59: REFRESH_PINS}
    return version, tuple(k.replace(RELEASE, version) for k in KITS), pins[number]


def render(number=57):
    version, _, _ = inventory(number)
    if number == 61:
        from scripts.classroom61.home import render as render_home
        return render_home()
    values = dict(RELEASE=version, PRIOR=f"R10.49.{number-1}", SIZE="2.2 MB", GRID="",
                  FACULTY="", STUDENT="", OPERATIONS="")
    if number >= 58:
        values.update(SIZE="3.2 MB" if number == 58 else "3.6 MB", GRID="#class article,")
        for key, label in (("faculty", "교수자 메뉴 비교"), ("student", "학생 메뉴 비교"), ("operations", "관리자 채점 현황")):
            values[key.upper()] = (f'<a class="more" href="Autograde-Walkthrough-{version}/operations.html'
                                   f'#{key}">{label}</a>')
    values.update(RESULT="START.html#result", RESULTLABEL="학생이 보는 결과")
    if number == 59:
        values.update(RESULT="operations.html#scores", RESULTLABEL="채점 중과 점수 공개 후")
    raw = _read(TEMPLATE, 64 << 10).decode()
    _require(raw.count("@@PANELS@@") == raw.count("@@STYLE@@") == 1, "시작 화면 틀을 확인하세요.")
    if number == 60:
        panels = "evaluation_field_panels.html"
        values = {key: values[key] for key in ("RELEASE", "PRIOR", "GRID")}
        values["GRID"] = ""
        style = _read(HERE / "evaluation_field.css", 8192).decode()
    else:
        panels = "evaluation_legacy_panels.html"
        style = ""
    raw = raw.replace("@@PANELS@@", _read(HERE / panels, 32 << 10).decode()).replace("@@STYLE@@", style)
    _require(set(re.findall(r"@@([A-Z]+)@@", raw)) == set(values), "시작 화면의 구성 항목을 확인하세요.")
    return re.sub(r"@@([A-Z]+)@@", lambda m: values[m[1]], raw).encode()


def kit_entries(directory):
    """Yield bounded file handles or directory markers, never following links."""
    total = count = 0

    def visit(folder, depth):
        nonlocal total, count
        _require(depth < 10 and stat.S_ISDIR(folder.lstat().st_mode), "잘못된 하위 폴더입니다.")
        for path in sorted(folder.iterdir()):
            count += 1
            _require(count <= 3000, "파일 개수를 확인하세요.")
            metadata = path.lstat()
            if path.name == ".DS_Store" and stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1:
                continue
            name = path.relative_to(directory)
            if stat.S_ISDIR(metadata.st_mode):
                yield name, None, 0
                yield from visit(path, depth + 1)
            else:
                with _regular(path) as (stream, size):
                    total += size
                    _require(size <= 200 << 20 and total <= 1100 << 20, "파일 크기를 확인하세요.")
                    yield name, stream, size

    yield from visit(directory, 0)


def kit_hash(directory):
    """Hash names and bytes, without extracting, opening links or running bundled code."""
    digest = sha256()
    for relative, stream, _ in kit_entries(directory):
        name = relative.as_posix().encode()
        digest.update(len(name).to_bytes(4, "big") + name)
        digest.update(b"D" if stream is None else b"F" + file_digest(stream, "sha256").digest())
    return digest.hexdigest()


class Targets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.addresses = set()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("href", "src"):
                _require(value, "빈 경로입니다.")
                self.addresses.add(value)
            if key == "id":
                _require(value and value not in self.ids, "중복된 위치입니다.")
                self.ids.add(value)


def check_targets(media, page, number=57):
    release, kits, _ = inventory(number)
    links = Targets()
    links.feed(page.decode())
    folders = set()
    for value in sorted(links.addresses):
        path, _, anchor = value.partition("#")
        if not path:
            _require(anchor in links.ids, "시작 화면의 이동 위치가 없습니다.")
            continue
        folder, _, leaf = path.partition("/")
        _require(folder in kits and re.fullmatch(r"[A-Za-z][A-Za-z0-9.-]*\.(?:html|png|zip)", leaf),
                 "평가판 폴더 안의 파일만 연결할 수 있습니다.")
        folders.add(folder)
        if number == 61 and leaf.endswith(".zip"):
            downloads = {
                f"Autograde-Classroom-{release}": f"Autograde-Classroom-{release}-standard-ubuntu-amd64.zip",
                f"Autograde-Portal-Update-{release}": f"Autograde-Portal-Update-{release}.zip",
                f"Autograde-CheckCopy-{release}": f"Autograde-CheckCopy-{release}.zip",
            }
            _require(downloads.get(folder) == leaf and not anchor, "연결된 배포 ZIP을 확인하세요.")
            with _regular(media / path) as (_, size):
                _require(0 < size <= 200 << 20, "배포 파일 크기를 확인하세요.")
            continue
        if number == 60 and folder == f"Autograde-Portal-Update-{release}":
            _require(leaf == folder + ".zip" and not anchor, "갱신 ZIP 경로를 확인하세요.")
            # The whole folder was hashed above. Never decode a download as HTML.
            with _regular(media / path) as (_, size):
                _require(0 < size <= 24 << 20, "갱신 ZIP 크기를 확인하세요.")
            continue
        raw = _read(media / path, 4 << 20)
        if anchor:
            dest = Targets()
            dest.feed(raw.decode())
            _require(anchor in dest.ids or "#" + anchor in dest.addresses, f"연결된 화면이 없습니다. {value}")
    indirect = {f"Autograde-Portal-Update-{release}"} if number < 60 else set()
    _require(folders == set(kits) - indirect, "역할별 안내 경로가 빠졌습니다.")
    return len(links.addresses)


def build(media, *, check, number=57):
    release, kits, pins = inventory(number)
    output = f"Autograde-Start-{release}.html"
    _require(media.is_absolute() and media.resolve(strict=True) == media, "원본 자료 폴더를 사용하세요.")
    rows = _read(pins, 4096).decode().splitlines()
    _require(len(rows) == len(kits), "평가판 검증 목록을 확인하세요.")
    for name, expected in zip(kits, rows, strict=True):
        try:
            _require(expected == f"{kit_hash(media / name)}  {name}", "목록 불일치")
        except (ValueError, OSError):
            raise ValueError(f"{name} 폴더의 원본 파일과 버전을 확인하세요.") from None
    raw = render(number)
    count = check_targets(media, raw, number)
    path = media / output
    if not check:
        _write(path, raw)
    _require(_read(path, 64 << 10) == raw, "시작 화면과 제작 원본이 다릅니다.")
    return dict(release=release, start=output, sha256=sha256(raw).hexdigest(), kits=len(kits),
                targets=count, signed=False, redistribution_approved=False, production_approved=False)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--release", type=int, choices=SUPPORTED, default=57)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.media, check=args.check, number=args.release), indent=2, sort_keys=True))
    except FileExistsError:
        parser.error("기존 시작 파일이 있습니다. --check로 확인하세요.")
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
