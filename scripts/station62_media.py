"""Read only known members from the authenticated Classroom archive, never arbitrary ZIP paths."""
from hashlib import file_digest
from zipfile import ZipFile, ZIP_STORED

from scripts.delivery_signature.verify import _regular
from scripts.station_one_entry import need, step


def server(path, spec, work=None):
    with step("server"), _regular(path) as (source, length):
        meta = spec["servers"][path.name]
        cpu, edition = spec["cpu"], meta["edition"]
        need(path.name == f"Autograde-Classroom-{spec['release']}-{edition}-ubuntu-{cpu}.zip"
             and 0 < length == meta["size"] <= 200 << 20
             and file_digest(source, "sha256").hexdigest() == meta["sha256"], "server")
        if work is None:
            return edition
        source.seek(0)
        folder = work / "media/server"
        folder.mkdir(mode=0o700)
        selected = {
            "Autograde-Setup.pyz": spec["capacity"]["setup"],
            "Autograde-Operate.pyz": spec["operations_sha256"],
            f"Autograde-Compact-{edition}-ubuntu-{cpu}.zip": spec["capacity"]["kits"][edition],
        }
        members = {"server/" + key: (folder / key, pin) for key, pin in selected.items()}
        members[f"grader/Autograde-Python-Grader-linux-{cpu}.pyz"] = (work / "grader.pyz", spec["grader_sha256"])
        with ZipFile(source) as z:
            need(len(z.namelist()) == len(set(z.namelist())) == 19 and not z.comment, "server")
            for key, (destination, pin) in members.items():
                item = z.getinfo(key)
                need(item.compress_type == ZIP_STORED and item.external_attr >> 16 == 0o100600
                     and item.file_size == item.compress_size and 0 < item.file_size <= 160 << 20, "server")
                with z.open(item) as src, destination.open("xb") as out:
                    while chunk := src.read(1 << 20):
                        out.write(chunk)
                with _regular(destination) as (saved, size):
                    need(size == item.file_size and file_digest(saved, "sha256").hexdigest() == pin, "server")
        return edition
