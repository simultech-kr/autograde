"""Build separate operator ZIPs from two tested portal archives, with no customer data."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts import build_python_institution as kit, build_bicycle_institution as review
from scripts.portal_installer.prepare import verified_server


def operator_zip(archive, edition, digest):
    if edition not in {"standard", "google"} or sha256(archive).hexdigest() != digest:
        raise ValueError("기관 평가판과 별도로 확인한 지문이 일치하지 않습니다.")
    entry = (HERE / "portal_installer/prepare.py").read_text(encoding="utf-8")
    entry = entry.replace("@EDITION@", edition).replace("@DIGEST@", digest)
    bundle = BytesIO()
    with ZipFile(bundle, "w", compression=ZIP_STORED) as target:
        for name, data in (("__main__.py", entry.encode()), (edition + ".tar.gz", archive)):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            target.writestr(info, data)
    verified_server(BytesIO(bundle.getvalue()), edition, digest)
    return bundle.getvalue()


def _review_current(archive, edition, inputs):
    """Verify exactly the current delivery layout without changing past release inventories."""
    # The installed READMEs deliberately omit development links. Derive the two
    # expected copies from the builder, never from an unverified archive.
    expected = dict(inputs)
    for name, text in kit.installation_guides().items():
        if name not in inputs:
            raise ValueError("설치 안내 원본이 없습니다.")
        expected[name] = sha256(text.encode("utf-8")).hexdigest()
    layout = SimpleNamespace(NAME=kit.NAME, deploy=kit.deploy, PROFILE_HASHES=kit.PROFILE_HASHES,
                             GUIDES=kit.CURRENT_GUIDES, sha=kit.sha)
    receipt = review.verify_archive(layout, archive, edition, expected)
    # The extra guides and example profiles are outside the server manifest.
    # Compare the rendered edition itself, including links and rubric opt-in.
    with TemporaryDirectory() as temporary:
        folder = Path(temporary).resolve()
        kit.instructions(ROOT, folder, with_google=edition == "google", source_names=inputs)
        with tarfile.open(archive, "r:gz") as tar:
            manifest = tar.extractfile(f"{kit.NAME}/source/{kit.deploy.EXPORT_MANIFEST}").read()
            if (sha256(manifest).hexdigest() != receipt["manifest_sha256"]
                    or len(json.loads(manifest)) != receipt["source_files"]
                    or receipt["requirements_sha256"] != review.REQUIREMENTS[edition]):
                raise ValueError("설치 파일 목록과 제작 기록이 다릅니다.")
            for path in [folder / "START-HERE.md", *(folder / "source/docs/operations").glob("*.md"),
                         *(folder / "source/config/deployment").glob("*.example.json")]:
                entry = f"{kit.NAME}/{path.relative_to(folder).as_posix()}"
                if tar.extractfile(entry).read() != path.read_bytes():
                    raise ValueError("설치 안내 또는 예시 설정이 현재 판과 다릅니다.")
    return receipt


def _start_page(records):
    # Reuse the sealed edition choices and per-archive preparation commands.
    folder = HERE / "portal_installer"
    original = (folder / "start.html").read_text(encoding="utf-8")
    guide = (folder / "first_class.html").read_text(encoding="utf-8")
    start = '<fieldset><legend>1. 로그인 방식 선택</legend>'
    end = '<section>\n<h2>4. 모의 수업으로 확인</h2>'
    if (original.count(start) != 1 or original.count(end) != 1 or original.index(start) >= original.index(end)
            or guide.count("@FILES@") != 1):
        raise ValueError("설치 안내서의 판 선택과 파일 준비 단계를 확인하세요.")
    guide = guide.replace("@FILES@", original[original.index(start):original.index(end)])
    for edition in ("standard", "google"):
        tag = "@" + edition.upper() + "@"
        pin = records[edition]["zip_sha256"]
        if guide.count(tag) != 1 or not re.fullmatch(r"[0-9a-f]{64}", pin):
            raise ValueError("설치 ZIP 지문을 확인하세요.")
        guide = guide.replace(tag, pin)
    return guide


def build(server, pins, output):
    if os.path.lexists(output) or output.parent.resolve(strict=True) != output.absolute().parent:
        raise ValueError("기존 경로를 보존합니다. 새 출력 폴더를 지정하세요.")
    inputs, commit, dirty = kit.snapshot(ROOT, trial=True)
    records = {}
    with TemporaryDirectory(dir=output.parent) as folder:
        stage = Path(folder)
        for edition in ("standard", "google"):
            source = kit.regular(server.absolute() / (edition + ".tar.gz"))
            if source.stat().st_size > 32 << 20 or kit.sha(source) != pins[edition]:
                raise ValueError("다른 판 또는 검증되지 않은 설치 파일입니다.")
            receipt = _review_current(source, edition, inputs)
            if receipt["source_commit"] != commit or receipt["modified"] is not dirty:
                raise ValueError("다른 작업 버전의 설치 파일입니다.")
            payload = operator_zip(source.read_bytes(), edition, pins[edition])
            name = f"Autograde-Portal-{edition}.zip"
            (stage / name).write_bytes(payload)
            records[edition] = {"file": name, "zip_sha256": sha256(payload).hexdigest(),
                                "server_sha256": pins[edition], "wheel_sha256": receipt["wheel_sha256"],
                                "manifest_sha256": receipt["manifest_sha256"]}
        if records["standard"]["wheel_sha256"] != records["google"]["wheel_sha256"]:
            raise ValueError("두 판의 Python 서버가 다릅니다.")
        if kit.snapshot(ROOT, trial=True) != (inputs, commit, dirty):
            raise ValueError("제작 중 설치 입력이 변경되었습니다.")
        guide = _start_page(records)
        (stage / "START.html").write_text(guide, encoding="utf-8")
        manifest = {"trial": True, "production_approved": False, "modified": dirty,
                    "source_commit": commit, "editions": records}
        (stage / "release.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        (stage / "SHA256SUMS").write_text("".join(
            f"{kit.sha(p)}  {p.name}\n" for p in sorted(stage.iterdir())), encoding="utf-8")
        output.mkdir(mode=0o700)
        for path in sorted(stage.iterdir()):
            os.link(path, output / path.name)
    return manifest


if __name__ == "__main__":
    os.umask(0o077)
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--server", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--standard-sha256", required=True)
    p.add_argument("--google-sha256", required=True)
    args = p.parse_args()
    pins = {"standard": args.standard_sha256, "google": args.google_sha256}
    if any(not re.fullmatch(r"[0-9a-f]{64}", pin) for pin in pins.values()):
        p.error("별도로 확인한 두 설치판의 SHA-256을 입력하세요.")
    print(json.dumps(build(args.server, pins, args.output), indent=2))
