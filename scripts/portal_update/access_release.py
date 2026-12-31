"""R10.49.53 web-only update, bound to the two matching .52 installations."""
from . import menu_release as previous

VERSION = "R10.49.53"
TRANSITION = "portal-r10.49.52-r10.49.53"
REVERSE = "portal-r10.49.53-r10.49.52"
SUMS_PIN = "dd89e61879cc1c468b903261f41bc4f1f550cc67bae68164d24b9ed5b1562a44"
SETUP_PIN = "0f97c010653557bebfca79761c5eaa754107223c8007fb5a26343163f0533b95"
OPERATIONS_PIN = "a2d0722aea106b6df4f91177d8309bc1fec3998b77062888302e7071c698e679"
ARCHIVES = {
    "standard": "0a5e8d9e64710f3915e136cb081d8d4a6a048b174dbeef62b1e46cd9ff51255d",
    "google": "6b26def385ff084c29b8828c5d3225ef95ebaefc67d3b49a5f7f314a94a0a4c1",
}
WHEEL = previous.WHEEL
MANIFESTS = {
    "standard": "c68a1dc8d4e7307119f2a1b61c47db1dd454b3314168eaa48a1603acc0dc6e50",
    "google": "3d80b4ee46cf74cfaee0b1d698d28d88b8805994479b33021dd46138bcdf02e3",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 52},
    "ad2e25d167e27a6cc2681c0df007066fb2537f1cf79f5153f336bffb3c732c25": ("standard", 53),
    "42b8edb52e91b8b6f99adf4259f5fff2c824fd153e026ebc5f2074dd3ec5409e": ("google", 53),
}
# The entire web source manifest changes. The data model, server payload
# and example configuration do not. Neither can identify the new UI alone.
PAYLOADS = {(ed, number): previous.PAYLOADS[ed, 52] for ed in ARCHIVES for number in (52, 53)}
EXAMPLES = {(ed, number): previous.EXAMPLES[ed, 52] for ed in ARCHIVES for number in (52, 53)}

# Pinned outside the transfer directory. The offline guest imports this module
# without the packaging scripts or the receipt files in docs/testing.
DELIVERY_PIN = "6dec2bb8107b48c22c8b7fb28a9f7e3e319cafc8df21b0fb3206ed40215eac35"
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
DELIVERIES = {
    f"Autograde-Server-{VERSION}-standard-macos-arm64.zip": "c530bf27274a7160759b824ebf9877b49ad2d05f11ccfd0d222add94cd54b612",
    f"Autograde-Server-{VERSION}-standard-ubuntu-amd64.zip": "ed5e6e5a906f15e00caf35ee1a7621b2d6b59ce7198dd508a138f0cd968b2c57",
    f"Autograde-Server-{VERSION}-standard-ubuntu-arm64.zip": "16ea8b6cb6f3f8dce6e22e11b68e3d1b4b293c2961f699dee2dde383f79d4bde",
    f"Autograde-Server-{VERSION}-google-macos-arm64.zip": "3a955b026479046050c48bcc6c871620427d3d7bf1d677f01efb2ae9758c4281",
    f"Autograde-Server-{VERSION}-google-ubuntu-amd64.zip": "aaf64431dc430d70fa5d5f25c27f0a04c8633646ba3373fb1366f14efaf078ed",
    f"Autograde-Server-{VERSION}-google-ubuntu-arm64.zip": "d22334b95c895e2d69a9b197f6276685d61ce3358ca1c14c87f7d53be21de051",
    UPDATE: "6bbfbab22bc9372856997e8a7dfb5d37ab9ed4912fad5d236b3fd3c4be1526e7",
}
