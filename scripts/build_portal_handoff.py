"""Assemble the offline evidence and exact software for one portal rehearsal.

The embedded pins authorize only the synthetic reports captured on the reference
Apple Silicon host. No input directory is recursively copied or archived.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import zipfile

if __package__:
    from . import build_installation_review as review, portal_handoff_page, portal_notices_python, portal_notices_npm
    from .installation_review.kit import _read
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_installation_review as review
    import portal_handoff_page
    import portal_notices_npm
    import portal_notices_python
    from installation_review.kit import _read

RELEASE = "R10.34"
NAME = "Autograde-Portal-" + RELEASE + "-macos-arm64"
KIT = "Autograde-Institution-Python.tar.gz"
GRADER = "Autograde-Python-Grader-linux-arm64.pyz"
RUNNER = "check-python-institution.pyz"
INSPECTOR = "Autograde-Inspect.pyz"
PINS = {
    KIT: review.BROWSER_SETUP_KIT,
    GRADER: "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c",
    RUNNER: "5e3e24b15fe2c928ada8d155326e55e4827a8bd50580b0e2493691ba672244f4",
    INSPECTOR: "a13a07cfb5864b83ddbd447fb80b8a20785625ff0196b93de3372c04acf3d84f",
}
PRIOR = "d69b879346cdf0456b3d4a95cc93fcc1bf006277825e4fca1a80200baeb86dcf"
INSTALLED = "9e575ed77251c0b96c532e5844bce10003131c3b4b0844f622d26423c67fb89f"
CHANGED = "d584da3b8b55302237965a60c8a7386ac576d411b9c5d1bc0eb55f6e2331e309"
LIMITS = [
    "Apple Silicon Mac의 모의 설치 한 건과 Linux arm64 채점기만 대조했습니다.",
    "기본 서버, 포털과 채점기는 별도 파일입니다. 외부 Python과 npm 설치 패키지는 배포물에 포함하지 않습니다.",
    "CycloneDX는 설치한 Python 및 npm 구성 목록입니다. 브라우저 실행 파일 및 채점기 고지와 범위가 다릅니다.",
    "직접 고지, 하위 구성요소 고지, 보완 자료와 원문 후보는 적용 범위를 별도로 검토해야 합니다.",
    "도구의 내장 의존성, 생성된 웹 번들, 자체 제품 조건, 소스 제공 범위, 서명 및 기관 승인 검토가 남아 있습니다.",
]


def _pinned(path, expected, limit=64 << 20):
    raw = _read(path, limit)
    if sha256(raw).hexdigest() != expected:
        raise ValueError("승인한 시험 파일의 SHA-256과 일치하지 않습니다.")
    return raw


def _reports(folder):
    clean = review._report(_read, folder / "installed", INSTALLED)
    changed = review._report(_read, folder / "differences", CHANGED)
    restored = review._report(_read, folder / "restored", INSTALLED)
    if clean != restored or "components.cdx.json" not in clean or "components.cdx.json" in changed:
        raise ValueError("설치·변경·복원 대조 결과를 확인하세요.")
    for result, passed in ((clean, True), (changed, False)):
        record = json.loads(result["inventory.json"])
        if (record["passed"] is not passed or record["production_approved"] is not False or
                record["trial"] is not False or record["kit_sha256"] != PINS[KIT] or record["release"] != RELEASE):
            raise ValueError("모의 시험과 설치 버전이 다릅니다.")
    return {f"{name}/{path}": raw for name, report in (("installed", clean), ("differences", changed))
            for path, raw in report.items()}


def _documents(software):
    with tarfile.open(fileobj=io.BytesIO(software[KIT]), mode="r:gz") as archive:
        def read(path):
            entry = archive.getmember("Autograde-Institution-Python/" + path)
            if not entry.isreg() or not 0 < entry.size <= 1 << 20:
                raise ValueError("잘못된 설치 안내 또는 웹 잠금 파일입니다.")
            return archive.extractfile(entry).read()
        install, lock = read("START-HERE.md"), read("source/web/package-lock.json")
    with zipfile.ZipFile(io.BytesIO(software[GRADER])) as grader:
        guide = grader.read("README.md")
    # Keep the original Markdown references within the extracted institution kit.
    info = ("이 파일은 설치본의 START-HERE.md 사본입니다. 내부 링크를 열거나 명령을 실행할 때는 "
            "설치본을 별도 폴더에 풀고 그 안의 START-HERE.md에서 시작하세요.\n\n")
    return {"INSTALL.md": info.encode() + install, "GRADER.md": guide}, lock


def _notice_index(rows, texts):
    paths = {path for row in rows for key in ("notices", "nested", "supplements") for path in row.get(key, [])}
    if (not paths or paths != texts.keys() or len({path.casefold() for path in paths}) != len(paths)
            or any(not path.startswith("notices/") or not path.endswith(".txt") or len(path) > 224
                   or any(not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.+-]*", part) for part in path.split("/"))
                   or not texts[path] for path in paths)):
        raise ValueError("고지 원문과 경로가 일치하지 않습니다.")
    return {name: sha256(texts[name]).hexdigest() for name in sorted(paths)}


def assemble(*, release: Path, reports: Path, prior: Path, grader: Path, wheels: Path,
             pip_wheel: Path, npm_cache: Path):
    files = {name: _pinned(grader if name == GRADER else release / name, pin) for name, pin in PINS.items()}
    earlier = _pinned(prior, PRIOR, 16 << 20)
    files.update(_reports(reports))
    inventory = json.loads(files["installed/inventory.json"])
    docs, lock = _documents(files)
    files.update(docs)
    python, originals = portal_notices_python.collect(files[KIT], inventory, earlier, files[GRADER], wheels, pip_wheel)
    web, npm = portal_notices_npm.collect(lock, inventory, npm_cache)
    if originals.keys() & npm.keys():
        raise ValueError("고지 원문 경로가 겹칩니다.")
    for row in web:
        row.update(group="웹 포털", status="패키지 원문" if row["notices"] else "직접 고지 미확인")
    rows = web + python
    texts = {**originals, **npm}
    index = _notice_index(rows, texts)
    report = dict(schema="autograde.portal-handoff.v1", release=RELEASE, source_count=inventory["source_count"],
                  source_commit=inventory["source_commit"], kit_sha256=PINS[KIT], runner_sha256=PINS[RUNNER],
                  grader_sha256=PINS[GRADER], inspector_sha256=PINS[INSPECTOR], prior_review_sha256=PRIOR,
                  host="macOS-arm64", image_platform="linux/arm64", public_python="3.12.7", grader_python="3.12.14",
                  production_approved=False, license_review_complete=False, limits=LIMITS,
                  groups=dict(Counter(row["group"] for row in rows)), components=rows, files=index)
    files.update(texts)
    files["review.json"] = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    files["START.html"] = portal_handoff_page.render(report)
    files["SHA256SUMS"] = "".join(f"{sha256(raw).hexdigest()}  {name}\n"
                                   for name, raw in sorted(files.items())).encode()
    return files


def build(output: Path, **inputs):
    if output.name != NAME + ".zip" or os.path.lexists(output):
        raise ValueError(f"새 경로 {NAME}.zip을 지정하세요.")
    files = assemble(**inputs)
    content = review._archive(dict(sorted(files.items())), NAME + "/")
    review._publish(output.absolute(), content)
    return dict(sha256=sha256(content).hexdigest(), bytes=len(content), files=len(files),
                license_review_complete=False, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="모의 수업에 사용한 설치본·채점기·검사 도구와 검토 자료를 묶습니다.")
    for key in ("release", "reports", "prior", "grader", "wheels", "pip-wheel", "npm-cache", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    try:
        print(json.dumps(build(**vars(parser.parse_args()))))
    except (ValueError, OSError, KeyError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
