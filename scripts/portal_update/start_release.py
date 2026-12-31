"""R10.49.56 · roster recovery and first official submissions, paired exclusively with .55."""
from . import account_release as previous

VERSION = "R10.49.56"
TRANSITION = "portal-r10.49.55-r10.49.56"
REVERSE = "portal-r10.49.56-r10.49.55"
ARCHIVES = {
    "standard": "f3da22aeb45bf9da12d82fa3f23090167ee85143e09d60c03f6894085ca4f664",
    "google": "1f9d8f62c50d884bacb9464c1da83e5a47f6f7581929489f7ccd8a94f922e189",
}
WHEEL = "14144e97d4b49017ab8feaa3fba1da2e4c97fd7e85b1979d04da023531e19e70"
MANIFESTS = {
    "standard": "628953f218396f7b3bd002f16676a26ac02d9af2b8a235b26b6e3a5d3ba04908",
    "google": "01755468ee6d3a9bf9674bdf0f52dbedceb288cfa70ed2b342eafa593f7bce8e",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 55},
    "9203e0116df80fc478c422789d555511da79cd53cdf65d515fcbdfcbf359bdc2": ("standard", 56),
    "0352d00098b57a3569c6831dd2b2c7e908731f7c2fc951c7d24f58ccc11a0c01": ("google", 56),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 55},
    ("standard", 56): "3e9471f9c6e3caf32003617a0832aadbf4cc1414409c1cfc837f14cb1269bbb0",
    ("google", 56): "79d7a8cf0d095cebcb7cd17b5cae4a423a107fad29f5eb01f878a40cf852d19e",
}
EXAMPLES = {
    **{pair: pin for pair, pin in previous.EXAMPLES.items() if pair[1] == 55},
    ("standard", 56): "ae3e07fcf43ae25587c06308ad165234cc5c492230cde5b1ce5d5b39d82683a6",
    ("google", 56): "e55043beb9f307d2e150238a616ddf127b9a9a06235317b2ed6fa8dfa0108e1c",
}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
SUMS_PIN = "2f319a00e80b2676a421c0ab086ba5c0c40757c5343014b7527c3a94b5850475"
SETUP_PIN = "9846779cd2905b122c9bc4bc673c2563c22234e7e4c9fc8d527240f64f256771"
OPERATIONS_PIN = "13b08cc5b1637cb30b0dfc28a2d49468672394250ac6950a25fd2c9977de4c25"
DELIVERY_PIN = "ee483bdc3cd5e889c22a69975622addec65d21398a2b710a189c8ebb51aecd1b"
DELIVERIES = {
    f"Autograde-Server-{VERSION}-google-macos-arm64.zip": "091c97ec27043a55a8eb0dbeb8a9b1f0fca9a6bf6b0232cd5fe6ae8707de25b8",
    f"Autograde-Server-{VERSION}-google-ubuntu-amd64.zip": "21da464c55ab76d3eab214c1bb7f27d0ea79bc236d52885270e12f103e7d3239",
    f"Autograde-Server-{VERSION}-google-ubuntu-arm64.zip": "780b1ff535289b66554df5e7cc4ac6d21b9bac609dc8a755ddc7007d0b524a4d",
    f"Autograde-Server-{VERSION}-standard-macos-arm64.zip": "bb66a2c5b6e08c4ca1a316b1b5e97589914296ee1cff792868d8deaa270d79d0",
    f"Autograde-Server-{VERSION}-standard-ubuntu-amd64.zip": "3f57c91d860532dcb76fccdda7768dbbc8931052788991ad5188ae07d4723d3e",
    f"Autograde-Server-{VERSION}-standard-ubuntu-arm64.zip": "39887fb060fa65fc860516623fb6e154a0ab688cffdf67778f2a2760c79c3882",
    UPDATE: "984e550494ba5138b61a5f1457d4b3d5bf555a5aabbb543a3106c992e5b0814e",
}
INTAKE_MANIFEST_PIN = "d1aa5030eabf99ad07a937ab863be28f67c06bcedb4558de73a39ba9a1da02da"
OPERATOR_ZIP_PIN = "303dc3d4943dab8ca43faa761ddff75b816c8a544753385c97501dc813b8145b"
REBUILD_PIN = "323f7118146303fc2cb58486eb504aeeb1b6d807b0efd0f675b82519d02ff2ae"
