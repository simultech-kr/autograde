"""Reviewed .49 → .50 portal handoff. Only the same edition can change in place."""
from . import lab_release as previous

VERSION = "R10.49.50"
TRANSITION = "portal-r10.49.49-r10.49.50"
ARCHIVES = {
    "standard": "bd6d468af4b74a3669421b3c0482ba15f28b45589f5c5478f5a924c0c2fc8204",
    "google": "0348132cdbced103b501889297695b404f014de3bb8d9eb6824fffe3d4a6be11",
}
OPERATORS = {
    "standard": "4776b4f10c5d256f524f15258b9d414b8dd2d19a23a66cfbce4de00691d67947",
    "google": "9148e2c79cc22c4f24f5842392576b9c9d3ff0503d19be5cde273cfe94913b5b",
}
# The outer operator ZIP, server archive, deployment tree and runtime
# fingerprint are separate checks. None substitutes for a publisher signature.
RELEASES = {
    **{pin: item for pin, item in previous.RELEASES.items() if item[1] == 49},
    "8b2b84dd1bf4c7586c0032914f433d0207e0459c7f66a031f8dfba0976f66bba": ("standard", 50),
    "d93d32ea60e3fee7c0d758e8b1fcf975871f9ddeef40b8e6adf36880e83cdf21": ("google", 50),
}
PAYLOADS = {
    **{item: pin for item, pin in previous.PAYLOADS.items() if item[1] == 49},
    ("standard", 50): "93004c7337501e0386918d47cc30872b79e3e0146b3531facd42d9b96ce00678",
    ("google", 50): "1a73f7b44fe43f514f74fd0f53993d6238636e6dbeb2b50bdebf83a4a7e9cc17",
}
