"""R10.49.62 · Reversible web receipt handling update to the institutional .61 trial."""
from . import ide_release as previous

VERSION = "R10.49.62"
TRANSITION = "portal-r10.49.61-r10.49.62"
REVERSE = "portal-r10.49.62-r10.49.61"
ARCHIVES = {
    "standard": "99161842715997c323541643481bd20b2c91b84de30e67858b662f74ef2ca11c",
    "google": "11e4937313d23b19ada9677b3142452a08a036ad5427dd6cd59df413f9e53dcb",
}
WHEEL = "b99b16f6a2a654a9558ce48d38f207f240cd3bc34be35e7147d0aabe3c06ee53"
ARCHIVE_MANIFESTS = {
    "standard": "0b3e469576b7b0ef7417958ea6c5a5271eb0e95bafb5183714eb74f04f928cc4",
    "google": "89434943b6dcad62e8351c874b6b34c29e8c74985f5e52bae187c777373600b2",
}
MANIFESTS = {
    "standard": "70a5d80a1dfbfc56c262e28f11c03c960e51822aa3add29a016dfb59007183fa",
    "google": "057eaf00ae1037544dd4c0ec0b58ee570d8386fe95c92f1852c5698854f81dd2",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 61},
    "77ac68e6267848de368673865fccf81981b57da99069d26bebfee9842a371c5a": ("standard", 62),
    "4f666dd20f4c94aef552ac9a66037cb58272b382e43e2fc59042df2cd49e718a": ("google", 62),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 61},
    ("standard", 62): "d4e553920a78712244adc131002f41be17830d59d2d1af11f8349c25ac41ff31",
    ("google", 62): "55df190c0362366730869c6208e625ba15f424e82f508bf8c64d74f89fed7fd1",
}
EXAMPLES = {
    **{pair: pin for pair, pin in previous.EXAMPLES.items() if pair[1] == 61},
    ("standard", 62): "c0e5cddbd1f392fb3931d371e939ce100a8ad5bfed2bf12e3a84c3ecbfb844c5",
    ("google", 62): "bbc66d6cabe860a117177595db2b0e68b85506ef4a6fe653b8125d09ac734f43",
}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
DELIVERIES = {UPDATE: "fb00ce12fae5086ccba31ccf1ebded7be6bb28facdcba2aa04fa37f4e675668a"}
