"""Exercise an installed Linux student package with a disposable local server."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_linux_python_classroom(isolated_image, isolated_runtime, request):
    directory = request.config.getoption("--linux-ide-package")
    if not directory:
        pytest.skip("Requires --linux-ide-package with the installed Ubuntu IDE")
    if sys.platform != "linux" or os.getuid() == 0:
        pytest.fail("Use a non-root Linux QA account for this installed-package test")
    package = Path(directory).resolve(strict=True)
    manifest = json.loads((package / "linux-package.json").read_bytes())
    assert manifest["platform"] == "linux" and manifest["lifecycle"] == "shared"
    assert manifest["editorRoot"] == "editor/app" and manifest["node"] == "runtime/bin/node"
    extension = package / "editor/app/extensions/autograde"
    subprocess.run([
        package / "runtime/bin/node", ROOT / "scripts/ide/check-linux-python-ux.cjs", package,
    ], timeout=30, check=True)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session:
        web, api, course, _, pins, admin, _ = session
        assert api.server_address[0] == "127.0.0.1"
        root = admin.paths.root
        assignment = demo["rehearse"](*session)
        token = demo["claim"](web, course, "990003", pins["990003"], assignment)
        result = subprocess.run([
            package / "runtime/bin/node", ROOT / "scripts/ide/check-python-workshop.cjs", extension,
        ], input=json.dumps({"origin": api.public_base_url, "claim": token, "assignment": assignment}),
            text=True, stdout=subprocess.PIPE, timeout=360, check=True)
        report = json.loads(result.stdout)
        assert report["version"] == manifest["extensionVersion"]
        assert report["scores"] == [60, 100] and report["localRequests"] == 0
        assert report["feedback"] == ["main.py:1:8", "main.py:3"]
        assert report["material"] == {"downloaded": 1, "reused": 1}
        print("Linux IDE", report)
    assert not root.exists()
