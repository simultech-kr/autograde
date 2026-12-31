"""Rebuild the .62 replacement files offline, without reading a deployment or a student backup."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

if __package__:
    from scripts.delivery_signature.verify import _regular, _require
    from scripts.institution_receiving.receive import _directory, _publish, _write
    from scripts.portal_compact.reassemble import combine
else:
    from verifier import _regular, _require
    from receive import _directory, _publish, _write
    from reassemble import combine


def _path(path):
    _require(path.is_absolute() and ".." not in path.parts and path.parent.resolve(strict=True) == path.parent,
             "링크를 거치지 않는 절대 경로를 입력하세요.")


@contextmanager
def _original(path, pin, limit, label):
    _path(path)
    with _regular(path) as (stream, size):
        _require(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == pin,
                 f"{label}의 지문이 다릅니다. 원본 ZIP과 버전을 확인하세요.")
        stream.seek(0)
        with ZipFile(stream) as source:
            yield source


@contextmanager
def _previous(path, name, row):
    if path.name == name:
        with _original(path, row["input"], 160 << 20, ".61 내부 설치 파일") as inner:
            yield inner
        return
    with _original(path, row["outer_pin"], 160 << 20, ".61 서버 설치 파일") as outer:
        data = outer.read(name)
        _require(sha256(data).hexdigest() == row["input"], ".61 내부 ZIP 지문을 확인하세요.")
        with ZipFile(BytesIO(data)) as inner:
            yield inner


def _selected(name, index):
    for compact, row in index["kits"].items():
        if name in (compact, row["outer"]):
            return compact, row
    raise ValueError(".61 서버 ZIP 또는 그 안의 Autograde-Compact ZIP을 원래 이름으로 지정하세요.")


def verify(folder, index, expected=None):
    _path(folder)
    _require(folder.is_dir() and folder.resolve() == folder, "완성된 복구 파일 폴더를 지정하세요.")
    selected = set(index["kits"]).intersection(f.name for f in folder.iterdir())
    _require(len(selected) == 1 and (expected is None or selected == {expected}), "한 조합의 복구 파일만 확인하세요.")
    name = selected.pop()
    row = index["kits"][name]
    pins = {**index["tools"], name: row["output"]}
    before = _directory(folder, set(pins))
    for key, pin in pins.items():
        with _regular(folder / key) as (stream, size):
            limit = 160 << 20 if key == name else 1 << 20
            _require(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == pin,
                     f"{key} 원본 지문이 다릅니다.")
    _require(before == _directory(folder, set(pins)), "검사 중 복구 파일이 바뀌었습니다.")
    return dict(ok=True, installation_changed=False, production_approved=False, release=index["release"],
                edition=row["edition"], target=row["target"], files=pins)


def prepare(helper, previous, update, output, index):
    name, row = _selected(previous.name, index)
    _require(update.name == index["update"], "R10.49.62 갱신 ZIP의 원래 이름을 확인하세요.")
    _path(output)
    _require(not os.path.lexists(output), "기존 폴더에는 쓸 수 없습니다. 새 출력 경로를 지정하세요.")
    # Validate both files while open. Check them again before publishing the private directory.
    with TemporaryDirectory(dir=output.parent, prefix=".ag-replacement-") as tmp:
        stage = Path(tmp) / "ready"
        with _previous(previous, name, row) as inner, _original(
            update, index["update_pin"], 24 << 20, ".62 갱신 파일"
        ) as patch:
            combine(helper, inner, patch, name, row, stage)
            for tool in index["tools"]:
                _write(stage / tool, helper.read(tool))
            evidence = verify(stage, index, name)
        _publish(stage, output)
    return evidence


def main():
    parser = ArgumentParser(allow_abbrev=False, description="R10.49.62 교체 설치 파일 준비와 검사")
    for key in ("previous", "update", "output", "verify"):
        parser.add_argument("--" + key, type=Path, action="append")
    opts = parser.parse_args()
    if not (__debug__ and os.name == "posix" and sys.platform in ("linux", "darwin")
            and os.geteuid() == os.getuid() != 0 and sys.flags.isolated and sys.flags.no_site
            and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        parser.error("Ubuntu 또는 Mac에서 일반 계정으로 python3.12 -ISB를 사용하세요.")
    flags = [len(entry or ()) for entry in vars(opts).values()]
    if flags not in ([1, 1, 1, 0], [0, 0, 0, 1]):
        parser.error("--previous, --update, --output을 한 번씩 입력하거나 --verify만 사용하세요.")
    os.umask(0o077)
    try:
        with ZipFile(sys.argv[0]) as helper:
            index = json.loads(helper.read("index.json"))
            if opts.verify:
                result = verify(opts.verify[0], index)
            else:
                result = prepare(helper, opts.previous[0], opts.update[0], opts.output[0], index)
        print(json.dumps(result, sort_keys=True))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (KeyError, OSError, RuntimeError, BadZipFile):
        print("ZIP 원본과 도구의 지문, 로컬 디스크 남은 공간과 쓰기 권한을 확인하세요.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
