"""Preserve the R10.49.48 companion and verify its policy is now the default."""
from hashlib import sha256
import os
from pathlib import Path
import runpy
from zipfile import ZipFile
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
lab = SimpleNamespace(**runpy.run_path(str(ROOT / "scripts/portal_lab_proxy.py")))
TEMPLATE = "config/nginx-autograde-portal.conf.example"
# Both .48 editions shipped the same proxy template as the .42 update.
ORIGINAL = (ROOT / "scripts/classroom_releases/r10.49.42" / TEMPLATE).read_text(encoding="utf-8")


def test_current_installer_already_includes_the_reviewed_policy():
    assert sha256(ORIGINAL.encode()).hexdigest() == "2bd48e1512a6a762312d1e7c332bf4eecd31b69ddf31d9e3120ccfd646831d10"
    reviewed = lab.render(ORIGINAL)
    assert sha256(reviewed.encode()).hexdigest() == "5129fdc363568ddba33600b94ab1f6c45b7307800f67d800d8e056b329ef2837"
    # The installer already had a submission-check note absent from the companion.
    upload = "    # upload handler rather than creating a second copy in client_body_temp_path.\n"
    baseline = reviewed.replace(upload, upload + (
        "    # Preserve Idempotency-Key and Autograde-Expected-Latest as received.\n"
        "    # Do not set them to constants or log them. The submission-check command\n"
        "    # makes two zero-length POST requests through this exact location.\n"
    ))
    assert sha256(baseline.encode()).hexdigest() == "9ca09f67496a96597e0109f4eff062185aa22eea927a3414c200c9dda01a2b5d"
    current = (ROOT / TEMPLATE).read_text(encoding="utf-8")
    # Keep the shipped companion reproducible. Only a session zone and three
    # locations ahead of the existing logout handler may differ in the installer.
    logout_zone = lab.ZONE.replace("portal_enroll", "portal_logout")
    session_zone = "limit_req_zone $binary_remote_addr zone=portal_session:2m rate=24r/s;\n"
    logout = lab.ENROLL.replace("enroll", "logout")
    prefix, suffix = baseline.replace(logout_zone, logout_zone + session_zone).split(logout)
    assert current.startswith(prefix) and current.endswith(logout + suffix)
    overlay = current[len(prefix):-len(logout + suffix)]
    proxy = logout[logout.index("        proxy_pass "):]
    expected = (
        "    location = /student/api/session {\n"
        "        limit_except GET { deny all; }\n"
        "        limit_req zone=portal_session burst=160 nodelay;\n"
        + proxy
        + "    location ~ ^/(?:student(?:/account)?|courses/[a-z0-9_-]+/(?:assignments|portal|results|materials|exam-papers))$ {\n"
        "        limit_except GET { deny all; }\n"
        "        limit_req zone=portal_pages burst=160 nodelay;\n"
        + proxy
        + logout.replace("= /student/api/logout", "~ ^/(?:student|courses/[a-z0-9_-]+(?:/(?:materials|exam-papers))?)/logout$")
    )
    assert "".join(line for line in overlay.splitlines(keepends=True) if not line.lstrip().startswith("#")) == expected
    with pytest.raises(ValueError):
        lab.render(current)


def test_only_dedicated_student_posts_added(tmp_path):
    conf = tmp_path / "nginx.conf"
    output = tmp_path / "review.conf"
    conf.write_bytes(ORIGINAL.encode())
    assert lab.generate(conf, output) == sha256(output.read_bytes()).hexdigest()
    assert conf.read_bytes() == ORIGINAL.encode()
    if os.name == "posix":
        assert (output.stat().st_mode & 0o077) == 0
    result = output.read_text()
    before, after = (part.split("\nserver {\n") for part in (ORIGINAL, result))
    assert after[-1] == before[-1]
    assert lab.LOGIN in after[1]
    for action in ("register", "activate"):
        key = f"portal_{action}"
        assert result.count(key) == 2
        assert f"limit_req_zone $binary_remote_addr zone={key}:2m rate=10r/s;" in after[0]
        form = after[1].split(f"    location = /student/api/{action} {{\n")[1].split("\n    }")[0]
        assert f"limit_req zone={key} burst=64 nodelay;" in form
        assert "limit_except POST { deny all; }" in form
        assert "client_body_buffer_size 64k;" in form
        assert "access_log off;" in form and "error_log /dev/null crit;" in form
        assert "proxy_pass http://127.0.0.1:18081;" in form
    with pytest.raises(ValueError):
        lab.render(result)


