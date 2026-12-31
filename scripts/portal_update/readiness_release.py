"""Reviewed update between two releases with the same gradebook draft format."""

TRANSITION = "readiness-abc69d6ee0b9-e0d6c0c18db4"
REVERSE = "readiness-e0d6c0c18db4-abc69d6ee0b9"
COMMITS = {
    1: "abc69d6ee0b92e5c6286e43446443b5d100e0632",
    2: "e0d6c0c18db4c14b065286a0d9cf7e67683846bb",
}
RELEASES = {
    "75c98f478b48215b638a4435abbdf880ce14bfbf8ef629dfc94b0a6f975b21b9": ("standard", 1),
    "a90ef2c4b98c28472b39b9663421dae104b1ecc0f26ff9f26015522291104e10": ("google", 1),
    "b97058d45af4e4fe823482055be531d78335d9e814cfbfea66cb776db3266829": ("standard", 2),
    "af642d428b20c85bbe5e8b1e631a43ceaa4fb74aed19c0e11f03cd766107b404": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "3392e4d70e635bcbcc601cfcf7f6241aea70e14f517a4d211900cfaa3aac797c",
    ("google", 1): "1e4303123c55ed022ae89f45fa604dcf66081c200cf5b5f979bd9800eb8de84b",
    ("standard", 2): "d89b7499f0f9c46205f850015402abcbfb785cf80a9c0d6940f555acf4e30931",
    ("google", 2): "d9e180364773229f494bebb18cfb178a07b72d435325cc2105a13138a554548e",
}
EXAMPLES = {
    ("standard", 1): "16774a70056f496cf1c9cce536c0ca9c487db6e51af5730f508360aaa323de15",
    ("google", 1): "75b9e7e93f1d56175db507d32b5cd61782bd668f6f8db68bd551bd88d1107f26",
    ("standard", 2): "16774a70056f496cf1c9cce536c0ca9c487db6e51af5730f508360aaa323de15",
    ("google", 2): "75b9e7e93f1d56175db507d32b5cd61782bd668f6f8db68bd551bd88d1107f26",
}
INSTALLERS = {
    ("standard", 1): "7e48d0085d8cf64c7a74f104cab99f360f69b266ae12e91468742470fe6e7fe5",
    ("google", 1): "27472ff2e5ee00f9b606de479d80cfd116804f24343dd96782cd161c01060fff",
    ("standard", 2): "5a3ce111cb99e74ccfa1afbced6cf5b826e083f8a06e999ee7bee057486d4c4c",
    ("google", 2): "2adfea7423b3017557b7ae975bdca167683c5cc0b28b81ce7df2f903183d5c37",
}
ARCHIVES = {
    "standard": "51506ce5d9166192ac3661697f343933ebc5645e6546098ed1ab2b6dab4e2e3b",
    "google": "6cfc2d4c72a2c489046f97dc7f0fe6878a8afdcc8305b04d2404bb86c0f5db02",
}
