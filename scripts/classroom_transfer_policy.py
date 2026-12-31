"""Exact R10.49.40 inputs shared by the Ubuntu rehearsal and the .39 upgrade."""

TRANSFER = {
    "standard": "8efc0e02fbcc7f8d2e6ec9d1af6ab379ec689264e88e726f82e41d36be6ff8a8",
    "google": "4ad6b8227f8d76885852866edc0f2bdce85e190f781d2b0e92c8ce8c0b1e636b",
}

# Keyed by the two raw guest reports from the same boot, in standard / Google order.
MEASUREMENTS: dict[tuple[str, str], int] = {
    ("7b07098053a059e87eea8c4bb5a7b0fa823d0d3fc6498cd2b1e1b4424d80b39a",
     "011ab3f30ca3dafab8ac0284098b0f9eaeae859c5f7bf79fda122c78d1c3b479"): 4,
    ("d208e266de3e7658c2920ea2b2df43510d02aff97be1205f605564038f238f61",
     "9249ff89a2bb58003c28837532bacbfbfa13799a884c5853f69e44ac3168b81b"): 4,
}
