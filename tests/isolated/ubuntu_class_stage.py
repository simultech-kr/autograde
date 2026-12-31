"""Build a disposable, offline Ubuntu server image for check_ubuntu_class.py.

This prepares the unmodified R10.49.19 wheel, vendor fixes and Next.js build.
No accounts or classroom data are created before the temporary image snapshot.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
LAB = "6393189d117476882c9e824f9cc08df73893c61f4f10491c70765865f09d2ef1"
SETUP = "4deab7cd2d53f471616a2652fea6b0f3c20e7b05889a404cbc3b666270c57763"
BUNDLES = {
    "standard": "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d",
    "google": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
}
KITS = {
    "standard": "ee152384e5e2b183fc8b087f69747bb5e8e72e06fc6d4192e4490dcdfd82ff68",
    "google": "c70d0b9279c31147cf19e6e0a4d8a5e1641020decc04fe0575d14e9bddc0cbf8",
}
NODE = "1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd"
RUNTIME = "ebd68c3fa29faceabb9f41d0b9d2553f40313ed82eac2a82acf70f3e0e4d32f4"
APP = Path("/tmp/server/installation/Autograde-Institution-Python")
SOURCE = APP / "source"
FLAGS = ("--platform=linux/amd64", "--pull=never", "--network=none", "--cap-drop=ALL",
         "--security-opt=no-new-privileges", "--user=1000:1000", "--memory=4g", "--cpus=6", "--pids-limit=512",
         "--entrypoint=/bin/bash")
INIT = """
set -euo pipefail
umask 077
cd /tmp
export PATH="/tmp/node/bin:/tmp/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export LD_LIBRARY_PATH=/tmp/lib HOME=/tmp/home NEXT_TELEMETRY_DISABLED=1 LANG=C.UTF-8
"""
PREPARE = INIT + """
tar xf -
sha256sum --check inputs.sha256
tar xf runtime.tar
mkdir home node
tar xzf node.tgz --strip-components=1 -C node
python3 -ISB -m zipfile -e setup.zip .
sha256sum -c --quiet SHA256SUMS
python3 -ISB setup.py --prepare --offline --target ubuntu-amd64 --edition "$1"
(cd server; sha256sum --quiet -c SHA256SUMS)
python3 -ISB server/prepare_offline_classroom.py activate --release "server/$1" \\
  --bundle "offline/$1/ubuntu-amd64.zip" --cache /tmp/cache > offline.env
