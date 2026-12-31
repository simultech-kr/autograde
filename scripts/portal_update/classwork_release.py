"""One same-edition transition in either direction. Both installations require SQLite schema 29."""

TRANSITION = "classwork-3d1ca87cd4ba-7e38d1d20d87"
REVERSE = "classwork-7e38d1d20d87-3d1ca87cd4ba"
COMMITS = {
    1: "3d1ca87cd4bab7af79e563882b7354489ce38dfb",
    2: "7e38d1d20d87abd2196773b41fe089cbe69626a9",
}
RELEASES = {
    "1263125d09b529a385abb6589784fe870ca1b4aa38117074e4155d176ce5e019": ("standard", 1),
    "1e8bacbc9bf75a7e59dcf8c50d4d646f55226572227739852d46ad7c42782c91": ("google", 1),
    "8ec45e03d7a8f0b3a3c6306ca1f6a7405898116a006734d2f94829969fa3dbb0": ("standard", 2),
    "619a117146b1cf6001069fdbeaac79e72444dde706d841e879ddf2c9708da907": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "d4fbc3ef9296171c7b052a5d7af59d716b1865ca039f170d9bb5b29811dc139a",
    ("google", 1): "96415d15c59d85a304ed7ef2918cffd5ab9a7521c449488a075fcd5752b192d0",
    ("standard", 2): "038e3e9bb9f9da1e17e872a3bbc47d295eba6b6be47648b51f41e203816f4fbf",
    ("google", 2): "9378cb0c89683550a9c28549de8da372c3add6c8e7c4b901a42d3c19fb661c26",
}
EXAMPLES = {
    ("standard", 1): "5eebb25ad2cbf6335a5a9ac0a5f23eb31a1892261eb2edfbfbfe398682a5125d",
    ("google", 1): "5876951431a9ed3bedeade28a4339cc9afe2d1ced948611abfc840a1334afb17",
    ("standard", 2): "5eebb25ad2cbf6335a5a9ac0a5f23eb31a1892261eb2edfbfbfe398682a5125d",
    ("google", 2): "5876951431a9ed3bedeade28a4339cc9afe2d1ced948611abfc840a1334afb17",
}
INSTALLERS = {
    ("standard", 1): "5d11b00cb410b6abd0233bfde02c485758548e666c554ee837210f1307a3897e",
    ("google", 1): "4a38359d18dce756dd69d6cbba6763a5361d24518468cbb47a9ce93e74609e41",
    ("standard", 2): "df5d66a3245dbf3d39f9a8b934d4fbd2978262bb02efa822922b092073f6c3d2",
    ("google", 2): "0affad167e7f8fef7e173b94cf7f2326c54ed1155d9ea1b2e3d8b422c0a77900",
}
ARCHIVES = {
    "standard": "31b22e1fcfd4202ad2aecff0bb25afa070ef31eac2dd4461a0585cdc18d45553",
    "google": "e93d9926b26b4406c22e5be5b6b43799dc60bcc11d109d413fb173fdce627c24",
}
