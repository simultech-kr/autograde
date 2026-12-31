"""Assembly checks independent of Docker and the Mac-specific launch smoke test."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import prepare_bicycle_portal as portal
finally:
    sys.path.pop(0)


def test_copied_trial_uses_asgi_and_keeps_the_original_pinned(tmp_path):
    official = portal.ROOT / "scripts/faculty_live.py"
    old = official.read_bytes()
    portal.stage_host(tmp_path)
    launcher = (tmp_path / "faculty_live.py").read_text(encoding="utf-8")
    adapter = (tmp_path / "mac_room.py").read_text(encoding="utf-8")
    assert launcher.index("sys.path.insert") < launcher.index("import mac_room")
    assert "server_factory=create_asgi_server" in launcher
    assert 'http_server = "uvicorn-asgi"' in adapter
    assert "mac_room.verify(web, api, TrialError)" in launcher
    for code in (launcher, adapter):
        compile(code, "copy", "exec")
    assert official.read_bytes() == old


def test_role_desk_only_inserts_code_as_text():
    page = portal.desk('</textarea><script id="bad">x</script>')
    assert '<script id="bad">' not in page and "&lt;/textarea&gt;" in page
    assert page.count("DESK_NONCE") == 2 and page.count("REMAINING_SECONDS") == 1
    assert page.count("guide(snapshot);") == 1
    assert "등록 ZIP" not in page and "예제 초안 만들기" in page
    assert "시연 종료" in page and "기본 예제 한 줄 수정" in page
    assert "자전거 요금 조건 바꾸기" in page and "25분 무료" in page
    assert "기본 예제는 아래 연습 코드, 다른 요금은 새 초안의 오답" in page


def test_destination_is_never_overwritten(tmp_path):
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "missing")
    data = tmp_path / "other"
    data.write_bytes(b"keep this")
    for dest in (tmp_path, link, data):
        with pytest.raises(ValueError, match="기존 폴더"):
            portal.provision(dest, data, data)
    assert link.is_symlink() and data.read_bytes() == b"keep this"


def test_only_server_and_web_build_inputs_are_staged(tmp_path):
    portal.copy_sources(tmp_path)
    assert (tmp_path / "web/tests/fixtures.ts").is_file()
    assert (tmp_path / "src/autograde/workshops/python_bicycle/instructor/partial.py").is_file()
    for entry in tmp_path.rglob("*"):
        assert not entry.is_symlink()
        assert not entry.name.startswith(".")
        assert entry.suffix not in {".zip", ".key", ".csv", ".db", ".sqlite3", ".pem", ".pyc"}
