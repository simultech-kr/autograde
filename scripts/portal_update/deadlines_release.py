"""Reviewed operations history → individual deadlines upgrade, SQLite 28 → 29."""

TRANSITION = "deadlines-3405e7cc80d5-3d1ca87cd4ba"
REVERSE = None  # No same-database rollback across this migration.
COMMITS = {
    1: "3405e7cc80d5485c347894d03bca3aae916bf6f3",
    2: "3d1ca87cd4bab7af79e563882b7354489ce38dfb",
}
# Canonical source manifests, distinct from the raw JSON digests in RELEASE.json.
RELEASES = {
    "b710530b071ee930e11a4cfad40746e6f6273d8df7fc4d7645498791d47fc83a": ("standard", 1),
    "28078f3b85b057c84ec975c58bc314472aa412d1a4f6ede0527bbfd4ac583fa9": ("google", 1),
    "1263125d09b529a385abb6589784fe870ca1b4aa38117074e4155d176ce5e019": ("standard", 2),
    "1e8bacbc9bf75a7e59dcf8c50d4d646f55226572227739852d46ad7c42782c91": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "3481d55e9ee282e5c1a42fea92962c8f24dbf0497e04e4b8b2d8cb274ea305a5",
    ("google", 1): "cd274f66895ab3f909f47501ff5890561753fd095a15d507ea8bc9aad8231d35",
    ("standard", 2): "d4fbc3ef9296171c7b052a5d7af59d716b1865ca039f170d9bb5b29811dc139a",
    ("google", 2): "96415d15c59d85a304ed7ef2918cffd5ab9a7521c449488a075fcd5752b192d0",
}
EXAMPLES = {
    ("standard", 1): "5eebb25ad2cbf6335a5a9ac0a5f23eb31a1892261eb2edfbfbfe398682a5125d",
    ("google", 1): "5876951431a9ed3bedeade28a4339cc9afe2d1ced948611abfc840a1334afb17",
    ("standard", 2): "5eebb25ad2cbf6335a5a9ac0a5f23eb31a1892261eb2edfbfbfe398682a5125d",
    ("google", 2): "5876951431a9ed3bedeade28a4339cc9afe2d1ced948611abfc840a1334afb17",
}
INSTALLERS = {
    ("standard", 1): "d4089d1bc84044868c0e9132ea35b40d9e176f8940645ea82179ae8170b2ba4b",
    ("google", 1): "74f24e44ae50545cf4d2209a131afba2676cb257f2eb32cf046254a3e460eb63",
    ("standard", 2): "5d11b00cb410b6abd0233bfde02c485758548e666c554ee837210f1307a3897e",
    ("google", 2): "4a38359d18dce756dd69d6cbba6763a5361d24518468cbb47a9ce93e74609e41",
}
ARCHIVES = {
    "standard": "8869ec8c9aef56b38e4f6e9ae57c2e7c63db810785769cbf2472573c80e23f8d",
    "google": "333ac361450f4929ef2186fe36d666a0116df7470abb334421f081a075f7ab7c",
}
