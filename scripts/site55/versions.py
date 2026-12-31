"""Build-time allowlist. A delivered seat executable recognizes exactly one release."""
from .catalog import APPLICATION, VERSION

RELEASES = (55, 56, 57, 58, 59, 60)
# Historical two-seat installation bundles use RELEASES. The new standalone
# room tool also exports the A/B protocol, with its own release stamp.
SEAT_RELEASES = (*RELEASES, 61)


def identify(number):
    if type(number) is not int or number not in SEAT_RELEASES:
        raise ValueError("지원하는 좌석 점검 도구 버전을 선택하세요.")
    version = f"R10.49.{number}"
    return version, APPLICATION.replace(VERSION, version)
