"""Pinned release identities for same-edition upgrades to R10.49.38."""
from pathlib import Path

from scripts import classroom_semester_policy as issued
from scripts.classroom_maintenance import checked

RELEASES = {
    **issued.RELEASES,
    "902cbf09c69fa14dfcb2d5812c17ae262d949cfde928e3fef55993a2aec1efb7": ("standard", 38),
    "ccd6083c0dff008a2fe2892e9307bf2b5aa63d9da587357b57bbea2329474f7a": ("google", 38),
}
PAYLOADS = {
    **issued.PAYLOADS,
    ("standard", 38): "3c6280b4fb21538648d982bf3281a25c195c433a2a6ccaa893d10c9bd5831bda",
    ("google", 38): "dae7eaaaaa7d52b31398bc53be5e70e838ec778663949b74ef02224809ae8581",
}
PUBLICATION = {
    "standard": "7a59266df7b382fcc8ab3f2aaa212283d19287d41134e0ea68e1e4f7061f2980",
    "google": "738e9b4c1be1a10bdfa66395988d34dc5278823c114b8bd96dd87b9e7bc2ea36",
}


def program():
    """Reuse the reviewed file, wheel, and schema checks, leaving .37 byte-identical."""
    from scripts.build_web_maintenance import replace_once
    source = checked(Path(issued.__file__),
                     "f9ef5021eb4ca2027f7e00065fc4350d85e1065248f0a943b06cb4e4f4682e00").decode()
    head, rules = source.split("RELEASES = {")
    rules = rules[rules.index("def transition("):]
    for before, after in (
        ("range(32, 37)", "range(32, 38)"),
        ("R10.49.36까지", "R10.49.37까지"),
        ("semester-r10.49.{start}-r10.49.37", "publication-r10.49.{start}-r10.49.38"),
        ("R10.49.32~37", "R10.49.32~38"),
        ("end != 37", "end != 38"),
        ("R10.49.37로만", "R10.49.38로만"),
    ):
        rules = replace_once(rules, before, after)
    head = replace_once(head, "32–36 to R10.49.37", "32–37 to R10.49.38")
    return (head + f"RELEASES = {RELEASES!r}\nPAYLOADS = {PAYLOADS!r}\n\n\n" + rules).encode()
