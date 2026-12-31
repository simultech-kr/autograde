"""Reviewed server identities for the .46 to .47 offline portal update."""
VERSION = "R10.49.47"
TRANSITION = "portal-r10.49.46-r10.49.47"
ARCHIVES = {
    "standard": "1134fe3d9aa662795943a47bfca6edfbe95e9067460bc92c3c32b66a0ac14217",
    "google": "0b98252089fa1a788d77adc7b0972619cbf75e7ccf865a968661cc69907ef26e",
}
OPERATORS = {
    "standard": "8af20338e72eed3e6daa53b92dce4b0f1f0b4ceaa8ba6e1e57f62502dbebabcb",
    "google": "23bd05535cc909e940e0f4d074176d2863332d95c591494f80c8a274d80a34fb",
}
# Canonical manifest digests (not the digest of a pretty-printed JSON file).
RELEASES = {
    "25de1044cc501ac11265360c31d27a4b1a32c2102b34ea587bdf961fea4e915c": ("standard", 46),
    "5cb56b35a727d9791a0d49da8a10acf7ef093be56f7500f14743b9610e9e379d": ("google", 46),
    "89f7a61f2585f93d14895e5a1a4f073ae506a6f5e0f431fb9548d4340b69dd77": ("standard", 47),
    "ee611edc18cc7da34f2d8e5400cee5cd8d108ebec8aa61c319568013081dd567": ("google", 47),
}
PAYLOADS = {
    ("standard", 46): "5e6541afa420fa8be7666844a8731b75cb7a9da20d46f496350ea521ba3001c2",
    ("google", 46): "7a34ff99a8e4ec9f4fa691bfd6be4eb3ad7b1f34474ec7c7552f3931732006bf",
    ("standard", 47): "51b084e515b74df381d02e35dc0fbf8b9b508ecdf46a378e08246968b74415fd",
    ("google", 47): "758bcb84d75f20de00c4b4a5e4b4fb5d78a2dc41b8413553e7cc7450cc0a7b68",
}
