"""R10.49.59 · Student enrollment, score refresh and grading diagnostics."""
from . import board_release as previous

VERSION = "R10.49.59"
TRANSITION = "portal-r10.49.58-r10.49.59"
REVERSE = "portal-r10.49.59-r10.49.58"
ARCHIVES = {
    "standard": "654b4b081a08f33efade121403278ea91209647bf9f8cf6e385ecbbec92d81ea",
    "google": "d9603634dac2b3e81f228de1edf6ce1c880d7f264a1c36f6bcbe76aa58ed30a4",
}
WHEEL = "3c0a4143479118ec35dbb226e14fb9a69a18d465d78f3c5b5a19e8a12395aab6"
MANIFESTS = {
    "standard": "da57a9cb9e34c8e729239cb7a56efe7de9711a5d0bf518a5b210f1fb80c2d7e3",
    "google": "da876c6fecf5b625cd48896220d399bc7169cf84d39feaeaad9a942ddd5256d0",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 58},
    "1570341ffbb8652d2d8586399adb5d166a85e9864977c907d94bebc4c3d73a67": ("standard", 59),
    "644ea440515d42f018ccf3e357ce1e7339a41457a70ea0d3bab5fc337fce89eb": ("google", 59),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 58},
    ("standard", 59): "1adc39440a76acefd65e0e898980dd9ca61d836bcd76b6b7913df70d5a07078c",
    ("google", 59): "f11a0df5951e3ee770866f548105a700efdc224f7fe9994d7300d008bc4226a5",
}
EXAMPLES = {
    **{pair: pin for pair, pin in previous.EXAMPLES.items() if pair[1] == 58},
    ("standard", 59): "1a2cbfaa392a3124d39cd49b3d6437614fdfd4bfaa438b4346116c9ce2ec7d43",
    ("google", 59): "af8d94c20e3287764c724d8183a65f03997dca56fe30452290a8075e0191b974",
}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
SUMS_PIN = "38f56600d79780ecc45d98586ce2cdc0db241645d75aae29cb141e4e8a242ac8"
SETUP_PIN = "809c09bad9f78a30f3f545447a59f1958dd83629d8ff356a7050a006bfb4e290"
OPERATIONS_PIN = "c066f2622a1d15bed02548b935069e280686b8f74e0458f1a6461d1261bf2414"
DELIVERY_PIN = "77cef15bc6374289d6982e04e821df2f3546990f9c51d1a0dba61ebcf229f83a"
DELIVERIES = {
    f"Autograde-Server-{VERSION}-google-macos-arm64.zip": "04f56fe1076a710ac5b7e4c8034c697790fe44f50bc970da841e9576b90ef49d",
    f"Autograde-Server-{VERSION}-google-ubuntu-amd64.zip": "b51b35069a5479115fe6eddc0bbdea656d8ab040977ac61931113cfd268c890f",
    f"Autograde-Server-{VERSION}-google-ubuntu-arm64.zip": "eb591efed4db7efe93da4bbffe46c25c391d45f3711e1b3cc58a057b34ee1700",
    f"Autograde-Server-{VERSION}-standard-macos-arm64.zip": "9d4e45c51544f03cd46c242c1938e2079a98c59fef015a9e0e4f29cb101ba9bb",
    f"Autograde-Server-{VERSION}-standard-ubuntu-amd64.zip": "8905e47eb9f53d09f9aa22a3de7382ff02e8c0aab7a530d447558377f325dc63",
    f"Autograde-Server-{VERSION}-standard-ubuntu-arm64.zip": "ef63ee97c7e5ed7b0b4d4bd56b0a5b6fa2acc065f3660917e0262aaea93f4bcf",
    UPDATE: "1906973d9d35bced71dfbf859345d580a54af76e4c291ff7a1efb172745ce928",
}
INTAKE_MANIFEST_PIN = "7d0fc47744415e43184e08b4ac168a936d5d286fc29ef5f79c9180f3fd89b6c0"
OPERATOR_ZIP_PIN = "71b8735b8607ff2c6cdcaa31e884c27269e10ffd58d7ed43a4b80fe4b75197df"
REBUILD_PIN = "1313a2c20c1fcf5ade2ce86e2428aeb9fb9a4996ad0f7622c3704568834647eb"
