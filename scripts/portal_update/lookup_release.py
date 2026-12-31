"""R10.49.63 · Read-only IDE receipt confirmation for an installed .62 trial."""
from . import receipt_release as previous

VERSION = "R10.49.63"
TRANSITION = "portal-r10.49.62-r10.49.63"
REVERSE = "portal-r10.49.63-r10.49.62"
ARCHIVES = {
    "standard": "75c2676191de56bd37830be504fbfdd39cb466f5686a98a3e2b6a4d950c645e6",
    "google": "161dc4e3e9163261f3caea593c9d88cb02ff861190365378769e4104cfe6fb05",
}
WHEEL = "377cdf8d28567c2358cbab26f5f0b45a191dab37b109a9301b00b7a0c7cd5bc4"
ARCHIVE_MANIFESTS = {
    "standard": "32c7366b3169188edb7c29bd629a4ffd8261103d8f09444017a5693a891e7c10",
    "google": "f40de81662089c409436756ea22f595630bfa78dc52d49f7f8eb158b70671d13",
}
MANIFESTS = {
    "standard": "da850dfcf51f0afd34dd5314b3aa463dd239fb98086c4bda278d432a35fcf759",
    "google": "3812b5e87ba75e53d943611739998086e042d806ed9e9e3d62ba8a89f3af0afa",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 62},
    "773bb5cd97f709571f9831f9b7b3fafe21ee4eacf7604d0e7c5edab9e6a181fe": ("standard", 63),
    "c3c4e0600039b3fb109c837a61ed74fd8b682f9d22790aee9bb30aa859bdcaaf": ("google", 63),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 62},
    ("standard", 63): "f06afe3c8b8e699b3e5c4c347de72de56fcbcb593b33cfc44d6e8af7de9fb700",
    ("google", 63): "262d8ceedc475e5c0224d4d0af8f6a9ea0fb344f62537fb37cfb2640be280771",
}
# Example configuration and operator documents were identical in both archives.
EXAMPLES = {(ed, number): previous.EXAMPLES[ed, 62] for ed in ARCHIVES for number in (62, 63)}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
DELIVERIES = {UPDATE: "bbe3d1ae72665f3075378a4da707b1ef2d6402d4c3630ef173d222e04bfb1513"}
