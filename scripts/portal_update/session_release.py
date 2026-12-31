"""R10.49.57 · Personal faculty sessions and shared-seat protection."""
from . import start_release as previous

VERSION = "R10.49.57"
TRANSITION = "portal-r10.49.56-r10.49.57"
REVERSE = "portal-r10.49.57-r10.49.56"
ARCHIVES = {
    "standard": "2b4838c8753399adae028257d14ceb00569b2871fc0644cb57d95e5f7ed3c7e0",
    "google": "6fb7a3dbd85d0a0968dc43908b761aac7e65a5a8fe71d8c7945c82e461024b61",
}
WHEEL = "f4bd07e24471381188fe0d69833d6934b9a99d5eadfd606f315c36ab8f80cfb0"
MANIFESTS = {
    "standard": "0a25dea997089cdf1c4c5a5a87797ecad3fc2b0348409a11a4cb3f37500f2b8c",
    "google": "195fa6300be2c293e79f336c01a9ead78e9506ea7f38b9a968dd0800ed41af07",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 56},
    "bc586ee3817bc9320aeafc5163c696fe956aab80391c97699bd5f92cef47cf1a": ("standard", 57),
    "4fd38f320c685aeef4fb9c6c21815b64903228d0b460fbbba7897cf50dc18e75": ("google", 57),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 56},
    ("standard", 57): "a64941ef0e0cf744ba938008bb360f0973b6f3387e4d9a5a32f8218a803e9243",
    ("google", 57): "04bafaaf9c5b7e90e356ca4480ad0f6fa175e3e1b419e618d8b2be36ed6752d0",
}
EXAMPLES = {
    **{pair: pin for pair, pin in previous.EXAMPLES.items() if pair[1] == 56},
    ("standard", 57): "ec147e73218826c6042168b45e28d62431e000858661c5fc56ca4be524835a35",
    ("google", 57): "a1b6fada78412e188990f207a52412f9fa3b373a67b07b219f7ce5fd5a34b5bf",
}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
SUMS_PIN = "2bc3318b49ae80c6645aba9abae3900ce8cdf1f02b6a68815588a51cbc7ac5c5"
SETUP_PIN = "d94a0a5464aaa50d7c24a2d0c00b0b2f00356a9287ca5f7126a6f132eef71d91"
OPERATIONS_PIN = "2426c115a1c95d195529661f7cc006be715c011571697494f5b589ab77a63f72"
DELIVERY_PIN = "1f43b0e463cf302291d6d49667c1547946972e49d907c49b0a145b9ce6720b6e"
DELIVERIES = {
    f"Autograde-Server-{VERSION}-google-macos-arm64.zip": "88cfb20a607a8a43c0ad52f0e709eda9d1412aa1778fd888728ee0c4c960b11d",
    f"Autograde-Server-{VERSION}-google-ubuntu-amd64.zip": "a8195e707f30056d2f1a0e2cef6acc6392a42bd54a47a60e7d362dfefd78ce49",
    f"Autograde-Server-{VERSION}-google-ubuntu-arm64.zip": "db2b7473cb58a5aaae4f030861e34f9d4bbd60c0a99cb9aa78f33b437615baf3",
    f"Autograde-Server-{VERSION}-standard-macos-arm64.zip": "229c4cf9a4d53bee591d3d62271746d4e57925cca57dcc687c5446474efe9692",
    f"Autograde-Server-{VERSION}-standard-ubuntu-amd64.zip": "cc2121b106937d82a191e5bc8f3721b89de19d9f20878d94909a41319761aae5",
    f"Autograde-Server-{VERSION}-standard-ubuntu-arm64.zip": "fa79bce0ee59d8f61b6228b01c29894a6d577b0aea766ba8f01d5128dd11ec51",
    UPDATE: "cdb2ee93fcb662a130ce3a267c739d3e2b3b8f0ac85af88771ee0f975167cc8f",
}
INTAKE_MANIFEST_PIN = "3024016b73c5af94da84fd1255e516a1347a13f4235033b184918c40d9066196"
OPERATOR_ZIP_PIN = "ef4b9ad89b6bbb00107d3747baeb6ae1314a0d87bbc203e3ac63aa84778b7d34"
REBUILD_PIN = "e70ca19162250d21b3576268ac992a20b8979c6be269ab1dd973daa7b7a0e1b9"
