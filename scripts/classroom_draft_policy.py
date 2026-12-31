"""R10.49.41 institution servers and reviewed pairs of fresh Ubuntu 24.04 runs."""

DRAFT = {
    "standard": "a0891d7c70b3b85a37158f2669fb0ec3394767e60473f670b08ffc9e6f8dc741",
    "google": "2305542b007fe8364c4b3e7f84928964204ac44833d0916096bd7c5b32f11e68",
}

# SHA-256 of standard and Google-enabled report.json files, paired per boot.
MEASUREMENTS: dict[tuple[str, str], int] = {
    ("5db8f7d5713ab8d8b959f5376d0c1c695b133b35383fc2a46144f88e04da775b",
     "fddc57ffa045c8dbc2aa0c03d19659913995fa56c05d65e08a6ca0949c15162d"): 4,
    ("9f433b157439dffa3efb09a245962db2df9387a827303ff6d9f020b5eabb0443",
     "cc72b918c03fa9f5f447455b439e016751761d72831283ac487cc75dbfabb521"): 4,
}
