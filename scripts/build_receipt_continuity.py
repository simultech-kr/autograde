"""Assemble the .62 final-backup and copy checks without changing the issued installers."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_compact_portal import sums
from scripts.build_python_acceptance import _archive
from scripts.institution_receiving import receive
from scripts.portal_update import receipt_install as release
from scripts.qa_files import _cli_path, _read, _require

TOOL = "Autograde-Continuity.pyz"
COPY = "Autograde-CheckCopy.pyz"
NAME = f"Autograde-Continuity-{release.VERSION}.zip"
REPLACEMENT = f"Autograde-Replacement-{release.VERSION}"
PROGRAM = "Autograde-Replacement.pyz"
OPERATOR = "Autograde-Operate.pyz"
# These four files match the issued .61 Continuity and CheckCopy programs.
# Keep all their safeguards. Only the descriptive module headings change.
SOURCES = {
    "continuity": "a54ca57f19379ab87dca282c93f0f80443a0c130d47d94520d8f1d45ff0d6091",
    "frozen_source": "5f0e63248f02b91f525a1c27bec66fe06d80fbb391e3a516cc9834e2a774ea20",
    "continuity_cli": "c3439660822726e9fe31bed04f20ad5d2a83929c985a071f585b35f32950c570",
    "copy_check": "7f317eb3720e9d970a50849c7c1affec732788c0d03d90704e4c2313163d9cf8",
}


def _pin(data, expected):
    _require(sha256(data).hexdigest() == expected, "교체 설치 원본과 최종 백업 도구의 지문을 확인하세요.")
    return data


def _operator(media, spec=release):
    name = f"Autograde-Replacement-{spec.VERSION}"
    folder = _cli_path(media) / name
    outer = _pin(_read(folder / (name + ".zip"), 8 << 20), spec.REPLACEMENT_ZIP_PIN)
    with ZipFile(BytesIO(outer)) as z:
        helper = _pin(z.read(PROGRAM), spec.REPLACEMENT_PIN)
    if os.path.lexists(folder / PROGRAM):
        _require(_read(folder / PROGRAM, 8 << 20) == helper, "압축을 푼 교체 도구와 원본 ZIP이 다릅니다.")
    with ZipFile(BytesIO(helper)) as z:
        operator = _pin(z.read(OPERATOR), spec.OPERATIONS_PIN)
    with ZipFile(BytesIO(operator)) as z:
        parts = {name: z.read(name) for name in z.namelist() if name != "__main__.py"}
    _pin(parts["archives.sha256"], spec.SUMS_PIN)
    return parts


def _module(name, spec=release):
    path = ROOT / f"scripts/portal_setup/{name}.py"
    data = _pin(_read(path, 64 << 10), SOURCES[name])
    head, end, body = data[3:].partition(b'"""')
    _require(data.startswith(b'"""') and end and head.count(b".61 ") == 1, "도구 설명의 판을 확인하세요.")
    suffix = spec.VERSION.removeprefix("R10.49").encode("ascii")
    _require(suffix in (b".62", b".63"), "지원하는 교체용 설치판을 확인하세요.")
    code = b'"""' + head.replace(b".61 ", suffix + b" ") + end + body
    compile(code, path.name, "exec", dont_inherit=True)
    return code


def tools(media, spec=release):
    """Return only the two zipapps for independent testing before assembling the handoff."""
    parts = _operator(media, spec)
    for name in ("continuity", "frozen_source"):
        parts[f"scripts/portal_setup/{name}.py"] = _module(name, spec)
    return {TOOL: _archive({**parts, "__main__.py": _module("continuity_cli", spec)}),
            COPY: _archive({**parts, "__main__.py": _module("copy_check", spec)})}


def contents(media):
    files = tools(media)
    files["README.md"] = _read(ROOT / "docs/operations/final-backup-62.md", 64 << 10)
    files["CHECKLIST.html"] = _read(ROOT / "scripts/receipt_source/final-review.html", 64 << 10)
    files["SHA256SUMS"] = sums({name: sha256(data).hexdigest() for name, data in files.items()})
    files[NAME] = _archive(files)
    return files


def _check(folder, files):
    before = receive._directory(folder, set(files))
    for name, data in files.items():
        _require(_read(folder / name, len(data)) == data, "최종 백업 실행 파일이나 안내서가 다릅니다.")
    _require(receive._directory(folder, set(files)) == before, "대조 중 도구 폴더가 바뀌었습니다.")


def build(media, output, *, check=False):
    return publish(media, output, release, contents, check=check)


def publish(media, output, spec, render, *, check):
    media, output = _cli_path(media), _cli_path(output)
    files = render(media)
    if check:
        _check(output, files)
    else:
        # Publish one complete directory, only if its destination is still unused.
        with receive.destination(output, media / f"Autograde-Replacement-{spec.VERSION}") as stage:
            for name, data in files.items():
                receive._write(stage / name, data)
            _check(stage, files)
            _require(render(media) == files, "조립 중 원본이 바뀌었습니다.")
    return dict(release=spec.VERSION, checked=check, signed=False, production_approved=False,
                sha256={name: sha256(data).hexdigest() for name, data in files.items()})


def main(argv=None):
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True, help="교체 도구 원본 폴더를 포함하는 상위 경로")
    cli.add_argument("--output", type=_cli_path, required=True, help="두 실행 파일과 안내서를 담을 새 경로")
    cli.add_argument("--check", action="store_true", help="기존 출력 폴더와 다시 조립한 파일 대조")
    args = cli.parse_args(argv)
    try:
        result = build(**vars(args))
    except (OSError, ValueError, KeyError, BadZipFile, RuntimeError, SyntaxError):
        cli.exit(1, "최종 백업 도구 준비 중단 · 원본 교체 ZIP, 실행 파일과 출력 위치를 확인하세요.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
