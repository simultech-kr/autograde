"""Guest only. Compare Installed-Pack and the shipped School Inspect on a disposable Ubuntu build."""
from base64 import b64decode, b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def _snapshot(root):
    # Limit observations to package payloads in the freshly built fixture.
    result = {}
    for base in (root / "source/web/node_modules", root / ".venv/lib/python3.12/site-packages"):
        assert base.resolve(strict=True) == base and base.is_dir()
        for path in base.rglob("*"):
            s = path.lstat()
            result[path] = (s.st_mode, s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    assert len(result) > 1000
    return result


def _run(tool, root, *flags, code):
    with TemporaryDirectory() as tmp:
        proc = subprocess.run(["/usr/bin/python3.12", "-ISB", tool, "--root", root, *flags], cwd=tmp,
                              env=dict(HOME=tmp, TMPDIR=tmp, PATH="/usr/bin:/bin", LANG="C.UTF-8"),
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=210)
        assert proc.returncode == code, (tool.name, proc.returncode, code)
        assert not proc.stderr and 0 < len(proc.stdout) < 256 << 10
        assert all(str(p).encode() not in proc.stdout for p in (root, tool.parent, tmp))
        return proc.stdout


def _compare(tool, inspect, root, dest, edition, target, *, changed):
    before = _snapshot(root)
    old, new = dest / "school", dest / "standalone"
    code = int(changed)
    expected = {"review.json"} if changed else {"review.json", "installed.cdx.json"}
    original = _run(inspect, root, "--expect", edition, "--save", old, code=code)
    assert (old / "report.json").read_bytes() == original
    row = json.loads(original)
    assert row["ok"] is (not changed) and row["installation"] == "verified"
    assert row["packages"] == ("difference" if changed else "verified")
    assert (row["edition"], row["target"]) == (edition, target)
    actual = _run(tool, root, "--save", new, code=code)
    assert (new / "review.json").read_bytes() == actual
    for folder, names in ((old, expected | {"report.json"}), (new, expected)):
        assert folder.stat().st_mode & 0o777 == 0o700 and set(os.listdir(folder)) == names
        for path in folder.iterdir():
            assert path.is_file() and not path.is_symlink() and path.stat().st_mode & 0o777 == 0o600
    assert _snapshot(root) == before
    prior, report = json.loads((old / "review.json").read_bytes()), json.loads(actual)
    assert dict(prior, checked_at=report["checked_at"]) == report
    assert report["code"] == ("difference" if changed else "ok")
    if changed:
        return {"difference.json": actual}
    bom = (new / "installed.cdx.json").read_bytes()
    assert bom == (old / "installed.cdx.json").read_bytes()
    return {"installed.cdx.json": bom, "review.json": actual}


def observe(root, tool, edition, target):
    # INSPECT_BYTES and TOOL_PIN are prepended by the host with the reviewed inputs.
    assert __debug__ and os.getuid() == os.geteuid() == 1000
    assert root.resolve(strict=True) == root and tool.resolve(strict=True) == tool and not tool.is_relative_to(root)
    assert sha256(tool.read_bytes()).hexdigest() == TOOL_PIN
    inspect = tool.with_name("Inspect.pyz")
    with inspect.open("xb") as stream:
        stream.write(b64decode(INSPECT_BYTES, validate=True))
    with TemporaryDirectory() as tmp:
        clean = Path(tmp) / "clean"
        changed = Path(tmp) / "changed"
        clean.mkdir()
        changed.mkdir()
        files = _compare(tool, inspect, root, clean, edition, target, changed=False)
        # Change one byte in each package body. Leave manifests, sizes and file timestamps intact.
        originals = {}
        try:
            for name in (".venv/lib/python3.12/site-packages/h11/__init__.py",
                         "source/web/node_modules/client-only/error.js"):
                path = root / name
                assert path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
                data, info = path.read_bytes(), path.stat()
                originals[path] = data
                path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
                os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
            files.update(_compare(tool, inspect, root, changed, edition, target, changed=True))
        finally:
            for path, data in originals.items():
                path.write_bytes(data)
        before = _snapshot(root)
        assert files["installed.cdx.json"] == _run(tool, root, "--cyclonedx", code=0)
        assert before == _snapshot(root) and sha256(tool.read_bytes()).hexdigest() == TOOL_PIN
    return {name: b64encode(raw).decode("ascii") for name, raw in files.items()}
