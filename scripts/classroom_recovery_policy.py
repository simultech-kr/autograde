"""Ubuntu room inputs for R10.49.45 only."""
RECOVERY = {
    "standard": "3a64475ca3c05cd4691d3e3de18148876fb291dd645451418ef089ca07aa38b5",
    "google": "eea637540b3958464d54f6b6af6bfa761c3d3fd8f689c7b36901ca442b44ea8a",
}

# Raw paired output from one clean boot per worker count, in standard / Google order.
MEASUREMENTS: dict[tuple[str, str], int] = {
    ("7b1ae5e20ff295c033c99d75a4c2565df41420265bea8960ecf3c726c5260d81",
     "d4b5abb9217a607003d208c1eb87e6777dab1250812f9befd046743bd0579b86"): 4,
    ("799686ffd823c15f10f20a80b8e9a3e5ffc8e8d7bb0fde2a7ecaa04edbba45f6",
     "7b5f60f7666f7e131d990b9d446da6780fedd74362afdc43d7fe936a91a04c72"): 8,
}
