"""Embedded in the offline .60 and .61 backup checker. No network or extra imports."""

# deployment_backup.py as installed from each independently verified release
# wheel. The backup itself belongs to the outgoing release on BOTH checks.
PREVIOUS_READER = "72e900215a9b67ccfc2004380e51476820fdfcab27bc3626fafe8001284ab408"
CURRENT_READER = "900e95be15fd0b4710218827effdfb511b1cdc52f8394ccd829848750ddd6738"


def verify_ide_history(checks, reader):
    from hashlib import sha256

    digest = sha256(reader.read_bytes()).hexdigest()
    if digest == PREVIOUS_READER:
        return
    counts = ("learning_checkpoints", "ide_extension_releases", "ide_extensions_published")
    if (digest != CURRENT_READER or checks.get("checkpoint_history_compared") is not True
            or checks.get("extension_history_compared") is not True
            or any(type(checks.get(key)) is not int or not 0 <= checks[key] < 2**53 for key in counts)
            or checks["ide_extensions_published"] > checks["ide_extension_releases"]):
        raise ValueError("IDE 저장본과 확장 배포 이력 대조가 불완전합니다. 두 설치판과 백업을 확인하세요.")
