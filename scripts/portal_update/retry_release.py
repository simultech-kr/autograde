"""Reviewed d833beb51633 and 08ca712571a0 classroom installations.

This file ships standalone inside the updater. Internal keys 1 and 2
identify the two approved builds, never arbitrary releases.
"""

COMMITS = {
    1: "d833beb5163349046a0fce4bb3294c4e4b296036",
    2: "08ca712571a036d0ac16b06d9bd3724ca4dbce2a",
}
TRANSITION = "retry-d833beb51633-08ca712571a0"
REVERSE = "retry-08ca712571a0-d833beb51633"
RELEASES = {
    "18bd2e12cdf9f04bbce7115c1f20d1340416d88295314cf6bfc0cca8eb37eb97": ("standard", 1),
    "726f32a387d83fb4f8713d97ceabb4d3966ea7f7089e22805f421ad1ca0d2992": ("google", 1),
    "4be0f99bc1787d309b016040966f6ec9e15c6ea5b87ca746699a51f1d46fc157": ("standard", 2),
    "1d783550f8dfa964e6a206c0ce065ac4ca22bdbea6d48820bb48f326e2d44cd0": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "e8b34c1995c89aafcb925a905aa8c991d08269e7f1e2822dcccc67d58dd1ec64",
    ("google", 1): "ac0b8750c0a1feddc215ab2cdd0514eab430ac197de3b3cbf2fdec941f1372eb",
    ("standard", 2): "7143bc5e7d30ce5087383b4977ce43801c75a04021bc76866fe27e86cfc9cd27",
    ("google", 2): "ec9f4be293a9036ca021e245eece4fdbeeabaae698e802f0ac17527fc433f153",
}
EXAMPLES = {(edition, version): digest for version in COMMITS for edition, digest in (
    ("standard", "adcb0395d882b2f1305aead4138c309b1666c2bbc49e0d3e4d87c07c34c7cb9b"),
    ("google", "2e5d24cda2767bef393c82c7e89dac2d0ea6908fbf0b4fb83faee281c8ec9f53"),
)}
INSTALLERS = {
    ("standard", 1): "4b3ec0e6cf3aa4a34f8faaa216f11e53e1b0837419215363e7c3002aed200e66",
    ("google", 1): "285d56598852ed42044f7e3f44eecae08fed4c2fb241ef2385d492c8638bfb02",
    ("standard", 2): "b389b41a3d08af8e53c346ded28de9fa444825afbf91029ea9bcf4db326fb102",
    ("google", 2): "a3fce23bd067ac1734a534f8febdfbcc5e29de3377fed4deea9916194b813529",
}
ARCHIVES = {
    "standard": "0c7ec93d7a23614c9e7f42eff0655939b06ae579b1b8acb2daf31268b8a967cc",
    "google": "2d017d0771a0266a42f29032577e4ad4103e81061bb61c1c79dbe16b58fac337",
}
