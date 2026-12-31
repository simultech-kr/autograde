"""Bundle two exact rehearsal pairs with their checker and verified, anonymous reports."""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import runpy
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

if __package__:
    from . import build_python_acceptance as builder, python_web_rehearsal as web
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_python_acceptance as builder
        import python_web_rehearsal as web
    finally:
        sys.path.pop(0)


def _edition(folder, current, previous, tools, evidence):
    kit = web.host.KIT
    folder.mkdir(mode=0o700)
    (folder / "previous").mkdir()
    tool = folder / "Web-Class.pyz"
    tool.write_bytes(tools)
    for source, target in [(current, folder), (previous, folder / "previous")]:
        (target / kit).write_bytes(web._read_archive(source / folder.name / kit))
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp)
        digest, template = web.stage_inputs(tool, stage)
        label = web.EDITIONS[digest]
        edition = {"google": "Google 선택판", "standard": "표준판"}[folder.name]
        if label != "R10.49.3-u1 · " + edition:
            raise ValueError("두 설치본을 각각 해당 판의 원본 폴더에 넣으세요.")
        checker = runpy.run_path(str(stage / web.NAME))
        prior = web._stage_previous(tool, stage, digest, checker["CASE_UPDATES"])
        # The release records come from the dedicated ARM64 teaching host.
        # This is not evidence of a trial on an institution's Ubuntu machine.
        profile = dict(release=label, arch="arm64", image_sha256=web.host.IMAGES["arm64"],
                       image_platform="linux/arm64", kit_sha256=digest, runner_sha256=web.CHECKER)
        passed, page = web.render_update(evidence, profile, template, 0, prior, checker)
        if not passed:
            raise ValueError(f"{edition} · 정확한 설치 및 복귀 기록을 확인하세요.")
        # Only packaged reports have an adjacent guide. Locally generated
        # update.html must stay standalone, even when moved to another host.
        if page.count("<header>") != 1:
            raise ValueError("시험 결과 화면의 안내 링크 위치를 확인하세요.")
        page = page.replace("<header>", '<header><a href="../START.html" '
                            'style="color:var(--ok);font-weight:650;padding:9px 0">'
                            '← 갱신 안내로</a>')
        (folder / "report.html").write_text(page, encoding="utf-8")


def build(previous, current, standard_report, google_report, output):
    if (output.suffix != ".zip" or os.path.lexists(output)
            or output.parent.resolve(strict=True) != output.absolute().parent):
        raise ValueError("기존 폴더에 새 배포 ZIP 이름을 지정하세요.")
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as tmp:
        temp = Path(tmp)
        package = temp / "update.zip"
        workspace = temp / "delivery"
        workspace.mkdir()
        tool = temp / "Web-Class.pyz"
        builder.build(tool, web_rehearsal=True)
        for name, record in (("standard", standard_report), ("google", google_report)):
            _edition(workspace / name, current.absolute(), previous.absolute(), tool.read_bytes(), record)
        (workspace / "START.html").write_bytes(builder._source(builder.ROOT, "scripts/institution-update.html"))
        entries = {p.relative_to(workspace).as_posix(): p for p in sorted(workspace.rglob("*")) if p.is_file()}
        sums = "".join(sha256(p.read_bytes()).hexdigest() + "  " + key + "\n" for key, p in entries.items())
        entries["SHA256SUMS"] = workspace / "SHA256SUMS"
        entries["SHA256SUMS"].write_bytes(sums.encode())
        with ZipFile(package, "x") as z:
            for name, path in entries.items():
                member = ZipInfo(name)
                member.external_attr = 0o100600 << 16
                method = ZIP_DEFLATED if path.suffix == ".html" else ZIP_STORED
                z.writestr(member, path.read_bytes(), compress_type=method)
        with ZipFile(package) as z:
            if z.namelist() != list(entries) or any(z.read(k) != p.read_bytes() for k, p in entries.items()):
                raise ValueError("갱신 파일과 원본이 다릅니다.")
        package.chmod(0o600)
        os.link(package, output)
        return sha256(package.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("previous", "current", "standard-report", "google-report", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    try:
        print(build(**vars(args)), args.output.name)
    except (OSError, ValueError, web.host.Stop) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
