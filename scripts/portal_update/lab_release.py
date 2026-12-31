"""Same-edition .48 to .49 trial update. Existing Nginx configuration needs manual review."""
from . import next_release as previous

VERSION = "R10.49.49"
TRANSITION = "portal-r10.49.48-r10.49.49"
ARCHIVES = {
    "standard": "a65dbb2788468fb78811b375bf00e1186d216efe6194dc683e0cce5418e42237",
    "google": "1176450fa97478027b6344aa23299ab1362ff84422e33e4838183fa079fa7517",
}
OPERATORS = {
    "standard": "d2128384a1d05a52dd9ff0a252fc07626637a2d5f825f8490fdcaac5a45315b1",
    "google": "6e101a667f9a7dbe8a84dda5e1ccba6ae92ce1b8f03a5bf49861c3535ed1bff5",
}
# Bind the canonical manifest and the installed payload separately.
RELEASES = {
    **{pin: item for pin, item in previous.RELEASES.items() if item[1] == 48},
    "44c81486756ae17275ac190b7763320c3befe07d7387791740dc307e1ea8afab": ("standard", 49),
    "4ef67e22a7114f97e0826b9ba5ad93db00452ac00c9b5865ecd453207a77909e": ("google", 49),
}
PAYLOADS = {
    **{item: pin for item, pin in previous.PAYLOADS.items() if item[1] == 48},
    ("standard", 49): "994ed5183e71bbae5429ffbb9b99848e1e0079892529dd0854c63181a95ae3b6",
    ("google", 49): "7fd876242b42a15c65393c3aba1b526bf3ef1bd698d39e4a7b24730c99099bcb",
}
