"""Reconcile a portal updater and its six pinned installers without modifying them."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from scripts.build_compact_portal import archive, encode
from scripts.delivery_signature.verify import _regular, _require
from scripts.institution_receiving.receive import _directory
from scripts.portal_intake import catalog
from scripts.portal_update import menu_release


INDEX = Path(__file__).resolve().parents[2] / "docs/testing/assets/compact52/delivery.sha256"
INDEX_PIN = "29048f40fa89ef67ba6290db89e60bb5539b9cc4f1993986b5a7bd3bb99bd3f9"
UPDATE_PIN = "89c074ac1d3b053b6ea959ee3c7c7c5f537ed50f1c8e88e57b591cb71b964242"
UPDATE = "Autograde-Portal-Update-R10.49.52.zip"
TARGETS = ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")
FLAGS = dict(full_sbom=False, license_review_complete=False, production_approved=False,
             redistribution_approved=False, signed=False, trial=True)


def _checked(path, pin, limit):
    # The parser only sees bytes from the same read that passed the external pin.
    with _regular(path) as (stream, size):
        _require(0 < size <= limit, f"{path.name} 파일 크기를 확인하세요.")
        raw = stream.read(size + 1)
        _require(len(raw) == size and sha256(raw).hexdigest() == pin, f"{path.name} 지문이 다릅니다.")
        return raw


def _profile(servers, pins, edition, target, program, files, release, compact_pins):
    profile = f"{edition}/{target}"
    name = f"Autograde-Server-{release.VERSION}-{edition}-{target}.zip"
    compact = f"Autograde-Compact-{edition}-{target}.zip"
    with ZipFile(BytesIO(_checked(servers / name, pins[name], 160 << 20))) as outer:
        docs = {key: outer.read(key) for key in ("NOTICES.txt", "review.json")}
        body = outer.read(compact)
        if compact_pins is not None:
            _require(sha256(body).hexdigest() == compact_pins[compact], "내부 설치본 지문이 다릅니다.")
        with ZipFile(BytesIO(body)) as inner:
            _require(all(inner.read(k) == v for k, v in docs.items()), "내부·외부 고지 자료가 다릅니다.")
            with inner.open("server.tar.gz") as stream:
                _require(file_digest(stream, "sha256").hexdigest() == program, "갱신본의 서버와 다릅니다.")
            manifest = json.loads(inner.read("manifest.json"))
    review = json.loads(docs["review.json"])
    cases = [r["id"] for r in review["rows"]]
    _require(review["release"] == manifest["release"] == release.VERSION
             and (manifest["edition"], manifest["target"]) == (edition, target)
             and review["profile"] == profile and all(review[k] is v for k, v in FLAGS.items())
             and len(set(cases)) == len(cases) == manifest["review_count"], "검토 대상 판과 기종을 확인하세요.")
    paths = {f"notices/{profile}/{k}": v for k, v in docs.items()}
    files.update(paths)
    return dict(profile=profile, installer=name, installer_sha256=pins[name], server_sha256=program,
                packages_sha256=manifest["files"]["packages.zip"]["sha256"],
                review_ids=sorted(cases), notice_count=review["notice_count"],
                files={k: sha256(v).hexdigest() for k, v in paths.items()})


def build(servers: Path, update: Path, *, release=52) -> bytes:
    """Return independent review evidence, never a replacement for the signed delivery list."""
    servers = servers.absolute()
    _require(update.name == catalog.update(release), "원래 갱신 ZIP 파일명을 사용하세요.")
    compact_pins = None
    if release == 52:
        source, index_pin, update_pin = menu_release, INDEX_PIN, UPDATE_PIN
        checked = _checked(INDEX, index_pin, 4096)
    else:
        source = catalog.SERIES[release]
        index_pin = source.DELIVERY_PIN
        checked = catalog.reference(f"compact{release}/delivery.sha256")
        update_pin = catalog.expected(release)[update.name]
        listing = catalog.reference(f"compact{release}/SHA256SUMS").decode("ascii").splitlines()
        compact_pins = {n: h for h, n in (row.split("  ") for row in listing)}
    pins = {name: pin for pin, name in (line.split("  ") for line in checked.decode("ascii").splitlines())}
    names = {name for name in pins if name.endswith(".zip")}
    for name, pin in (("START.html", pins["START.html"]), ("SHA256SUMS", index_pin)):
        if (servers / name).exists():
            _checked(servers / name, pin, 32 << 10)
            names.add(name)
    before = _directory(servers, names)
    with ZipFile(BytesIO(_checked(update, update_pin, 24 << 20))) as kit:
        programs = {edition: sha256(kit.read(f"server/{edition}.tar.gz")).hexdigest()
                    for edition in source.ARCHIVES}
        _require(programs == source.ARCHIVES, "두 서버 원본을 대조할 수 없습니다.")
    files = {}
    profiles = [_profile(servers, pins, edition, target, program, files, source, compact_pins)
                for edition, program in sorted(programs.items()) for target in TARGETS]
    _require(_directory(servers, names) == before, "대조 중 설치 원본이 변경됐습니다.")
    ids = [set(row["review_ids"]) for row in profiles]
    union, shared = set.union(*ids), set.intersection(*ids)
    _require(len(union) == 43 and len(shared) == 29, "검토 범위가 달라졌습니다.")
    files["index.json"] = encode(dict(schema="autograde.intake.notices.v1", release=source.VERSION,
                                     update=update.name, update_sha256=update_pin, installer_index_sha256=index_pin,
                                     review_ids=sorted(union), common_ids=sorted(shared), profiles=profiles, **FLAGS))
    lines = [f"| {row['profile']} | {len(row['review_ids'])} | {row['notice_count']} |" for row in profiles]
    files["README.md"] = (f"""# Autograde {source.VERSION} 기관 평가용 고지 자료

설치할 서버의 계정 방식과 기종을 골라 `notices/계정방식/기종/`에서 고지 원문·참고 자료인
`NOTICES.txt`와 미결 항목을 정리한 `review.json`을 함께 확인하세요. 설치 ZIP의 원본을 그대로 수록했습니다.

| 계정 방식 및 기종 | 검토 항목 | 고지 원문·참고 자료 |
| --- | ---: | ---: |
""" + "\n".join(lines) + f"""

여섯 설치본의 검토 번호를 중복 없이 합하면 {len(union)}건이며 모든 설치본에 공통으로 나타나는 항목은 {len(shared)}건입니다.
`index.json`에는 원본과 문서의 SHA-256, 설치본별 항목 번호와 전체·공통 목록이 있습니다.
`prior_board`가 가리키는 이전 R10.49.50 검토 자료는 별도 보관본에서 확인합니다.

## 갱신할 때

갱신 ZIP의 표준판과 Google 연동판 서버 파일은 각각 세 기종의 해당 설치본 안에 든
`server.tar.gz`와 일치합니다. 갱신 ZIP에는 설치용 의존성 캐시 `packages.zip`이 들어 있지 않습니다.
실제 사용한 캐시나 저장소의 의존성과 대상 기종에 맞춰 고지 범위를 검토하세요.

이 자료는 서명 대상 7개 ZIP과 별개인 검토용 모음입니다. 전체 소프트웨어 구성 목록,
발행자 서명, 재배포 승인 및 실수업 운영 승인은 별도로 확인해야 합니다.
""").encode("utf-8")
    return archive(files)
