"""Build the public, portal or submission-path diagnostic offline."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "__main__.py": "scripts/public_check_entry.py",
    "autograde/operations_probe.py": "src/autograde/operations_probe.py",
    "autograde/operations_public.py": "src/autograde/operations_public.py",
}


PORTAL_SOURCES = {
    **SOURCES,
    "public_check_entry.py": SOURCES["__main__.py"],
    "__main__.py": "scripts/portal_access_entry.py",
    "autograde/operations_portal.py": "src/autograde/operations_portal.py",
    "autograde/operations_portal_view.py": "src/autograde/operations_portal_view.py",
}


SUBMISSION_SOURCES = {
    **SOURCES,
    "public_check_entry.py": SOURCES["__main__.py"],
    "__main__.py": "scripts/submission_check_entry.py",
    "autograde/submission_guard.py": "src/autograde/submission_guard.py",
}


def build(output: Path, *, root: Path = ROOT, with_portal=False, submission=False) -> dict:
    if with_portal and submission:
        raise ValueError("점검 도구 종류를 한 가지만 지정하세요.")
    output = output.absolute()
    if (output.suffix != ".pyz" or os.path.lexists(output) or output.parent.resolve() != output.parent
            or root.resolve(strict=True) != root):
        raise ValueError("원본 폴더에서 새로운 .pyz 파일 경로를 지정하세요.")
    files = {"autograde/__init__.py": b""}
    sources = SUBMISSION_SOURCES if submission else PORTAL_SOURCES if with_portal else SOURCES
    for name, relative in sources.items():
        source = root / relative
        if source.resolve(strict=True) != source or not source.is_file() or source.stat().st_nlink != 1:
            raise ValueError("점검 도구 소스의 경로와 파일 형식을 확인하세요.")
        data = source.read_bytes().replace(b"\r\n", b"\n")
        if not data.strip():
            raise ValueError("점검 도구 소스가 비어 있습니다.")
        compile(data, name, "exec", dont_inherit=True)
        files[name] = data
    return _write_zip(output, files)


def _write_zip(output, files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(info, data)
    payload = buffer.getvalue()
    output.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as stage:
        file = Path(stage) / "public-check.pyz"
        file.write_bytes(payload)
        file.chmod(0o600)
        os.link(file, output)
    return {"sha256": sha256(payload).hexdigest(), "files": len(files), "bytes": len(payload)}


def build_kit(output: Path, *, root: Path = ROOT, submission=False) -> dict:
    """Only the offline guide, self-contained checker and their manifest go to the lab."""
    output = output.absolute()
    if output.suffix != ".zip" or os.path.lexists(output) or output.parent.resolve() != output.parent:
        raise ValueError("선택한 경로에 새 ZIP을 만들 수 없습니다.")
    guide = root / ("scripts/submission_check_start.html" if submission else "scripts/portal_access_start.html")
    if guide.resolve(strict=True) != guide or not guide.is_file() or guide.stat().st_nlink != 1:
        raise ValueError("실습실용 접속 안내 원본을 확인하세요.")
    html = guide.read_bytes().replace(b"\r\n", b"\n")
    with tempfile.TemporaryDirectory() as tmp:
        tool = Path(tmp).resolve() / ("check-submission.pyz" if submission else "Autograde-Portal-Check.pyz")
        result = build(tool, root=root, with_portal=not submission, submission=submission)
        files = {"START.html": html, tool.name: tool.read_bytes()}
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    return dict(_write_zip(output, files), diagnostic_sha256=result["sha256"],
                guide_sha256=sha256(html).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Autograde 공개 연결 점검 도구 만들기")
    parser.add_argument("--output", type=Path, required=True, help="새 .pyz 파일이나 안내 화면을 포함할 .zip 경로")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--with-portal", action="store_true", help="두 포털의 첫 화면, 로그인 준비, 화면 파일까지 확인")
    kind.add_argument("--portal-kit", action="store_true", help="실습실용 START.html과 포털 점검 도구를 ZIP으로 묶기")
    kind.add_argument("--submission", action="store_true", help="실습실 PC에서 IDE 최초 제출과 재제출 경로를 확인")
    kind.add_argument("--submission-kit", action="store_true", help="실습실용 IDE 제출 점검기와 사용 안내를 ZIP으로 묶기")
    args = parser.parse_args()
    try:
        if args.portal_kit or args.submission_kit:
            result = build_kit(args.output, submission=args.submission_kit)
        else:
            result = build(args.output, with_portal=args.with_portal, submission=args.submission)
        print(json.dumps(result))
    except (OSError, ValueError, SyntaxError):
        parser.error("점검 도구 소스와 출력 경로를 확인하세요. 기존 파일은 덮어쓰지 않습니다.")
