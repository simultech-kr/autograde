"""Compare Python, browser and practice inputs between trusted local evaluation builds."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tarfile import open as tar_open
from zipfile import ZipFile


def compare(source, archive, receipt):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    digest = sha256(archive.read_bytes()).hexdigest()
    assert digest == receipt["sha256"] and receipt["production_approved"] is False
    prefix = "Autograde-Institution-Python/source/"
    with tar_open(archive, mode="r:gz") as tar:
        files = {item.name.removeprefix(prefix): item for item in tar if item.isfile() and item.name.startswith(prefix)}
        wheel, = [name for name in files if name.endswith(".whl")]
        binary = tar.extractfile(files[wheel]).read()
        assert sha256(binary).hexdigest() == receipt["wheel_sha256"]
        with ZipFile(BytesIO(binary)) as installed:
            code = [name for name in installed.namelist() if name.startswith("autograde/")]
            local = source / "src"
            assert sorted(code) == sorted(str(p.relative_to(local)) for p in local.rglob("*") if p.is_file())
            for name in code:
                assert installed.read(name) == (local / name).read_bytes(), name
        portal = {name for name in files if name.startswith("web/src/")}
        assert portal == {str(p.relative_to(source)) for p in (source / "web/src").rglob("*") if p.is_file()}
        config = {"web/package.json", "web/package-lock.json", "web/next.config.ts", "web/tsconfig.json",
                  "config/nginx-autograde-next.locations.conf.example", "config/nginx-autograde-portal.conf.example",
                  "release/Autograde-Python-Lab.zip"}
        for name in portal | config:
            assert tar.extractfile(files[name]).read() == (source / name).read_bytes(), name
    return dict(sha256=digest, wheel=receipt["wheel_sha256"], backend_files=len(code),
                web_source_files=len(portal), shared_inputs=sorted(config))


def check(app, server):
    source = app / "Contents/Resources/Room/Autograde-Institution-Python/source"
    info = json.loads((server / "CHECK.json").read_text(encoding="utf-8"))
    assert info["new_install_only"] and set(info["editions"]) == {"standard", "google"}
    checked = {name: compare(source, server / "server" / (name + ".tar.gz"), info["editions"][name])
               for name in ("standard", "google")}
    assert checked["standard"]["wheel"] == checked["google"]["wheel"]
    return dict(candidate=info["candidate"], editions=checked, input_comparison_only=True)


if __name__ == "__main__":
    print(json.dumps(check(Path(sys.argv[1]), Path(sys.argv[2])), sort_keys=True, indent=2))
