"""Verified installation inputs for the student seat update. No cross-edition transitions."""

COMMITS = {
    1: "f4ae05bfd427eeef722bf56fd221c8a52adb49fa",
    2: "2dd0e0b5835f64d295705130895dbcc20a716947",
}
TRANSITION = "seat-f4ae05bfd427-2dd0e0b5835f"
REVERSE = "seat-2dd0e0b5835f-f4ae05bfd427"
RELEASES = {
    "1272d5d14c862a022e48a795fb65d2a2fd30a685175904ac021db5b70f64df15": ("standard", 1),
    "ecea2d0c17c3ca0762109f23c37bec6928ce662a8061e78868d290a785c13b20": ("google", 1),
    "82be9d3ff04dc4558c1ec8ebe3d2fc7f1c38ea6dbb096f69262c044184cc6536": ("standard", 2),
    "6579aa19b36a9aa410fe81ed3e3a54050a8b5e550344184d5731bf122976e21e": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "6383cc55b0454e974124473e9f7c574c9d95454a774040e57516359f19e63fb4",
    ("google", 1): "3f0f590192e2fcd5889c85c0fd70f14b38aaca931e52d0597ecc0d84ff7189c3",
    ("standard", 2): "80785fb0674d0d4237ea36b4bf93f4e6fbe554b73cc396ac41e223db9516213c",
    ("google", 2): "b8c06b2aa45037bf1ce3ff936866937ab95249ca14d36dfcedfcfb2674b24bd2",
}
EXAMPLES = {
    ("standard", 1): "a41b7eed0515a1818f57ce0914cc05aa43ea11ef39769187b39596a318ea5e17",
    ("google", 1): "f847bafb372d7997bf1677ed3016cc9200880271774e7becc15a8b4c4db38a19",
    ("standard", 2): "a41b7eed0515a1818f57ce0914cc05aa43ea11ef39769187b39596a318ea5e17",
    ("google", 2): "f847bafb372d7997bf1677ed3016cc9200880271774e7becc15a8b4c4db38a19",
}
INSTALLERS = {
    ("standard", 1): "b7f164e80a69014a61b347dd65bf4047dd560309f67b1a456f24d7c8e22fb5e2",
    ("google", 1): "2fa957cf32cbde8f1be21e648d15814b27bb73f027757eb7980c1cb91a4e7b58",
    ("standard", 2): "31f1132f2012f91d8d1e0715389607dc996c9c9f6bce1b90cebb215aee673f7d",
    ("google", 2): "07ee5810e6fc16faa2a3e7007589f86da8b965205b4f2d15314d24c95c31299e",
}
ARCHIVES = {
    "standard": "5697420039cbd4a037a59066fb7419c58420f60408870252c2059dde7a587b86",
    "google": "2899bb007fc799f1ad6219e4b44ef115dfaf4a155f262880b534c28ba4515dad",
}
