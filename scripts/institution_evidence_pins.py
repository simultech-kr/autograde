"""Reviewed input fingerprints for each institutional inventory revision 1.

The CLI chooses which release to check. Never infer that choice from data
contained in a delivery, even when two versions share upstream dependencies.
"""

DEFAULT = "R10.49.16"
GUIDED = "R10.49.17"
RELEASES = (DEFAULT, GUIDED)
MANIFESTS = {
    GUIDED: "c690432d1b61a0d60c44293f14ae16ac647f0531ff936e66ac2dbec59cc94ac8",
    DEFAULT: "5e6c1a59284152586ff763ca9a40f314af80dc81665310c1166b76b699b47faf",
}
REPORTS = {
    GUIDED: "47e893cf72fe5945ce85d8c3793e1ad4605199b9373420a574e71d51a01d988b",
    DEFAULT: "4db3fbd0061edda780e6d3876d4926aa912f9e36a03acf111aa15ed6edccb687",
}


def _pin(version: str, pins: dict[str, str]) -> str:
    if version not in RELEASES or version not in pins:
        raise ValueError("검토할 기관 평가판을 확인하세요.")
    return pins[version]


def manifest_pin(version: str) -> str:
    return _pin(version, MANIFESTS)


def report_pin(version: str) -> str:
    return _pin(version, REPORTS)
