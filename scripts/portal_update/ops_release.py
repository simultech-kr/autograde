"""Fixed institutional trial inputs. The operation changes no course schema."""
from . import ux_release

VERSION = "R10.49.51"
WHEEL = "480b64f74dad7cbc4b101b959079c94294b6306a565c3f2b4d34d6c327996dfe"
TRANSITION = "portal-r10.49.50-r10.49.51"
REVERSE = "portal-r10.49.51-r10.49.50"
ARCHIVES = {
    "standard": "19520e23c40310a04198b1dd7efcbaf02baaf3059bf1eac5ed1539b1e8cb1176",
    "google": "1f867e35a921748cce50711fde2bfc4b01bcfb61ca26a0dfd4adca3eaca4f77a",
}
RELEASES = {
    **{pin: pair for pin, pair in ux_release.RELEASES.items() if pair[1] == 50},
    "508fc6863944604bf946329f599819ccab0c80e9476a03ce11157fd019f42bee": ("standard", 51),
    "fa848d490c7d0b6c8a4b821e4560fddb0727b577fb23f7a749cf91abcbded291": ("google", 51),
}
PAYLOADS = {
    **{pair: pin for pair, pin in ux_release.PAYLOADS.items() if pair[1] == 50},
    ("standard", 51): "b8d06081d23535f512b4dd7d52511626bb4aa52d07335a07e48d2b70873c964a",
    ("google", 51): "49c5e5affceade934fadc38837d9141cf70b6b527a39d0323fea898afd53ae98",
}
# Extras (example profiles and operational instructions) are included only
# in freshly unpacked archives. The installed copy has no untracked extras.
EXAMPLES = {
    ("standard", 50): "cebb7e6c8e37c4721b1d516b1cab28a718407cb0bc5a6fe5d6a149e36e3eb505",
    ("google", 50): "3dffe2455e7996730992a857b139a5dc41fe9d6b7fb874a1eb50a1339bf79797",
    ("standard", 51): "d282497fbf95dc5164f9db6036092625857de2c8fd00f6815882f4d61fc3e83e",
    ("google", 51): "e59a3765612f18f8708b18449c62d2c28331109bfba4997f12ad53b9bb391341",
}
