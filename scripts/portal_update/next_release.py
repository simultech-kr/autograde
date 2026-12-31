"""R10.49.47 to .48 only. The two original .47 archives remain immutable."""
from . import release as previous

VERSION = "R10.49.48"
TRANSITION = "portal-r10.49.47-r10.49.48"
ARCHIVES = {
    "standard": "38ee9d0f4db1630770e36e826a67dd218b5f21c2fca438e3ae47a115cb82f917",
    "google": "e098544f463f53faeb90993f61cc5854d65f5001686bf635674881fcb8c55429",
}
OPERATORS = {
    "standard": "19008657441a5b078cc30b40b029fb4a70b933d511db3ddba79d7d582b3a6ba7",
    "google": "fb9896bb4bba0cb1f0e1eee823c28f140d91e8547bcbd3fc62b55fdc9db51baa",
}
# Always bind the canonical source manifest AND the installed server payload.
RELEASES = {
    **{pin: item for pin, item in previous.RELEASES.items() if item[1] == 47},
    "48e39be48f7f0262937dd4c9aabce838536733853fb16a1d557a8b647f037e61": ("standard", 48),
    "46fc2ca683f00ee68910310ba875a48794b48b037d3a851032bc1b0e3dc855c4": ("google", 48),
}
PAYLOADS = {
    **{item: pin for item, pin in previous.PAYLOADS.items() if item[1] == 47},
    ("standard", 48): "8c432462d9b107be91bca4f47a3f7f6335871f520fb03968db1370163f83ac12",
    ("google", 48): "3ad1acb04a2db98f7a5026d09c96aa0cf6f249b30e2088e9477d593cd5692980",
}
