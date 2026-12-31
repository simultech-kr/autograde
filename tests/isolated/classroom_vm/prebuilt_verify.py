"""Verify two prebuilt Ubuntu classroom boots without accepting old Node 24 evidence."""
from types import MappingProxyType

from check_field_trial import _private_module
from first_class_payload import operations, recovery
from scripts.first_class_receiving import profiles

NODE = "v26.15.1"
GUEST = f"[guest] Ubuntu 24.04 x86_64 linux/amd64 {NODE} systemd lo 2"
WEB_PINS = MappingProxyType({
    "standard": "da5b4d341821dd4472c4416dca2d31198e3a1da1227c805289f83a8b15034677",
    "google": "b76f9c7f6db919ace675763c1955b71e3ce822853967ee321b959dab0a525d42",
})
_SCRIPTS = frozenset({
    operations.SERVICE, operations.TOOL, "portal_boot.py", recovery.SETUP, recovery.NAME,
    "boot_candidate.py", "offline_install_guest.py", "first_class_lesson.py", "demo_python_class.py",
    "first_class_publications.py", "institution_capacity.py", "institution_capacity_export.py",
    "python_class_load.py", "seat_publications.py", "controller.py",
})

# Use the same closed event and recovery protocol. Only this private parser
# consumes the new guest header. Never rewrite a supplied transcript.
_protocol = _private_module("first_x86_verify")
_protocol._check(_protocol.GUEST == "[guest] Ubuntu 24.04 x86_64 linux/amd64 v24.18.0 systemd lo 2")
_protocol.GUEST = GUEST
compact = _protocol.compact
decode = _protocol.decode


def verify(edition, evidence, inputs):
    """Bind both boots to the six original files and the approved prebuilt tool."""
    _protocol._check(type(edition) is str and edition in WEB_PINS and type(inputs) is list and len(inputs) == 2)
    expected = dict(profiles()[edition + "-amd64"]["members"])
    expected["Autograde-Web.pyz"] = WEB_PINS[edition]
    for pins in inputs:
        _protocol._check(type(pins) is dict and pins.keys() == _SCRIPTS | expected.keys()
                         and all(pins[key] == digest for key, digest in expected.items()))
    result = _protocol.verify(edition, evidence, inputs)
    # The earlier summary uses a literal version. Use the exact header checked
    # on both independent boots, preserving all evidence and approval flags.
    _protocol._check(result["node"] == "v24.18.0" and result["production_approved"] is False
                     and all(row["serial"].splitlines()[2] == GUEST for row in result["evidence"]))
    return dict(result, node=NODE)
