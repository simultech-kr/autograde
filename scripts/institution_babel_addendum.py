"""Bind the audited Next.js Babel input receipt to each institution dependency ZIP, offline."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import tarfile
from zipfile import ZipFile

from . import check_babel_inputs as inputs
from .institution_packages import digest, require


ARCHIVES = {
    "standard/macos-arm64.zip": "e4e6e41e5d13244e3c4885ee06e2dfda609ae1fd7a8f673a9365b2a8f6cf52e7",
    "standard/ubuntu-amd64.zip": "9d1b427581b3ae79dd65729a079fb3100d98964880855cb6f3c6468b9a85a728",
    "google/macos-arm64.zip": "ad930763b119d9cdbce7cc2d75916218b66ae71187cb26726a0756864d4db3cc",
    "google/ubuntu-amd64.zip": "81df05d92112b8e20146d68c7b6a346adbace2110f53fd080d4d9918c0335a2c",
}
TARBALL = "npm/next/next-16.4.6.tgz"
NEXT_SHA256 = "954cc114e2e4f57464f6d2f6640ec9b7a8e493ad4373c692b2d37d135da2806a"
PREFIX = "package/dist/compiled/babel-packages/"


def _match(archive: Path, pin: str, outputs: dict[str, str]) -> None:
    # Hash the same bytes we parse. Never extract, import or run package contents.
    raw = inputs.read(archive, 112 << 20)
    require(digest(raw) == pin, "Babel 검토 대상과 설치 의존성 ZIP의 지문이 다릅니다.")
    with ZipFile(BytesIO(raw)) as bundle:
        entries = [m for m in bundle.infolist() if m.filename == TARBALL]
        require(len(entries) == 1 and 0 < entries[0].file_size <= 45 << 20,
                "설치 의존성 ZIP에 Next.js 16.4.6 원본 한 개가 필요합니다.")
        data = bundle.read(entries[0])
    require(digest(data) == NEXT_SHA256, "Next.js npm 원본이 검토 대상과 다릅니다.")
    found = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as tar:
        for item in tar:
            if not item.name.startswith(PREFIX) or item.isdir():
                continue
            key = item.name[len(PREFIX):]
            require(item.isfile() and not item.issparse() and 0 < item.size <= 3 << 20
                    and key in outputs and key not in found, "Babel 번들 내부 파일 구성이 다릅니다.")
            found[key] = digest(tar.extractfile(item).read())
    require(found == outputs, "설치용 Babel 번들과 재현한 두 파일이 일치하지 않습니다.")


def _guide(report: dict, archives: dict) -> bytes:
    rows = "\n".join(f"| `{name}` | `{pin}` |" for name, pin in sorted(archives.items()))
    files = "\n".join(f"| `{name}` | `{pin}` |" for name, pin in sorted(report["outputs"].items()))
    return f"""# Next.js 16.4.6 안의 Babel 번들 입력 자료

기관용 표준판과 Google 선택판에 쓰는 Mac arm64·Ubuntu x86-64 의존성 ZIP 네 개를 대조했습니다. 각 ZIP의 `{TARBALL}` 안에서 `{PREFIX}`의 두 파일이 기존 재현 시험 결과와 바이트 단위로 일치했습니다. 이번 대조는 패키지를 실행하거나 재빌드하지 않고 진행했습니다.

## 기본 구성표와 함께 읽는 방법

웹 내부 구성의 **babel-packages** 행에 해당합니다. 재현 시험에서 추적한 직접 입력 17개와 전이 입력 112개가 291개 모듈에 연결됩니다. 129개는 번들 생성에 사용한 패키지 수입니다. 기관 서버에 별도로 설치된 패키지 수에 합산하지 마세요. 중복을 제거한 고지 원문은 27개입니다.

1. [재현 시험 입력 기록](babel-inputs.json)의 `packages`에서 패키지 이름, 버전과 입력 관계를 확인합니다. `url`과 `sha256`은 수집한 패키지의 출처와 지문입니다.
2. 같은 항목의 `notice.sha256` 값에 `.txt`를 붙여 이 폴더에서 원문을 엽니다. `member`는 원본 안의 위치입니다. esrecurse는 README에서 License 절을 가져왔습니다.
3. `inputs`에는 Next.js 소스와 제작 정보의 출처가, `outputs`에는 아래 두 파일의 지문이 있습니다. 원본 파일은 배포 ZIP이 아닌 설치 의존성 ZIP에서 확인할 수 있습니다.

## 대조한 SHA-256

| 의존성 ZIP | SHA-256 |
| --- | --- |
{rows}

| Next.js 안의 파일 | SHA-256 |
| --- | --- |
{files}

Next.js npm 원본의 SHA-256은 `{NEXT_SHA256}`입니다. 재현 시험 입력 기록의 SHA-256은 `{inputs.REVIEW}`입니다.

## 확인 범위

번들 자체의 독립 버전은 확인되지 않았습니다. 외부 참조 14개, 런타임 모듈 2개와 빌드 전용 후보 6개는 입력 패키지와 구분하여 기록했습니다. 외부 참조의 전체 의존성, 실제 장비에서의 실행 여부와 각 고지의 적용 범위는 추가 확인이 필요합니다. 이 자료는 배포 승인 기록이 아닙니다.
""".encode()


def collect(folder: Path, dependencies: Path, *, maintenance=False) -> tuple[dict, dict[str, bytes]]:
    """Use the same input verification as the independent offline reproduction review."""
    counts = inputs.verify(folder)
    raw = inputs.read(folder / inputs.FILE)
    require(digest(raw) == inputs.REVIEW, "Babel 입력 기록이 검토 중 변경되었습니다.")
    report = json.loads(raw)
    require(report["host"] == "next@16.4.6" and report["name"] == "babel-packages"
            and set(report["outputs"]) == {"packages-bundle.js", "package.json"},
            "Next.js와 Babel 입력 기록의 대상이 다릅니다.")
    archives = ARCHIVES
    if maintenance:
        from .maintenance_notices import PACKS
        archives = {name: PACKS["R10.49.18-" + name.removesuffix(".zip")] for name in ARCHIVES}
    for name, pin in archives.items():
        _match(dependencies / name, pin, report["outputs"])
    files = {"babel/" + inputs.FILE: raw, "babel/README.md": _guide(report, archives)}
    for pin in sorted({pkg["notice"]["sha256"] for pkg in report["packages"]}):
        text = inputs.read(folder / (pin + ".txt"))
        require(digest(text) == pin, "Babel 고지 원문이 검토 중 변경되었습니다.")
        files["babel/" + pin + ".txt"] = text
    summary = dict(name=report["name"], version=None, host=report["host"], counts=counts,
                   dependency_archives=dict(archives), outputs=report["outputs"], tarball_sha256=NEXT_SHA256,
                   review_sha256=inputs.REVIEW, review_required=True, license_review_complete=False,
                   production_approved=False)
    return summary, files
