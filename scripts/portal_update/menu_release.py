"""R10.49.52 navigation trial and its one reviewed predecessor."""
from . import ops_release as previous

VERSION = "R10.49.52"
TRANSITION = "portal-r10.49.51-r10.49.52"
REVERSE = "portal-r10.49.52-r10.49.51"
OPERATIONS_PIN = "e7feb4e9302131edf674aa241774d31d9212037dbc4c07613d5cd5ff94fc7e30"
SETUP_PIN = "a3c4a1896bc4ddabb83bb23ae479fd6462b4dfb742b1f4e22f00a1573ef89aae"
SUMS_PIN = "b003104b471fef41c6074349523a494c598c9917babb4c8ecd428ab709f79480"
ARCHIVES = {
    "standard": "4a82399a771496a7a44f22b0a26bc4e01abe3f3cb626de4d587e8cbb1c12cf0c",
    "google": "d83355e4de896d7e65ad2cdb8d4319d136f671c591e50fc0f6de5b8c25aa40ca",
}
WHEEL = "8e9c11caafc101cbbd5fca4d9c3ace9cc691806ccfd296d0e600beafdcf211da"
# Installation identity hashes use the deployment service's canonical JSON.
MANIFESTS = {
    "standard": "4efda62b007c9d2a7353ad45bd6efc30e44a6764f7e4aab7a18b0c92db02104d",
    "google": "7de7423f75eaa8c36e745cf88e0e856d1c83d3035cad1aa8de79ae1c50ca34de",
}
# Upgrade compatibility separately hashes compact JSON.
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 51},
    "6cfb78d178e53f45e4e0ce616f71ff546b5f910e7133e984f0db36c8b36ca806": ("standard", 52),
    "7d05527daa36c723bbea46d467c7227db78d6c4289eb12ac4203d4b2faf73675": ("google", 52),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 51},
    ("standard", 52): "dcac6c90f17c967cf420c96d13c2cc8ff56377509806b633483339d8024930df",
    ("google", 52): "30fe0c9b21ebb0154984803bbf0d812c0be1a42b468acb49108a74801362eff0",
}
EXAMPLES = {
    **{pair: pin for pair, pin in previous.EXAMPLES.items() if pair[1] == 51},
    ("standard", 52): "7e8decfd85778a719622588f8242ea181618cbbcb2e16c57b240fddf400ecb0f",
    ("google", 52): "8a8efa8ec64ebcb96b8ed0f9c1fe0f34b96fac616fb6013c41394df076ad4c76",
}
