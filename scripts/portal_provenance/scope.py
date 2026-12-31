"""The operator selects a reviewed release before opening any archive."""
from scripts.build_portal_sources import index_pin
from scripts.portal_followup.releases import for_number

SUPPORTED = (56, 57, 58, 59, 60)


def selected(number):
    if type(number) is not int or number not in SUPPORTED:
        raise ValueError("기술 검토를 지원하는 배포판을 선택하세요.")
    return for_number(number).release, index_pin(number)


def option(parser):
    parser.add_argument("--release", type=int, choices=SUPPORTED, default=56)
