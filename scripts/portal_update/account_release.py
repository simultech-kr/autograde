"""R10.49.55 · teacher sign-in and section audit, paired exclusively with .54."""
from . import fit_release as previous

VERSION = "R10.49.55"
TRANSITION = "portal-r10.49.54-r10.49.55"
REVERSE = "portal-r10.49.55-r10.49.54"
ARCHIVES = {
    "standard": "e642de1a92ba669431bd4fa556ac0fe7256bf9f2238fab655743e92491eed6fb",
    "google": "b68986840bcd561111d700bb2e0734a35d037d1574bbf6b1225118921e0c265e",
}
WHEEL = "85384c7356c166057a22510a68eaa289e5a020784a188868fd610fe15571e7dd"
MANIFESTS = {
    "standard": "274edd630670338118e080e95048b8d3ec65a2572ad3722954004ba0a4f1f082",
    "google": "502c309b958f9cc8348afa9e80b4461fde082dc73e397ac2b4f5fa65fa6ab6da",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 54},
    "c1340afb8875e3731c25a52c332baad96b8e07dfc0c66f5e1df9864b54a7202e": ("standard", 55),
    "55fc4d6e8d69c78bd3f23ca5462afe4158f6a88f91d7cc8a31a411118c857249": ("google", 55),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 54},
    ("standard", 55): "048238121263c8840f446b46a3003c663f89ea2701b6968b51ee1828807cd56d",
    ("google", 55): "e9bb7804b52e8100981576a1cac13cf53fc402816818f086fc57a42378c197c1",
}
EXAMPLES = {
    **{pair: pin for pair, pin in previous.EXAMPLES.items() if pair[1] == 54},
    ("standard", 55): "ae3e07fcf43ae25587c06308ad165234cc5c492230cde5b1ce5d5b39d82683a6",
    ("google", 55): "e55043beb9f307d2e150238a616ddf127b9a9a06235317b2ed6fa8dfa0108e1c",
}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
INTAKE_MANIFEST_PIN = "701138d54830ae4d29732d863beefdc8303427cad3b10ce24a5ee0257eca2f9a"
REBUILD_PIN = "65b47689b992b8b131cd1e9df785883fde3de0318e3c55c13c6ed45404c3316f"
OPERATOR_ZIP_PIN = "e15d8c8197f4be7037d471f169b8c60101c19240f7f9055771a1bb98aaa53e44"
SUMS_PIN = "b2edac6a48509618cd0f48f3216ebfb5ae221dc1658192b4d6f0da07c0e84c7a"
SETUP_PIN = "ab899fece1ee4b9e9a95eaeed14692ca9cbb2befa6699ed398999bad4158466f"
OPERATIONS_PIN = "4bde747b039f3e07ecffb6dff6d97f05cbac0c3f620d00eda6af6b2895d83db7"
DELIVERY_PIN = "01b2a3c0093d7239e74b355cff3cf78e12ec0a35a3cc8d63fda60abe3a0822a1"
DELIVERIES = {
    f"Autograde-Server-{VERSION}-google-macos-arm64.zip": "5d840748762f7d22b8d25c0312172bdcd831c7af5f6cf7d0196ba6592942f0e1",
    f"Autograde-Server-{VERSION}-google-ubuntu-amd64.zip": "cb37b6492280e6035f93dd2d0c8bfc5932eca3ce9519b3cfe7f16428a9dd8cc3",
    f"Autograde-Server-{VERSION}-google-ubuntu-arm64.zip": "cfae0b320b2edb77cad477d084e9b1613ec1ede074800e8fde4f8d056379d57e",
    f"Autograde-Server-{VERSION}-standard-macos-arm64.zip": "56006ca0f320f40567c2790a1118813e6c2de6f2ef67721589fca02ea5a470c2",
    f"Autograde-Server-{VERSION}-standard-ubuntu-amd64.zip": "8d5d1d4160f63408b7289d1e84011d6c33c62840e37d00a18a43e0e69fe09a21",
    f"Autograde-Server-{VERSION}-standard-ubuntu-arm64.zip": "759811f4df8c829c0357a7244bbc1b2039977468c357ea5a47016f5ce0bf0b15",
    UPDATE: "b7263b754090bcae89c636d6e12e64d2f47700f2ed7262526ecc297788c20aa6",
}
