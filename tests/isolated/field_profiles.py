"""Release selection for offline Ubuntu acceptance checks, never based on the input archive."""

from scripts import build_field_check
from scripts.qa_files import _require


RELEASES = (build_field_check.RELEASE, "08ca712571a0")


def select_release(parser):
    parser.add_argument("--release", choices=RELEASES, default=RELEASES[0],
                        help="Expected operator ZIPs, offline checker and report format")


def profile(release):
    if release == RELEASES[0]:
        return build_field_check
    _require(release == RELEASES[1], "Unknown classroom release")
    from scripts import build_retry_field
    _require(build_retry_field.RELEASE == release, "Unexpected retry checker version")
    return build_retry_field
