"""Read the selected CPU kit and dependency bundle directly from a verified transfer.

Embedded into the Ubuntu room CLI for its ZIP entry point only. Operators
must verify the whole transfer externally before invoking Python on it.
"""
from hashlib import sha256
from zipfile import ZIP_STORED


def checked(path, pin, limit):
    archive, name = path.root, path.at
    message = f"{path.name} 파일을 확인하세요. 기관에서 전달받은 ZIP 원본을 다시 사용하세요."
    names = [member for member in archive.infolist() if member.filename == name]
    if len(names) != 1:
        raise ValueError(message)
    info = names[0]
    if (info.compress_type != ZIP_STORED or info.external_attr != 0o100600 << 16
            or not 0 < info.file_size <= limit or info.compress_size != info.file_size):
        raise ValueError(message)
    with archive.open(info) as stream:
        data = stream.read(limit + 1)
    if len(data) != info.file_size or sha256(data).hexdigest() != pin:
        raise ValueError(message)
    return data
