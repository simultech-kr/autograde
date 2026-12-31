"""Independent seven-artifact catalog. Never trust checksums from the transfer directory."""
from hashlib import sha256
import json
from pathlib import Path

from scripts.delivery_signature import verify
from scripts.portal_intake import intake
from scripts.portal_update import (
    access_release, account_release, board_release, field_release, fit_release, ide_release, refresh_release,
    session_release, start_release,
)


ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets"
SERIES = {53: access_release, 54: fit_release, 55: account_release, 56: start_release, 57: session_release,
          58: board_release, 59: refresh_release, 60: field_release, 61: ide_release}
RELEASES = (52, *SERIES)
OPERATOR_ZIP_PIN = "2e70bcf1f6c0401d45f440a0e4d21fcacb5f6da371c6415fbb82cffbe34c3f95"
REBUILD_PIN = "292f657ac2423ad061af68c81d124c150ffd30ff0192e2a94b61bb12da563a7c"
PIN53 = "2e0bb89a5cb0c592405d2bdfcadc3fce9f32ec0fcae6220bd7ac266a22a33cf2"
INPUTS = {
    "compact52/delivery.sha256": "29048f40fa89ef67ba6290db89e60bb5539b9cc4f1993986b5a7bd3bb99bd3f9",
    "update52/packaging.json": "dbbbffbf54e87562da7a77e462cf2a98f0d775bf3c296b1f30c90942870b9b1b",
    **{f"compact{n}/delivery.sha256": spec.DELIVERY_PIN for n, spec in SERIES.items()},
    **{f"compact{n}/SHA256SUMS": spec.SUMS_PIN for n, spec in SERIES.items()},
}


def version(release=52):
    if release == 52:
        return intake.RELEASE
    if release in SERIES:
        return SERIES[release].VERSION
    raise ValueError("지원되는 수령 검사 대상은 " + ", ".join(map(str, RELEASES)) + "입니다.")


def install(edition, target, release=52):
    return intake.install(edition, target).replace(intake.RELEASE, version(release))


def update(release=52):
    return f"Autograde-Portal-Update-{version(release)}.zip"


def names(release=52):
    return {install(ed, target, release) for ed in intake.EDITIONS for target in intake.TARGETS} | {update(release)}


def manifest_pin(release=52):
    version(release)
    if release == 52:
        return intake.PIN
    return PIN53 if release == 53 else SERIES[release].INTAKE_MANIFEST_PIN


def selected(raw, name, release=52):
    """The publisher binds the edition, platform and signed list before copying a single file."""
    if release == 52:
        return intake.selected(raw, name)
    verify._require(sha256(raw).hexdigest() == manifest_pin(release), "수령 검사 도구의 원본 목록을 확인하세요.")
    row = verify._select(raw, name, "institution")
    entries = json.loads(raw)["artifacts"]
    verify._require({e["name"]: e["sha256"] for e in entries} == expected(release)
                    and all(e["audience"] == "institution" and e["release"] == version(release)
                            and "chunks" in e for e in entries), "기관 평가판 목록이 다릅니다.")
    return row


def reference(name):
    data = verify._read(ASSETS / name)
    verify._require(sha256(data).hexdigest() == INPUTS[name], "검토한 설치·갱신 자료의 지문과 다릅니다.")
    return data


def expected(release=52):
    allowed = names(release)
    sums = reference(f"compact{release}/delivery.sha256").decode("ascii").splitlines()
    pins = {n: h for h, n in (line.split("  ") for line in sums) if n.endswith(".zip")}
    if release == 52:
        report = json.loads(reference("update52/packaging.json"))
        pins[report["archive"]] = report["sha256"]
    else:
        spec = SERIES[release]
        pins[spec.UPDATE] = spec.DELIVERIES[spec.UPDATE]
        verify._require(pins == spec.DELIVERIES, "기관 평가판과 설치 파일 지문이 다릅니다.")
    verify._require(set(pins) == allowed, "기관 평가판의 종류와 지문을 확인하세요.")
    return pins


def source(media, name, release=52):
    if name not in names(release):
        raise ValueError("검토한 설치·갱신 파일만 선택하세요.")
    directory = "Autograde-Portal-Update" if name == update(release) else "Autograde-Server"
    return media / f"{directory}-{version(release)}" / name


def inventory(media, release=52):
    rows = []
    for name, pin in sorted(expected(release).items()):
        with verify._regular(source(media, name, release)) as (stream, size):
            verify._require(0 < size <= 160 << 20, f"{name} 크기가 다릅니다.")
            chunks, digest = [], sha256()
            for offset in range(0, size, verify._CHUNK):
                chunk = stream.read(verify._CHUNK)
                verify._require(len(chunk) == min(verify._CHUNK, size-offset), "대조 중 파일 크기가 바뀌었습니다.")
                digest.update(chunk)
                chunks.append(sha256(chunk).hexdigest())
            verify._require(not stream.read(1) and digest.hexdigest() == pin, f"{name} 지문이 다릅니다.")
            rows.append(dict(audience="institution", release=version(release), name=name,
                             size=size, sha256=pin, chunks=chunks))
    return (json.dumps(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows),
                       indent=2, sort_keys=True) + "\n").encode("ascii")
