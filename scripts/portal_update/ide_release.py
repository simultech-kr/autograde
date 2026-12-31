"""R10.49.61 · Exact server inputs shared by the updater and offline installation trial."""
from . import field_release as previous

VERSION = "R10.49.61"
TRANSITION = "portal-r10.49.60-r10.49.61"
REVERSE = "portal-r10.49.61-r10.49.60"
ARCHIVES = {
    "standard": "6b048318c5fd027af79c8b57d2fe70a43770511d5aabd88a85f936ababf5aa61",
    "google": "814c8ccdb021d7c21c7e4f9d0f0e0990e1941a326dbd22276f3f5b9a3a97b872",
}
WHEEL = "f5ad7f4412416b3ecab150daf03904cb6341a9d2501ca5fe4b11bac820b2ac5a"
# Exact bytes inside the source archive. deploy.release_id instead uses
# normalized JSON, which changes the hash even when only whitespace differs.
ARCHIVE_MANIFESTS = {
    "standard": "47f67465804bd2db31c2ee81beba23576f82eebefbf6df73c8b89ee14c181bc9",
    "google": "4aace97984b9e0459723b8bd60c3bdd0298491951d5634fe8b8858e732ac477a",
}
MANIFESTS = {
    "standard": "bd25cfe1e871e8b2fb25f7de822eb775c316f6e5dc0474ede27059865277ce17",
    "google": "4baa21c033f82f2b3f2e497af5b45c38a5b0cb03c2caf0530e7821f47957f179",
}
RELEASES = {
    **{pin: pair for pin, pair in previous.RELEASES.items() if pair[1] == 60},
    "0c45a96ba2bb5a3a8674c1a176be1f864af1c1f3410f20f5c46a421815c87625": ("standard", 61),
    "cff947bf85daa2b649026151265af40cbc449f2e99148ed741a00b004134b437": ("google", 61),
}
PAYLOADS = {
    **{pair: pin for pair, pin in previous.PAYLOADS.items() if pair[1] == 60},
    ("standard", 61): "f9fd33bd630d934ff798757e240181d3f0e918d6effed1e65960e0eaad50a21f",
    ("google", 61): "cfca763b153a8ee2e5926ed435e577f241b1f93f398aed252015574408252cc6",
}
EXAMPLES = {
    **{pair: pin for pair, pin in previous.EXAMPLES.items() if pair[1] == 60},
    ("standard", 61): "2844b6b59162f8edec8ae3e846ca0733fd45915593a3114b61d34ebca1b00864",
    ("google", 61): "210be50b85a180d9f4bb43dfa90be9313e818f5596c7740e0ef23b591768192d",
}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"
SUMS_PIN = "6aa7c0a8495c9271669d6a147dc0905abf15607e00e315b86883647c4a45905f"
SETUP_PIN = "83dd0dfd0b7d40e01fe2709b8a7f5d376f876f7aeacab9289a47290323552d95"
OPERATIONS_PIN = "42b4082df0f019fc5eceb09dcd61aae3788a5475bd48f0da5c8b56644a6634f9"
DELIVERY_PIN = "082114c952fe4524fba9b88f9e0d3739ca682a4d0263779a771ed4304a12bfc8"
DELIVERIES = {
    f"Autograde-Server-{VERSION}-google-macos-arm64.zip": "21dd0ca053037a714e8ddb63784b828e7cb8c839b1c5cfad52938f23c815b7d4",
    f"Autograde-Server-{VERSION}-google-ubuntu-amd64.zip": "df1f0f0dd6d0ed24e2e21d0b6f4303081069bc9d3aab677c51410fde78be7b70",
    f"Autograde-Server-{VERSION}-google-ubuntu-arm64.zip": "9a20e6139d45f1b7701adaf37e859e4d67075266cff4dbd94a0d51316e34c778",
    f"Autograde-Server-{VERSION}-standard-macos-arm64.zip": "8732849cd181d291b4de05649f30a0c76d5240ac96b9b0687d308f751b086f42",
    f"Autograde-Server-{VERSION}-standard-ubuntu-amd64.zip": "c6ae370490ee133d419fedd9d2d32d4a7f4ba15acc8087c79ceb24914bedd9b9",
    f"Autograde-Server-{VERSION}-standard-ubuntu-arm64.zip": "54f63da9488c5909a7ebe91a44add7a84eb305bdbf567bb1105a7625f7a48d48",
    UPDATE: "e39865bde91041cf4c43ba6183154d20b68466dc70fcf21ccdabf5e80f4e0d46",
}
INTAKE_MANIFEST_PIN = "8bad4f39613e0512b108930a444759bc221d4b3c3270b280288b6c57a31473bd"
REBUILD_PIN = "7464cfef0a563b579ea959a4f950dbdbc11355325dae807ddba4edc1889e9834"
OPERATOR_ZIP_PIN = "eaf3937c50f30063dbfa149eb581dab2b741f663224d9390ab01837311b48aac"
SETUP_ZIP_PIN = "2124bfae3d2401ffb90cc710192e7231f5f64f57c4975d3d7647fd9a7c0ac326"
INTAKE_ZIP_PIN = "3c4efd43f2e1b44dbda768a600d0be1f9f96cff1df0acb1ff51dc5cd1caeb630"
