"""The launcher verifies one offline notice document, not historical web counts."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_static_notices as notices
finally:
    sys.path.pop(0)


@pytest.fixture
def bundle(monkeypatch):
    old = b"<html>historical scope</html>"
    files = {"public/demo.js": b"console.log('lesson')"}
    packages = {}
    for name, version in notices.PACKAGES.items():
        path = f"licenses/{name}/LICENSE"
        files[path] = f"MIT {name} & <script>unsafe</script>\n".encode()
        packages[name] = dict(license=path, version=version, spdx="MIT", tree_sha256="1" * 64)
    inventory = dict(packages=packages, files={k: sha256(v).hexdigest() for k, v in files.items()})
    files["inventory.json"] = json.dumps(inventory).encode()
    monkeypatch.setattr(notices, "ORIGINAL_SHA256", sha256(old).hexdigest())
    monkeypatch.setattr(notices, "INVENTORY_SHA256", sha256(files["inventory.json"]).hexdigest())
    return old, inventory, files


def test_verified_page_embeds_exact_notices_separate_from_prior_distribution(bundle):
    old, inventory, files = bundle
    docs = notices.documents(*bundle)
    assert docs == notices.documents(old, inventory, dict(reversed(list(files.items()))))
    assert docs["notices/original-10.49.2.html"] == old
    assert docs["notices/static-inventory.json"] == files["inventory.json"]
    report = json.loads(docs["notices/static-portal.json"])
    assert report["release"] == "10.49.4" and report["original_release"] == "10.49.2"
    assert report["production_approved"] is report["license_review_complete"] is False
    assert report["files"] == inventory["files"]
    assert [record["key"] for record in report["packages"]] == ["react", "react-dom", "scheduler"]
    assert [record["sha256"] for record in report["supplemental"]] == [
        "4919cfb14a73cd64fcef67b107613970cf1659a09aa675dba31314f373bc7204",
        "998ce04fb8ad9dedb0bc1b44938f8c3dcf1089780fa105ce1c8c30fb5554d78c",
        "f2b3ad16a2033c21396032ff826d30b820979c1cec89bd36029edd74f1ad3779",
        "74baf34496c290dd3b44efca41d040893117c9c1a901c2831b629c9cf235ceb1",
        "61c528dbcae262013d1408cd24e7f9e6ab224c34752049f65c2b8eff033d3d2c",
    ]
    page = docs["notices/START.html"].decode()
    assert len(page.encode()) < 64 << 20
    assert "historical scope" not in page and 'href="original-10.49.2.html"' in page
    assert "default-src 'none'" in page and "<script" not in page and "unsafe-inline" not in page
    style = re.search("<style>(.*?)</style>", page, re.S)[1]
    csp = b64encode(sha256(style.encode()).digest()).decode()
    assert f"style-src 'sha256-{csp}'" in page
    references = {"notices/Autograde-Python.cdx.json", "notices/classroom-runtime.json"}
    for href in re.findall('href="([^"]+)"', page):
        if href.startswith("#"):
            assert f'id="{href[1:]}"' in page
        else:
            assert "notices/" + href in set(docs) | references
    items = report["packages"] + report["supplemental"]
    inline = re.findall("<pre><code>(.*?)</code></pre>", page, re.S)
    assert len(items) == len(inline) == 8
    for item, text in zip(items, inline):
        raw = docs[item["file"]]
        assert raw == unescape(text).encode()
        assert len(raw) == item["bytes"] and sha256(raw).hexdigest() == item["sha256"]
        if item in report["packages"]:
            assert raw == files[inventory["packages"][item["key"]]["license"]]


@pytest.mark.parametrize("incorrect", ["old", "object", "manifest", "extra", "missing", "asset", "text", "studio"])
def test_mutations_stop_generation(bundle, incorrect, monkeypatch, tmp_path):
    old, inventory, files = bundle
    if incorrect == "old":
        old += b"!"
    elif incorrect == "object":
        inventory["packages"]["react"]["version"] = "changed"
    elif incorrect == "manifest":
        files["inventory.json"] += b" "
    elif incorrect == "extra":
        files["student.csv"] = b"private"
    elif incorrect == "missing":
        del files["licenses/react/LICENSE"]
    elif incorrect == "asset":
        files["public/demo.js"] = b"other"
    elif incorrect == "text":
        files["licenses/react/LICENSE"] += b"!"
    elif incorrect == "studio":
        other = tmp_path / "notices.json"
        other.write_bytes(notices.SUPPLEMENT.read_bytes() + b" ")
        monkeypatch.setattr(notices, "SUPPLEMENT", other)
    with pytest.raises(ValueError):
        notices.documents(old, inventory, files)
