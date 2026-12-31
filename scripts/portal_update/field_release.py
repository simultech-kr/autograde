"""R10.49.60 · Session turnover, fair grading, report recovery and operational checks."""
from . import refresh_release as previous

VERSION = "R10.49.60"
TRANSITION = "portal-r10.49.59-r10.49.60"
REVERSE = "portal-r10.49.60-r10.49.59"
ARCHIVES = {
    "standard": "98caa14499818fdbb55bd24e2926bd1c3c0bee52abae633ac52838118f65e835",
    "google": "7c275277bb39068fef8b779e92cfd42268683f5ca7cc2742d77756defa8843e6",
}
WHEEL = "57915cf5efa078cac098c0528c05c4bbea4bc438a245ed57eb8e1a823575fa36"
MANIFESTS = {
    "standard": "2a8da8ea22b686466131086593669b632b5b27ed80b2b074ff55bc4d78d6ebd2",
    "google": "2026b6662f998a524e68d313bdb7088cb38577507ba93c6cc523cd47f53119b1",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 59},
    "1d757e15b728f1f3d83fcf0e7ecfca0e1f01b69871aee7ed1a48e766134b0cb4": ("standard", 60),
    "984496115af9a655420ca8834f07951703c5da34e4967cbb5f7cbb4687bd238d": ("google", 60),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 59},
    ("standard", 60): "952d1159bc324a986d7a9f4187b3f9aa3c8d21e79110a15d5435815971db9791",
    ("google", 60): "a0c208f7fd1ed9992090f8fc07bd21eb6237dec78f49628fd8fcb1093fe61010",
}
EXAMPLES = {
    **{pair: pin for pair, pin in previous.EXAMPLES.items() if pair[1] == 59},
    ("standard", 60): "bacac0d499baea512c06510513706dc68c931090a98782ce99e101ea53564f91",
    ("google", 60): "31f250e0f432e4dc6960823c6d10960525eff939317649e3c9921acc4c9fb921",
}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
SUMS_PIN = "d9f29660b2c9a5a3a96143e040b50d9269e1c546fd01e80aa5ce8edf0116967b"
SETUP_PIN = "cb24cc7be6d1473fd7bb45f0c9c2ad3c8d584d87cc89ae46bb953236f53c5460"
OPERATIONS_PIN = "a0e7a6b4a528100c690e7bac1f0278857f6b03d4c38a4cc34a9733804b0d78b5"
DELIVERY_PIN = "e6ddc98ed1bda4ee15f753f0ada0ac24069f835e726c7da6f8af9841661c76ac"
DELIVERIES = {
    f"Autograde-Server-{VERSION}-google-macos-arm64.zip": "f9385dd70b5deecf7ae5c42561819ea1201ebd64b8594b3d0528ea3a6f86d976",
    f"Autograde-Server-{VERSION}-google-ubuntu-amd64.zip": "8b79efca65a9dbb402e6091a5800938453422d168b8a53c5d359a5a91cf20799",
    f"Autograde-Server-{VERSION}-google-ubuntu-arm64.zip": "7e1ce20523a35a9589de27725dda78eedbab7707792a6acd3bf8f084a333c685",
    f"Autograde-Server-{VERSION}-standard-macos-arm64.zip": "ab6616dc56333019c0186f71615ace4d3e0e26769537483730f74d3bb85d3952",
    f"Autograde-Server-{VERSION}-standard-ubuntu-amd64.zip": "bfa7403fdbb16b65e40d8d271fd0276771bc32dd762347fbe99f3b253ab47a6f",
    f"Autograde-Server-{VERSION}-standard-ubuntu-arm64.zip": "d030fa7a51235a6aecdbb34268064b0ee5250280d70325d07efed6c216b5b72b",
    UPDATE: "34fd06415a341aac91cb51d6b3feaf09428ad81cee478a0f1b09cd84d6ae1d01",
}
INTAKE_MANIFEST_PIN = "90e0450a2ae8698a0c8e37177f463b063c903d4031006fd25b929c94e3b56ffb"
OPERATOR_ZIP_PIN = "866e3b60b2a0fdd9687641c435a4553dce7558fd6fc6ba761fffd8859b6ea707"
REBUILD_PIN = "3f30a7379d1a87a870fecbcf7d747691c1c109bfcf3f164c8668d823eccdd338"
