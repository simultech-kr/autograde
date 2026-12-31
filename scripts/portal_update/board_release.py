"""R10.49.58 · Classroom operations and student navigation."""
from . import session_release as previous

VERSION = "R10.49.58"
TRANSITION = "portal-r10.49.57-r10.49.58"
REVERSE = "portal-r10.49.58-r10.49.57"
ARCHIVES = {
    "standard": "911a940ced2a1ff1ef06b0b785f09aef38082936bc8fcee1ea7f17ac80f8955f",
    "google": "e0b1337148d2f8b082665d9e23f01adcc10466863a410eb3b9a4bf240eac6311",
}
WHEEL = "fb13b40294a8e477bedf504c7aa79f893fb55506211d412e5362d33be2290f2a"
MANIFESTS = {
    "standard": "6e279fe1bb49109950e21028053e454d69e09de92fa743e29165948fcd029c95",
    "google": "ad03f0360f0041efe3590db8fa5069868dee99c96e070342196935cdaf7d0065",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 57},
    "b649b89be8d7318e5827513d68a90638b67a2c57e3bd08358902b85f4a5b7476": ("standard", 58),
    "5627face8871b8e28fcf7e7703e445f56e605bb42128e038492524424b6a1021": ("google", 58),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 57},
    ("standard", 58): "45393cc0dea4a6d761bc64134af12be01fdb156b379b9bca19c3eca04cef73bd",
    ("google", 58): "7c5a13c081e85f7ee3570762effb06daff5639d17759dde8d2c30cb838269c0b",
}
EXAMPLES = {
    **{pair: pin for pair, pin in previous.EXAMPLES.items() if pair[1] == 57},
    ("standard", 58): "ab2b0efe057c6adf04bc1f709ed1fffcf58bd0491c8e0ed74ecac754f3ce324a",
    ("google", 58): "fc8dd688d8c31011e6167f578f3515cce97d5f9056ade827760095997edaf567",
}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
SUMS_PIN = "794686b46bd609566e92604d23c2488c0ff5617aa38feb799a0d1a782ddd9c6a"
SETUP_PIN = "d4bc6e6d9329fc25c3876a8a99345813a975bec13d5151598b8c070f0fc89f96"
OPERATIONS_PIN = "22bbab1fb56caa833de8f4ea5e3af6a1a64c390b1643901320578032596f84ea"
DELIVERY_PIN = "9e682f5083a1fbdee17ef03cb85efc611f5635f4e736c5f9d0fe35e4ee18755e"
DELIVERIES = {
    f"Autograde-Server-{VERSION}-google-macos-arm64.zip": "0f68e79831235e31308626f7fde01238bd12ec9248061af8de5ac5cbc8940585",
    f"Autograde-Server-{VERSION}-google-ubuntu-amd64.zip": "169596ec30e3e1e75536d46726b7bce6044056841b67b956bb28d2199358d19e",
    f"Autograde-Server-{VERSION}-google-ubuntu-arm64.zip": "be01e7f67d86ec1ce1f52321714c1f7d489eacf1f13f463dfb851f3e2efc8f1f",
    f"Autograde-Server-{VERSION}-standard-macos-arm64.zip": "52953b25666450862842fabccde2613661f9fed6e7815e9e8bdaa46c24e4985d",
    f"Autograde-Server-{VERSION}-standard-ubuntu-amd64.zip": "48353d49d0fd513a09936443d2ec062496c58da3e9ac873783feaf1056f95228",
    f"Autograde-Server-{VERSION}-standard-ubuntu-arm64.zip": "c8cf666bcb9efb76a1048f8dac007106a74b2ee98c26697ec6fee8b5858c8c69",
    UPDATE: "f69adbfee34b7759b54757e9291602058b644b855811146695e634f1159ffed0",
}
INTAKE_MANIFEST_PIN = "6146bce87da8a68d7352ba753ba53a28c70331a914e8de0f37356fe8461ff646"
OPERATOR_ZIP_PIN = "355d2742c92c502cc55881277906fa15c2e415856b99ec6bef96dbcf8d6da590"
REBUILD_PIN = "ab295d370b2ada84357c0d6498b9bc488cd7044a6350ca406a85d493fb2e6716"
