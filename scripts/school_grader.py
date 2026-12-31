"""Build the optional Python grading material from reviewed local media, without running a PYZ."""
from hashlib import sha256
from pathlib import Path

from scripts import institution_grader_review as review
from scripts.qa_files import _read, _require


TARGETS = {"macos-arm64": "arm64", "ubuntu-arm64": "arm64", "ubuntu-amd64": "amd64"}
GRADERS = Path("python-professor-pilot/institution")
SUPPLEMENT = Path("Autograde-Python-R10.49.17-components/sources") / review.pip.NAME
NOTICES = "grader-notices.txt"
PINS = {arch: review.vendor.GRADERS[f"Autograde-Python-Grader-linux-{arch}.pyz"]
        for arch in ("arm64", "amd64")}
IMAGES = {arch: f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"
          for arch, (pin, _) in review.vendor.IMAGES.items()}
ERROR = "기종별 Python 채점기와 pip 고지 보충 자료의 원본을 확인하세요."


def _notices(name, arch, rows, texts):
    manifest, archive = review.vendor.IMAGES[arch]
    heading = [
        f"Autograde 기관 평가용 Python 채점기 · Linux {arch}",
        "운영·재배포 미승인",
        "",
        "이 자료는 채점 이미지에서 확인한 Debian 패키지, 공통 라이선스, CPython 및 pip 고지와",
        "별도 pip 소스에서 대조한 내장 구성 요소 고지를 담습니다. 전체 의존성이나 재배포 권리,",
        "소스 제공 의무를 모두 검토했다는 의미는 아닙니다. 호스트, Docker, 서버, IDE는 범위 밖입니다.",
        "",
        f"채점기  {name}",
        f"채점기 SHA-256  {PINS[arch]}",
        f"runner_image  {IMAGES[arch]}",
        f"원본  docker.io/library/python:3.12-slim-bookworm@sha256:{review.graders.BUILDER['INDEX']}",
        f"Linux {arch} 매니페스트 SHA-256  {manifest}",
        f"python.tar SHA-256  {archive}",
        f"pip 소스  https://{review.vendor.HOST}{review.vendor.URL_PATH}",
        f"pip 소스 SHA-256  {review.vendor.PIN}",
        f"보충 자료  {review.pip.NAME}",
        f"보충 자료 SHA-256  {review.pip.PIN}",
        "",
        "원문 경로는 각 ZIP 안의 위치입니다. 보충 자료의 원문은 채점기 파일과 별도입니다.",
        "원문마다 표기한 바이트 수와 SHA-256은 구분용 줄바꿈을 제외한 원문 기준입니다.",
        "",
    ]
    runtime_prefix = f"notices/graders/{arch}/"
    sources = {}
    for row in rows:
        extra = row["group"] == "grader-vendor"
        _require(row["notices"] and row["evidence"] == (review.pip.PIN if extra else manifest), ERROR)
        for path in row["notices"]:
            _require(path.startswith(review.pip.PREFIX if extra else runtime_prefix), ERROR)
            sources.setdefault(path, []).append(f'{row["name"]} {row["version"]}')
    _require(sources.keys() == texts.keys() and len(texts) == 145, ERROR)

    out = bytearray("\n".join(heading).encode())
    for i, path in enumerate(sorted(texts), 1):
        body = texts[path]
        _require(b"\0" not in body and body.decode().strip(), ERROR)
        extra = path.startswith(review.pip.PREFIX)
        filename = review.pip.NAME if extra else name
        member = path.removeprefix(review.pip.PREFIX if extra else runtime_prefix)
        out.extend((f"\n[{i}/{len(texts)}] {', '.join(sources[path])}\n"
                    f"출처  {filename}!/{member}\n"
                    f"{len(body)} bytes  SHA-256  {sha256(body).hexdigest()}\n\n").encode())
        out.extend(body)
        out.extend(b"\n")
    return bytes(out)


def files(media: Path, target: str) -> dict[str, bytes]:
    """Return the matching Linux image and a complete text copy of the reviewed notices."""
    _require(isinstance(target, str) and target in TARGETS, "수업 서버의 운영체제와 CPU를 확인하세요.")
    arch = TARGETS[target]
    name = f"Autograde-Python-Grader-linux-{arch}.pyz"
    supplement = media / SUPPLEMENT
    try:
        data = _read(media / GRADERS / arch / name, review.graders.MAX_GRADER)
        _require(sha256(data).hexdigest() == PINS[arch], ERROR)
        _require(sha256(_read(supplement, 1 << 20)).hexdigest() == review.pip.PIN, ERROR)
        # collect reconstructs the installed notices from the pinned OCI layers.
        # It also checks the pip source match against the bytes in this exact PYZ.
        rows, texts = review.collect(data, arch, vendor_archive=supplement)
        return {name: data, NOTICES: _notices(name, arch, rows, texts)}
    except (OSError, ValueError) as exc:
        raise ValueError(ERROR) from exc