source offline.env
python3 -ISB setup.py --stage-install --offline --target ubuntu-amd64 --edition "$1"
(cd server/installation/Autograde-Institution-Python; sha256sum --quiet -c SHA256SUMS)
python3 -IB stage.py guest "$1"
app=server/installation/Autograde-Institution-Python
"$app/.venv/bin/python" -IB -m pip install --require-hashes --only-binary=:all: -q -r qa.txt
"$app/.venv/bin/python" -IB -m pip check
"$app/.venv/bin/python" -IB -c 'import pytest,autograde,cryptography,sys;assert autograde.__file__.startswith(sys.prefix+"/")'
rm -rf -- cache offline runtime.tar node.tgz setup.zip "$app/source/web/.next/cache"
"""

def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def kit_from_setup(setup, edition):
    with ZipFile(BytesIO(setup)) as outer:
        inner = outer.read("Autograde-Python-Institution-R10.49.19.zip")
    with ZipFile(BytesIO(inner)) as archive:
        kit = archive.read(edition + "/Autograde-Institution-Python.tar.gz")
    require(sha256(kit).hexdigest() == KITS[edition], "Unexpected release")
    return kit, inner


def inputs(args):
    from build_python_acceptance import _requirements
    from hashlib import file_digest
    with args.lab.open("rb") as raw:
        require(file_digest(raw, "sha256").hexdigest() == LAB, "Use the reviewed Ubuntu Lab ZIP")
        with ZipFile(raw) as lab:
            setup = lab.read("operations/Autograde-Python-Setup-R10.49.19.zip")
            offline = f"offline/{args.edition}/ubuntu-amd64.zip"
            bundle = lab.read("operations/" + offline)
    kit, _ = kit_from_setup(setup, args.edition)
    with tarfile.open(fileobj=BytesIO(kit), mode="r:gz") as archive:
        qa = _requirements(archive.extractfile(APP.name + "/source/uv.lock").read())
    data = {"setup.zip": setup, offline: bundle, "runtime.tar": args.runtime.read_bytes(),
            "node.tgz": args.node.read_bytes(), "qa.txt": qa, "stage.py": Path(__file__).read_bytes()}
    for name, expected in (("setup.zip", SETUP), (offline, BUNDLES[args.edition]),
                           ("runtime.tar", RUNTIME), ("node.tgz", NODE)):
        require(sha256(data[name]).hexdigest() == expected, "Unexpected " + name)
    data["inputs.sha256"] = "".join(f"{sha256(v).hexdigest()}  {k}\n" for k, v in data.items()).encode()
    return data


def guest(edition):
    sys.path.insert(0, str(SOURCE / "scripts/deploy"))
    import deploy
    from deployment_config import render_installation, RUNTIME_DIRECTORIES, validate_profile
    values = json.loads((SOURCE / "config/deployment/institution-ubuntu.example.json").read_bytes())
    values.update(installation_id="class-qa", google_client_enabled=edition == "google", install_dir=str(APP),
                  runner_image="docker.io/library/python@sha256:0f5b26b9518d002b6173fd61daad821fa340635ebfec5bba471013f9ca114579",
                  worker_count=8)
    profile = validate_profile(values)
    for name in RUNTIME_DIRECTORIES:
        (APP / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    (APP / "pilot.csv").write_text(render_installation(profile, SOURCE, APP)["pilot.csv"])
    manifest = deploy.source_files(SOURCE)
    deploy.require_google_runtime(profile, SOURCE, manifest)
    wheel = deploy._server_wheel(manifest)
    require(wheel, "Server wheel missing")
    deploy.build_runtime(APP, profile, wheel, {key: shutil.which(key) for key in ("node", "npm")})
    state = dict(web_runtime_sha256=deploy.web_runtime_digest(APP), source_manifest=manifest)
    deploy.verify_installed_web(APP, state)
    (APP / "qa.json").write_text(json.dumps(dict(edition=edition, web=state["web_runtime_sha256"],
                                               wheel=sha256((SOURCE / wheel).read_bytes()).hexdigest())))


def validate_image(image, *, runid=None):
    """Reject unexpected mounts or background health commands before creating a container."""
    require(re.fullmatch("sha256:[0-9a-f]{64}", image), "Local Ubuntu image ID required")
    details, = json.loads(subprocess.check_output(["docker", "image", "inspect", image], timeout=20))
    config = details["Config"]
    require(details["Id"] == image and details["Os"] == "linux" and details["Architecture"] == "amd64"
            and not config.get("Volumes") and not config.get("Healthcheck"), "Unexpected Ubuntu image settings")
    if runid is not None:
        require(re.fullmatch("[0-9a-f]{24}", runid) and (config.get("Labels") or {}).get("autograde.qa") == runid,
                "Incorrect Ubuntu QA image")


def build(args):
    sys.path.insert(0, str(ROOT / "scripts"))
    validate_image(args.ubuntu)
    data = inputs(args)
    with args.record.open("x") as out:
        runid = secrets.token_hex(12)
        cmd = ["docker", "create", "-i", *FLAGS, "--label", "autograde.qa=" + runid, args.ubuntu,
               "-c", PREPARE, "_", args.edition]
        cid = subprocess.check_output(cmd, text=True, timeout=20).strip()
        require(re.fullmatch("[0-9a-f]{64}", cid), "No container ID")
        try:
            with subprocess.Popen(["docker", "start", "-ai", cid], stdin=subprocess.PIPE) as child:
                with child.stdin, tarfile.open(mode="w|", fileobj=child.stdin) as archive:
                    for name, content in data.items():
                        item = tarfile.TarInfo(name)
                        item.mode, item.size = 0o600, len(content)
                        archive.addfile(item, BytesIO(content))
                require(child.wait(timeout=900) == 0, "Offline installation failed")
            image = subprocess.check_output(["docker", "commit", cid], text=True, timeout=180).strip()
            require(re.fullmatch("sha256:[0-9a-f]{64}", image), "Invalid stage ID")
            json.dump(dict(image=image, runid=runid, ubuntu=args.ubuntu, edition=args.edition,
                           lab=LAB, kit=KITS[args.edition], node=NODE, python=RUNTIME), out)
            print("Prepared Ubuntu", args.edition, image)
        finally:
            subprocess.run(["docker", "rm", "-f", cid], check=True, timeout=30)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:2] == ["guest"]:
        guest(sys.argv[2])
    else:
        parser = ArgumentParser(description=__doc__)
        for flag in ("lab", "node", "runtime", "record"):
            parser.add_argument("--" + flag, required=True, type=Path)
        parser.add_argument("--edition", choices=BUNDLES, required=True)
        parser.add_argument("--ubuntu", required=True)
        build(parser.parse_args())
