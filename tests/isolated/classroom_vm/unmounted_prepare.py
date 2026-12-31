"""Stream reviewed builder inputs. No Docker bind mounts on the host trial directory."""
from hashlib import sha256
from pathlib import Path
import subprocess

from scripts.institution_receiving.receive import _write
from scripts.qa_files import _read, _require

PINS = {
    "prepare.sh": "2ed8da7909da56efb84f805ce9cab9b397558b655609ffb097eededdbc301f1d",
    "assemble": "791a6625110487ba87e03547c00ea7425a728ab5248a17539dc5cae0c6fb6aa1",
    "ag-init": "d11dbdb877ce4a3d2f1388da51af05cc49350ac0f48b7ce9bf36facd2e71d48a",
    "boot.swift": "a2d0569b814ea59db115b7fd3da31e7eaf3244e9538458cf35a9afadf97f439a",
}
ERROR = "Review the ARM64 builder and stream inputs before starting a new VM."
# Consume exact byte counts on stdin, leaving the Ubuntu export for the original assembler.
STREAM = r'''inputs=("$tools/assemble" "$tools/ag-init" "$tools/ag-trial" "$sandbox/node.tgz")
parts=()
for part in "${inputs[@]}"; do
    digest=$(/usr/bin/shasum -a 256 < "$part")
    parts+=("$(/usr/bin/stat -f %z "$part")" "${digest:0:64}")
done
[[ "${parts[7]}" == "$node_pin" ]] || fail 'Node archive changed.'
{ cat "${inputs[@]}" && engine export "$builder"; } |
    engine run --rm --pull=never --network none -i --label "autograde.qa=$token" \
        "$image" /bin/bash -ec '
            umask 077
            mkdir /helpers /inputs
            for item in /helpers/assemble /helpers/ag-init /helpers/ag-trial /inputs/node.tgz; do
                python3.12 -ISB -c "import os, sys
remaining = int(sys.argv[1])
while remaining:
    data = os.read(0, min(remaining, 1 << 20))
    if not data:
        sys.exit(1)
    sys.stdout.buffer.write(data)
    remaining -= len(data)" "$1" > "$item"
                printf "%s  %s\n" "$2" "$item" | sha256sum -c --strict --status -
                shift 2
            done
            umask 022
            exec /bin/bash /helpers/assemble
        ' pack "${parts[@]}" |
'''


def builder(template):
    _require(sha256(template).hexdigest() == PINS["prepare.sh"], ERROR)
    before, rest = template.split(b'engine export "$builder" |\n')
    _, after = rest.split(b'        "$image" /bin/bash /helpers/assemble |\n')
    return before + STREAM.encode() + after


def provision(plan, command, arch, base, flag, node):
    _require(command == "practice/prepare.py" and arch == "arm64" and flag == "--node"
             and base.parent.resolve(strict=True) == base.parent and not base.exists()
             and node.resolve(strict=True) == node, ERROR)
    plan._command("fast_update.py", "prepare", base)
    folder = base / "classroom_vm"
    for name, pin in PINS.items():
        _require(sha256(_read(folder / name, 16384)).hexdigest() == pin, ERROR)
    _require(_read(folder / "ag-trial", 16384) == plan.arm.run.GUEST.encode(), ERROR)
    assembly = folder / "assemble"
    assembly.write_bytes(_read(assembly, 16384).replace(b"truncate -s 10G", b"truncate -s 16G"))
    script = folder / "prepare.sh"
    script.write_bytes(builder(_read(script, 16384)))
    boot = Path(subprocess.check_output(["/bin/bash", script, node, base], text=True,
                                        stdin=subprocess.DEVNULL).strip())
    _require(boot.parent == base and (boot / "boot").is_file(), ERROR)
    _write(base / "path", (str(boot) + "\n").encode())
