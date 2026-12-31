"""Frozen pair for the institution portal with student IDE disconnection."""

TRANSITION = "connection-7b9bba1fb0d4-6927bcf50145"
REVERSE = "connection-6927bcf50145-7b9bba1fb0d4"
COMMITS = {
    1: "7b9bba1fb0d4bc338b3d550fa9dc98d0f45dd409",
    2: "6927bcf50145497f8bf3361589fae29e3a448e67",
}
RELEASES = {
    "3e63494bc3ad4c6c1af081b0eb43a247fcc7b74d23530615953d609a732bdb09": ("standard", 1),
    "09ab126ef86f1e3162b0586d0585600ae3ad252bb74094feb3af93d2c766b79f": ("google", 1),
    "7e2e1cab0ecbf7dd127fc7b8de456d0aa601a954fd4bc8d366a3af8695b5dae0": ("standard", 2),
    "de838eedb50ccf291aaecd28e2bcd21da0d40f53ef117ba659e557ec292bb830": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "7f5d9dae8ea098e216e291a8f85b6d1b8e93e85e0305205663fb170b82b4c382",
    ("google", 1): "8d28e4ac6c9ad49738b991f80e539dc5f22e8b01b541a634423b08dca5be909d",
    ("standard", 2): "745059efacce1d0b019dbfc0170157a4df0bcb8195ba3c9734b1ab93a4194425",
    ("google", 2): "80ef11e04026bd1f22debb72089814a96eb53a31f7b05ef359dc5ab3ddd593fe",
}
EXAMPLES = {
    ("standard", 1): "16774a70056f496cf1c9cce536c0ca9c487db6e51af5730f508360aaa323de15",
    ("google", 1): "00de12200f7ed7cb9219e7c5bc9c06baf20c9d18c5d7ec03815d56e8bf0bc09b",
    ("standard", 2): "16774a70056f496cf1c9cce536c0ca9c487db6e51af5730f508360aaa323de15",
    ("google", 2): "75b9e7e93f1d56175db507d32b5cd61782bd668f6f8db68bd551bd88d1107f26",
}
INSTALLERS = {
    ("standard", 1): "965d7ed935bb3b5a9f96301b6cf826d966ff7a23088bdc4f767cc4c22f95ee0b",
    ("google", 1): "fa9a29a4d92930e669e4575512c71324fa478eded845fc9a4ab471ae5c5b10a2",
    ("standard", 2): "9560786e6dedd3cb54ee69d531b44bcbe7fda1194a294f9681a7687bd05e9d74",
    ("google", 2): "d87a9f37f5ce44328570727a538603e289649bda4842a00ca03f01545fd742b4",
}
ARCHIVES = {
    "standard": "7eba16f2b671cf33135b273283e6538901f6d5fa6a14fb50a58774858e6e2575",
    "google": "c42a812c4f9746bfcc94cd8d5ffc7dff9951821f378e89dda0e09975ddce9bf5",
}
