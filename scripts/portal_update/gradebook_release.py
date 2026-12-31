"""Immutable institution gradebook review pair. No external modules are loaded."""

TRANSITION = "gradebook-6927bcf50145-abc69d6ee0b9"
REVERSE = "gradebook-abc69d6ee0b9-6927bcf50145"
COMMITS = {
    1: "6927bcf50145497f8bf3361589fae29e3a448e67",
    2: "abc69d6ee0b92e5c6286e43446443b5d100e0632",
}
RELEASES = {
    "7e2e1cab0ecbf7dd127fc7b8de456d0aa601a954fd4bc8d366a3af8695b5dae0": ("standard", 1),
    "de838eedb50ccf291aaecd28e2bcd21da0d40f53ef117ba659e557ec292bb830": ("google", 1),
    "75c98f478b48215b638a4435abbdf880ce14bfbf8ef629dfc94b0a6f975b21b9": ("standard", 2),
    "a90ef2c4b98c28472b39b9663421dae104b1ecc0f26ff9f26015522291104e10": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "745059efacce1d0b019dbfc0170157a4df0bcb8195ba3c9734b1ab93a4194425",
    ("google", 1): "80ef11e04026bd1f22debb72089814a96eb53a31f7b05ef359dc5ab3ddd593fe",
    ("standard", 2): "3392e4d70e635bcbcc601cfcf7f6241aea70e14f517a4d211900cfaa3aac797c",
    ("google", 2): "1e4303123c55ed022ae89f45fa604dcf66081c200cf5b5f979bd9800eb8de84b",
}
EXAMPLES = {
    ("standard", 1): "16774a70056f496cf1c9cce536c0ca9c487db6e51af5730f508360aaa323de15",
    ("google", 1): "75b9e7e93f1d56175db507d32b5cd61782bd668f6f8db68bd551bd88d1107f26",
    ("standard", 2): "16774a70056f496cf1c9cce536c0ca9c487db6e51af5730f508360aaa323de15",
    ("google", 2): "75b9e7e93f1d56175db507d32b5cd61782bd668f6f8db68bd551bd88d1107f26",
}
INSTALLERS = {
    ("standard", 1): "9560786e6dedd3cb54ee69d531b44bcbe7fda1194a294f9681a7687bd05e9d74",
    ("google", 1): "d87a9f37f5ce44328570727a538603e289649bda4842a00ca03f01545fd742b4",
    ("standard", 2): "7e48d0085d8cf64c7a74f104cab99f360f69b266ae12e91468742470fe6e7fe5",
    ("google", 2): "27472ff2e5ee00f9b606de479d80cfd116804f24343dd96782cd161c01060fff",
}
ARCHIVES = {
    "standard": "f184a10e76b44a531c191a1d6a808be4e02312f782700c4b0429ee67bb20ff32",
    "google": "80c36d2329558707a0fe64678e6f5a96466bc7c6a616591578ebeb9b8a5e04eb",
}
