"""Single reviewed change from classroom readiness to support history. No data migration."""

TRANSITION = "history-e0d6c0c18db4-3405e7cc80d5"
REVERSE = "history-3405e7cc80d5-e0d6c0c18db4"
COMMITS = {
    1: "e0d6c0c18db4c14b065286a0d9cf7e67683846bb",
    2: "3405e7cc80d5485c347894d03bca3aae916bf6f3",
}
RELEASES = {
    "b97058d45af4e4fe823482055be531d78335d9e814cfbfea66cb776db3266829": ("standard", 1),
    "af642d428b20c85bbe5e8b1e631a43ceaa4fb74aed19c0e11f03cd766107b404": ("google", 1),
    "b710530b071ee930e11a4cfad40746e6f6273d8df7fc4d7645498791d47fc83a": ("standard", 2),
    "28078f3b85b057c84ec975c58bc314472aa412d1a4f6ede0527bbfd4ac583fa9": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "d89b7499f0f9c46205f850015402abcbfb785cf80a9c0d6940f555acf4e30931",
    ("google", 1): "d9e180364773229f494bebb18cfb178a07b72d435325cc2105a13138a554548e",
    ("standard", 2): "3481d55e9ee282e5c1a42fea92962c8f24dbf0497e04e4b8b2d8cb274ea305a5",
    ("google", 2): "cd274f66895ab3f909f47501ff5890561753fd095a15d507ea8bc9aad8231d35",
}
EXAMPLES = {
    ("standard", 1): "16774a70056f496cf1c9cce536c0ca9c487db6e51af5730f508360aaa323de15",
    ("google", 1): "75b9e7e93f1d56175db507d32b5cd61782bd668f6f8db68bd551bd88d1107f26",
    ("standard", 2): "5eebb25ad2cbf6335a5a9ac0a5f23eb31a1892261eb2edfbfbfe398682a5125d",
    ("google", 2): "5876951431a9ed3bedeade28a4339cc9afe2d1ced948611abfc840a1334afb17",
}
INSTALLERS = {
    ("standard", 1): "5a3ce111cb99e74ccfa1afbced6cf5b826e083f8a06e999ee7bee057486d4c4c",
    ("google", 1): "2adfea7423b3017557b7ae975bdca167683c5cc0b28b81ce7df2f903183d5c37",
    ("standard", 2): "d4089d1bc84044868c0e9132ea35b40d9e176f8940645ea82179ae8170b2ba4b",
    ("google", 2): "74f24e44ae50545cf4d2209a131afba2676cb257f2eb32cf046254a3e460eb63",
}
ARCHIVES = {
    "standard": "18d0903087c5a00b6f38776b8e766037c00ad488da159cf4257c6dc2030bc746",
    "google": "a5d8b1ff0a89f27dca469378dd5d860d96a50a3c8ee7bfd4cc9ea59df9aca8f0",
}
