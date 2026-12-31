"""Reviewed classroom snapshots before and after the login admission fix.

This file ships standalone inside the tool. Keys 1 and 2 are local to this pair.
"""

COMMITS = {
    1: "98d4db2c08589bce33d7154c1010dac491bd88f7",
    2: "d833beb5163349046a0fce4bb3294c4e4b296036",
}
TRANSITION = "login-98d4db2c0858-d833beb51633"
REVERSE = "login-d833beb51633-98d4db2c0858"
RELEASES = {
    "547849bd9ded744cf6680dd247ced4446994de13307272d392e88c995cedbf90": ("standard", 1),
    "f161888b786f15a2c14ac049788cce8be6403d8abf3951f45fc3918c883a2007": ("google", 1),
    "18bd2e12cdf9f04bbce7115c1f20d1340416d88295314cf6bfc0cca8eb37eb97": ("standard", 2),
    "726f32a387d83fb4f8713d97ceabb4d3966ea7f7089e22805f421ad1ca0d2992": ("google", 2),
}
PAYLOADS = {
    ("standard", 1): "a7770805c2a7df344dea90c1c197a65aca31ad9345b27760df48b821c6924951",
    ("google", 1): "ab6256f6b565425fcdabe5089e153bbfe8e954bbf9791a0eec62e5a2526f40b8",
    ("standard", 2): "e8b34c1995c89aafcb925a905aa8c991d08269e7f1e2822dcccc67d58dd1ec64",
    ("google", 2): "ac0b8750c0a1feddc215ab2cdd0514eab430ac197de3b3cbf2fdec941f1372eb",
}
EXAMPLES = {(edition, version): digest for version in COMMITS for edition, digest in (
    ("standard", "adcb0395d882b2f1305aead4138c309b1666c2bbc49e0d3e4d87c07c34c7cb9b"),
    ("google", "2e5d24cda2767bef393c82c7e89dac2d0ea6908fbf0b4fb83faee281c8ec9f53"),
)}
INSTALLERS = {
    ("standard", 1): "2c33fa342780ee21a0d323768e593723ffb7ca241b009ab6b4a1e56a03c84c3a",
    ("google", 1): "e701703e5cda3dd10e4b469e1f8500a2958c1fcf913c8794fe2369139cf3377c",
    ("standard", 2): "4b3ec0e6cf3aa4a34f8faaa216f11e53e1b0837419215363e7c3002aed200e66",
    ("google", 2): "285d56598852ed42044f7e3f44eecae08fed4c2fb241ef2385d492c8638bfb02",
}
ARCHIVES = {
    "standard": "958c8fa6a34f8e1c7e6e189ccbbbd9212dc7f59c12d9fc61570472a4ffbd4e11",
    "google": "850f0edf3ee5fc390a9d809a75e872f4cad1f1f9f951623d16113b86dc8b3165",
}
