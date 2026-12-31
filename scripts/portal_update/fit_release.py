"""R10.49.54 · one reviewed step, retaining the previous release as a rollback target."""
from . import access_release as previous

VERSION = "R10.49.54"
TRANSITION = "portal-r10.49.53-r10.49.54"
REVERSE = "portal-r10.49.54-r10.49.53"
ARCHIVES = {
    "standard": "dcb68cf6a04ab177af70b7649921e740ed7e07855e53b67e406c04fbf0e223c9",
    "google": "48d657ee944063c94b3ae0b94b79dbe9cad3c83c9c72d30b38892f27b32c9556",
}
WHEEL = "ef35b624498c6954e1161f0ea0bba9a5675d02d9b298411a9f0aaadd81d8d073"
MANIFESTS = {
    "standard": "82d5b017253cc383f7c70c66d59c76de48cab9330daa5a5221c78d7c022f6cf6",
    "google": "c835ae2278af329b4ac4d7978b249d299ea8d2009468b286d9705b48bd254e65",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 53},
    "7cf337466c50ad036b2f0aa7ca1e74a220d7e9651549870fc6257d60bdf2f866": ("standard", 54),
    "59666509883d545a868cbf509b59e479a775b33c66a04b89a1e09f50f268e44f": ("google", 54),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 53},
    ("standard", 54): "2b5297b51ba69e5409e307ee1516f3df28f084a95581d6dc95c2aa9c0c6efc6b",
    ("google", 54): "540bd758287c853343b14943c22fc4f5cedb3bdc899802f3ea7ffaf74a477bb8",
}
EXAMPLES = {(ed, number): previous.EXAMPLES[ed, 53] for ed in ARCHIVES for number in (53, 54)}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
INTAKE_MANIFEST_PIN = "b5727e57e590384d8971572a7b28717eb77aebfcb2388e18c7fe309dc4042895"
REBUILD_PIN = "e4848a416c892ad78f00d512e50bb20b94c90de37bbcdceeaa4b2707d441b4d6"
OPERATOR_ZIP_PIN = "dd06fd25df17c30c130ccad4b21bb32e6956c926d92bc38a098d3338c062f7e6"
SUMS_PIN = "53c20f1b138c4218482dc95241495f5f4fdd8cc92061d00511a197a9a8ee97de"
SETUP_PIN = "665e6da2aa3a1cabd430a51ecd6a5360804f739ee55d6ce9f57c774a90215d39"
OPERATIONS_PIN = "118d454eed545470ef835856c74b0948fe5e786ba8af822a9c4b7b848c18a891"
DELIVERY_PIN = "0cba2f751bf998802a8d2cc778fcdbd8ffe372e2ac82fd8d38ab068e82e986c9"
DELIVERIES = {
    f"Autograde-Server-{VERSION}-google-macos-arm64.zip": "098d17ff69adf37534ea6389bd50022f25e040f8682bc17d6545deb6bd75d354",
    f"Autograde-Server-{VERSION}-google-ubuntu-amd64.zip": "dcc47d4a7a343d6bd19127356726ae29a9a02f3e3bec27750a23a02fcdac2998",
    f"Autograde-Server-{VERSION}-google-ubuntu-arm64.zip": "c7a93e143501a740a88f5cd162ec7ca6663962a4734f896ce8e14e43ac215c8b",
    f"Autograde-Server-{VERSION}-standard-macos-arm64.zip": "785d57968a5cb0377b268b858739e48203b6482e715e2d4d285ff564cf966472",
    f"Autograde-Server-{VERSION}-standard-ubuntu-amd64.zip": "51f3f6262c5c13f9567eded0b20456fd59fde0ce27c35e66eed7fe999f304178",
    f"Autograde-Server-{VERSION}-standard-ubuntu-arm64.zip": "2075be5e8ad36e0c5c5ee6e66515095d16a9f30855aad437f7c87077995de67c",
    UPDATE: "07343ce64fdd20bcc3618c5884d428b647656aff55aaf8176fab231079cba59b",
}
