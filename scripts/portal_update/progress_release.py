"""Reviewed synthetic snapshots. Local ordinals are only keys within this pair."""

COMMITS = {
    1: "58b007f9d7f68167ac81d7e3ef2629f42e02e8e3",
    2: "98d4db2c08589bce33d7154c1010dac491bd88f7",
}
TRANSITION = "progress-58b007f9d7f6-98d4db2c0858"
REVERSE = "progress-98d4db2c0858-58b007f9d7f6"
# Canonical JSON of the installation inventory, not the on-disk JSON digest.
RELEASES = {
    "09cbf0c4976af584882d923bd35f9c29e26349427b2547b2770574c0e4ba6acc": ("standard", 1),
    "1011cfaecf7e540cd9f72770670bdd2e4a67cb052406e5e415c747148f9dee42": ("google", 1),
    "547849bd9ded744cf6680dd247ced4446994de13307272d392e88c995cedbf90": ("standard", 2),
    "f161888b786f15a2c14ac049788cce8be6403d8abf3951f45fc3918c883a2007": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "63d888909d171d0f7be9dbef27c6dab8c21602160efdc9ac8d10df2e270056bd",
    ("google", 1): "a1c2c4b2b252a499433bb9eb20449a3650a7ed757c033538c8ead1b4ad30630f",
    ("standard", 2): "a7770805c2a7df344dea90c1c197a65aca31ad9345b27760df48b821c6924951",
    ("google", 2): "ab6256f6b565425fcdabe5089e153bbfe8e954bbf9791a0eec62e5a2526f40b8",
}
EXAMPLES = {(edition, version): digest for version in COMMITS for edition, digest in (
    ("standard", "adcb0395d882b2f1305aead4138c309b1666c2bbc49e0d3e4d87c07c34c7cb9b"),
    ("google", "2e5d24cda2767bef393c82c7e89dac2d0ea6908fbf0b4fb83faee281c8ec9f53"),
)}
INSTALLERS = {
    ("standard", 1): "2a15852f498f302b6815ecf8a63593a1aac9be08599440256dca8c1decc4bc71",
    ("google", 1): "8fcca8ba4976dd5ccc510d8aad50a917fa1a2680e8f139669613cf6adc008815",
    ("standard", 2): "2c33fa342780ee21a0d323768e593723ffb7ca241b009ab6b4a1e56a03c84c3a",
    ("google", 2): "e701703e5cda3dd10e4b469e1f8500a2958c1fcf913c8794fe2369139cf3377c",
}
ARCHIVES = {
    "standard": "954dbb7f6eee72643843bb59d3bcff8def6e8c4dd08febdc767506f342690a16",
    "google": "932ab3ebde63f1a76c74f7c00652b9b6c66bb4602ac004e175c2c1d3b813cd87",
}
