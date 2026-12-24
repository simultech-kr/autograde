"""The Mac trial acceptance check must fail on a real or partially configured classroom."""
import json
from pathlib import Path
import runpy

import pytest


ROOT = Path(__file__).resolve().parents[2]
CHECKS = runpy.run_path(str(ROOT / "tests/isolated/check_mac_instructor_sessions.py"))
require_local_seat = CHECKS["require_local_seat"]
PORTAL = "http://127.0.0.1:20123"
API = "http://127.0.0.1:20124"
SETTINGS = {
    "autograde.discovery.enabled": False,
    "autograde.discovery.trustedServers": [],
    "autograde.studentPortalBaseUrl": PORTAL,
    "autograde.serviceBaseUrl": API,
}


def write_seat(root, settings):
    path = root / "current/r/user-data/User/settings.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(settings), encoding="utf-8")
    return path


def test_receives_exact_local_origins_and_explicitly_disabled_discovery(tmp_path):
    write_seat(tmp_path, {**SETTINGS, "editor.tabSize": 4})
    require_local_seat(tmp_path.resolve(), PORTAL, API)
    with pytest.raises(ValueError):
        require_local_seat(tmp_path.resolve(), API, PORTAL)


@pytest.mark.parametrize("key", SETTINGS)
def test_rejects_implicit_defaults(tmp_path, key):
    write_seat(tmp_path, {k: v for k, v in SETTINGS.items() if k != key})
    with pytest.raises(ValueError):
        require_local_seat(tmp_path.resolve(), PORTAL, API)


@pytest.mark.parametrize("enabled,servers", [
    (True, []), (False, ["not-a-demo"]), (0, []), ("false", []), (False, None),
])
def test_rejects_stale_machine_state(tmp_path, enabled, servers):
    write_seat(tmp_path, {**SETTINGS, "autograde.discovery.enabled": enabled,
                          "autograde.discovery.trustedServers": servers})
    with pytest.raises(ValueError):
        require_local_seat(tmp_path.resolve(), PORTAL, API)


@pytest.mark.parametrize("origin", [PORTAL, "https://example.invalid:20124",
                                     "http://127.0.0.1:80", API + "/path"])
def test_a_matching_address_must_still_be_a_distinct_local_origin(tmp_path, origin):
    write_seat(tmp_path, {**SETTINGS, "autograde.serviceBaseUrl": origin})
    with pytest.raises(ValueError):
        require_local_seat(tmp_path.resolve(), PORTAL, origin)


@pytest.mark.parametrize("success", [True, False])
def test_interruption_evidence_never_logs_unfamiliar_labels_or_page_data(tmp_path, capsys, success):
    seat = tmp_path / "seat"
    seat.mkdir()
    (tmp_path / "fixture.log").write_text("first\nspawn\nprivate-token\ncleanup-32\n", encoding="utf-8")

    class Page:
        visible = False

        def bring_to_front(self):
            self.visible = True

        def wait_for_function(self, expression, *, arg, polling, timeout):
            assert self.visible and arg == "interrupted" and polling > 0 and timeout > 0
            if not success:
                raise TimeoutError

        def evaluate(self, expression, *args):
            if expression == "() => state?.seat":
                return "interrupted" if success else "private-page-data"
            return True

    if success:
        CHECKS["interruption_state"](Page(), seat, "interrupted")
    else:
        with pytest.raises(TimeoutError):
            CHECKS["interruption_state"](Page(), seat, "interrupted")
    log = capsys.readouterr().out
    assert "first,spawn,cleanup-32" in log and "private" not in log
    assert ("portal interrupted" in log) == success
    assert ("portal unknown" in log) != success


def test_restarted_window_accepts_only_a_single_local_cdp_endpoint(tmp_path):
    marker = tmp_path.resolve() / "DevToolsActivePort"
    suffix = "/devtools/browser/01234567-89ab-cdef-0123-456789abcdef"
    marker.write_text("12345\n" + suffix, encoding="ascii")
    assert CHECKS["workbench_endpoint"](marker) == "ws://127.0.0.1:12345" + suffix
    for invalid in ("80\n" + suffix, "65536\n" + suffix, "12345\n//example.invalid",
                    "12345\n" + suffix + "?extra", "12345\n" + suffix + "\nextra"):
        marker.write_text(invalid, encoding="ascii")
        with pytest.raises(ValueError):
            CHECKS["workbench_endpoint"](marker)


@pytest.mark.parametrize("response", ["correct", "redirect", "unrelated", "changed-file"])
def test_workbench_handshake_binds_the_http_target_to_its_private_marker(monkeypatch, tmp_path, response):
    marker = tmp_path.resolve() / "DevToolsActivePort"
    suffix = "/devtools/browser/01234567-89ab-cdef-0123-456789abcdef"
    marker.write_text("32145\n" + suffix, encoding="ascii")
    origin = CHECKS["workbench_origin"]
    closed = []

    class Loopback:
        status = 302 if response == "redirect" else 200

        def __init__(self, host, port, timeout):
            assert (host, port) == ("127.0.0.1", 32145) and timeout > 0

        def request(self, verb, target):
            assert (verb, target) == ("GET", "/json/version/")

        def getresponse(self):
            return self

        def read(self, limit):
            assert 0 < limit <= 16385 and response != "redirect"
            if response == "changed-file":
                marker.write_text("32146\n" + suffix, encoding="ascii")
            url = ("ws://127.0.0.1:32145" + suffix if response != "unrelated"
                   else "ws://127.0.0.1:32146" + suffix)
            return json.dumps({"webSocketDebuggerUrl": url}).encode("ascii")

        def close(self):
            closed.append(True)

    monkeypatch.setitem(origin.__globals__, "HTTPConnection", Loopback)
    if response == "correct":
        assert origin(marker) == "http://127.0.0.1:32145"
    else:
        with pytest.raises(ValueError):
            origin(marker)
    assert closed == [True]


@pytest.mark.parametrize("fail_step", ["original", "copy", None])
def test_prepared_ide_checks_both_signatures_and_never_reuses_source(monkeypatch, tmp_path, fail_step):
    home = tmp_path.resolve() / "private-home"
    (home / "Library/Caches").mkdir(parents=True)
    source = tmp_path.resolve() / "Autograde IDE.app"
    source.mkdir()
    target = home / "Library/Caches/info.cbchoi.autograde.class" / ("a" * 64) / source.name
    events = []

    def verify(path):
        assert path.is_dir() and path in (source, target)
        events.append("original" if path == source else "copy")
        if fail_step == events[-1]:
            raise ValueError("invalid signature")

    def clone(command, **options):
        assert command == ["/bin/cp", "-cR", source, target] and options["check"] is True
        events.append("clone")
        target.mkdir()

    prepare = CHECKS["prepare_ide"]
    bridge = {"verify_app": verify, "private_folder": lambda path: path.mkdir(mode=0o700), "CDHASH": "a" * 64}
    monkeypatch.setattr(prepare.__globals__["runpy"], "run_path", lambda path: bridge)
    monkeypatch.setattr(prepare.__globals__["subprocess"], "run", clone)
    if fail_step is None:
        prepare(tmp_path, home, source)
    else:
        with pytest.raises(ValueError, match="invalid signature"):
            prepare(tmp_path, home, source)
    assert events == (["original"] if fail_step == "original" else ["original", "clone", "copy"])
    assert source.is_dir() and not list(source.iterdir())