@pytest.mark.parametrize(("from_text", "to_text"), [
    ("portal_signin:1m", "none:1m"), ("burst=64 delay=4", "burst=64 nodelay"),
    ("portal_enroll:2m", "other:2m"), ("limit_except POST", "limit_except GET"),
    ("portal_enroll burst=64", "portal_enroll burst=128"),
    ("127.0.0.1:18081", "other.host:18081"),
    ("127.0.0.1:18081", "127.0.0.1:65536"),
    ("location = /student/api/logout", "location = /student/api/activate"),
    ("location = /student/api/logout", "location = /student/api/register"),
    ("server {\n", "server   {\n"), ("\n", "\r\n"),
    ("portal_web:10m rate=10r/s;", "portal_web:10m rate=5000r/s;"),
])
def test_unrecognized_policy_fails_closed(from_text, to_text, tmp_path):
    source = tmp_path / "nginx.conf"
    dest = tmp_path / "result"
    source.write_bytes(ORIGINAL.replace(from_text, to_text).encode())
    with pytest.raises(ValueError):
        lab.generate(source, dest)
    assert not dest.exists()


def test_preserves_rendered_local_port():
    result = lab.render(ORIGINAL.replace("127.0.0.1:18081", "127.0.0.1:51703"))
    assert "127.0.0.1:18081" not in result
    assert result.count("127.0.0.1:51703") == ORIGINAL.count("127.0.0.1:18081") + 2


def test_never_overwrites_input_or_old_output(tmp_path):
    src = tmp_path / "source"
    src.write_bytes(ORIGINAL.encode())
    dst = tmp_path / "review"
    dst.write_bytes(b"existing")
    for dest in (src, dst):
        with pytest.raises(FileExistsError):
            lab.generate(src, dest)
    assert dst.read_bytes() == b"existing" and src.read_bytes() == ORIGINAL.encode()


def test_review_tool_is_reproducible_and_has_no_installation_data(tmp_path):
    tool = SimpleNamespace(**runpy.run_path(str(ROOT / "scripts/build_portal_lab_proxy.py")))
    folder = tmp_path / "delivery"
    pin = tool.build(folder)
    assert pin == tool.build(folder, check=True)
    archive = folder / (tool.NAME + ".zip")
    assert archive.read_bytes() == tool.package()
    with ZipFile(archive) as package:
        assert sorted(package.namelist()) == ["README.md", "SHA256SUMS", "portal_lab_proxy.py"]
        for row in package.read("SHA256SUMS").decode().splitlines():
            digest, name = row.split("  ")
            assert sha256(package.read(name)).hexdigest() == digest
    with pytest.raises(FileExistsError):
        tool.build(folder)
    archive.write_bytes(archive.read_bytes() + b"altered")
    with pytest.raises(ValueError):
        tool.build(folder, check=True)


@pytest.mark.skipif(os.name != "posix", reason="Nginx deployment targets POSIX")
def test_refuses_source_and_output_symlinks(tmp_path):
    src = tmp_path / "source"
    src.write_bytes(ORIGINAL.encode())
    link = tmp_path / "link"
    link.symlink_to(src)
    with pytest.raises(ValueError):
        lab.generate(link, tmp_path / "review")
    with pytest.raises(FileExistsError):
        lab.generate(src, link)
    assert src.read_bytes() == ORIGINAL.encode()
