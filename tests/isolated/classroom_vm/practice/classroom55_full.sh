#!/bin/bash
# Runs after the isolated deploy55.sh checks, in the same unprivileged guest.
set -euo pipefail
test "$(uname -sm)" = "Linux aarch64"
grep -qw 'init=/usr/sbin/ag-init' /proc/cmdline
test -f "$HOME/grader.json"
cd "$HOME"
node --version
python3.12 -IB -m venv checks
checks/bin/python -IB -m pip install -q --no-index --no-deps --disable-pip-version-check wheels/*.whl
for edition in standard google; do
    echo "START $edition"
    kit="media55/Autograde-Classroom-R10.49.55-$edition-ubuntu-arm64.zip"
    unzip -q "$kit" 'server/*' -d "$edition"
    (cd "$edition/server" && sha256sum --quiet -c SHA256SUMS)
    # The QA imports and the installed service both come from this edition's kit.
    test ! -e src
    unzip -p "$edition/server/Autograde-Compact-$edition-ubuntu-arm64.zip" server.tar.gz |
        tar -xzf - --strip-components=2 Autograde-Institution-Python/source/src
    checks/bin/python -IB - install --edition "$edition" --media "$HOME/$edition" --output "$HOME/$edition.json" <<'PY'
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

home = Path.cwd()
sys.path.insert(0, str(home / "tests/isolated"))
import check_account_release as app


def from_server(media, work, number, edition, target):
    assert number == 55 and target == "ubuntu-arm64" and media == home / edition
    assert app.install.grader_for(target) == json.loads((home / "grader.json").read_bytes())["runner_image"]
    server = media / "server"
    return SimpleNamespace(kits=server, edition=edition, release=number, page=None,
                           tool=server / "Autograde-Setup.pyz", sha256=app.current.SETUP_PIN,
                           operations=server / "Autograde-Operate.pyz", operations_sha256=app.current.OPERATIONS_PIN)


with patch.object(app, "inputs", from_server):
    raise SystemExit(app.main())
PY
    mv src "$edition/qa-src"
    docker ps -aq > containers
    test ! -s containers
    find /tmp \( -name 'ag-setup-*' -o -name 'ag-first-*' -o -name 'ag-account-*' \) -print -quit > residue
    test ! -s residue
    test "$(stat -c %s "$edition.json")" -lt 64000
    sha256sum "$edition.json"
    if [ "$edition" = standard ]; then offset=1; else offset=2; fi
    dd if="$edition.json" of=/dev/vdb seek="$offset" bs=1M conv=notrunc status=none
    sync
    echo "CLEAN $edition"
done
echo FINISHED
