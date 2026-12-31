"""One personal VS Code test profile. No access to the operator's VS Code CLI session."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
import re
import subprocess
import time

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from scripts.ide.check_macos_progress import PROGRESS_VERSION, VSIX_PIN, _contents
from scripts.qa_files import _read
from verify_vscode_python import APP, checked_copy, require

EXTENSION = "autograde.autograde-vscode"
EDITOR = APP / "MacOS/Code"


def origins(api, web):
    require(api != web, "two listeners")
    for value in (api, web):
        match = re.fullmatch(r"https://127\.0\.0\.1:([1-9][0-9]{3,4})", value)
        require(match and 1024 <= int(match[1]) <= 65535, "synthetic HTTPS listener")


def issuer(path):
    raw = _read(path, 4096)
    cert = x509.load_pem_x509_certificate(raw)
    require(cert.public_bytes(Encoding.PEM) == raw and cert.subject.rfc4514_string() == "CN=Autograde synthetic class"
            and cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca, "single test issuer")
    cert.verify_directly_issued_by(cert)
    return str(path)


def installed(root, package, *, version=PROGRESS_VERSION, pin=VSIX_PIN):
    require(sha256(_read(package, 8 << 20)).hexdigest() == pin, "original extension")
    folder = root / "extensions" / (EXTENSION + "-" + version)
    manifest, expected = _contents(package, "extension/", version=version)
    current = json.loads(_read(folder / "package.json", 1 << 20))
    require(all(current.get(k) == v for k, v in manifest.items()), "installed extension manifest")
    found = {}
    for key in ("out", "resources", "media", "node_modules"):
        base = folder / key
        require(not base.is_symlink(), "installed directory")
        for path in base.rglob("*"):
            require(not path.is_symlink(), "installed file")
            if not path.is_dir():
                found[path.relative_to(folder).as_posix()] = sha256(_read(path, 32 << 20)).hexdigest()
    require(found and found == expected, "installed runtime")
    return len(found)


class Profile:
    def __init__(self, stage, vsix, api, web, *, version=PROGRESS_VERSION, pin=VSIX_PIN):
        origins(api, web)
        require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) and re.fullmatch(r"[0-9a-f]{64}", pin),
                "reviewed version and hash")
        self.version, self.pin = version, pin
        self.root = root = stage / "pc"
        self.workspace = root / "classroom"
        self.profile = root / "profile"
        root.mkdir(mode=0o700)
        self.workspace.mkdir(mode=0o700)
        user = self.profile / "User"
        user.mkdir(mode=0o700, parents=True)
        settings = {
            "autograde.serviceBaseUrl": api, "autograde.studentPortalBaseUrl": web,
            "autograde.discovery.enabled": False, "telemetry.telemetryLevel": "off",
            "http.fetchAdditionalSupport": False, "http.electronFetch": False,
            "update.mode": "none", "extensions.autoUpdate": False, "extensions.autoCheckUpdates": False,
            "extensions.ignoreRecommendations": True, "git.enabled": False, "workbench.startupEditor": "none",
            "workbench.enableExperiments": False, "window.dialogStyle": "custom", "files.simpleDialog.enable": True,
            "workbench.quickOpen.closeOnFocusLost": False, "security.workspace.trust.startupPrompt": "never",
            "window.title": "Autograde · VSIX local QA", "window.restoreWindows": "none",
            "workbench.colorTheme": "Default Light Modern",
        }
        with (user / "settings.json").open("x") as stream:
            json.dump(settings, stream)
        self.env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "USER", "SHELL", "TMPDIR") if k in os.environ}
        self.env.update(HOME=str(root), NO_PROXY="localhost,127.0.0.1", HTTPS_PROXY="http://127.0.0.1:1",
                        HTTP_PROXY="http://127.0.0.1:1", VSCODE_DISABLE_CRASH_REPORTER="1",
                        NODE_EXTRA_CA_CERTS=issuer(stage / "ca.pem"), NODE_TLS_REJECT_UNAUTHORIZED="1")
        self.package = checked_copy(vsix, root / "autograde.vsix", self.pin, 8 << 20)
        self.flags = ["--user-data-dir", str(self.profile), "--extensions-dir", str(root / "extensions"),
                      "--disable-telemetry", "--disable-updates", "--locale=en"]

    def _cli(self, *args):
        return subprocess.check_output([APP / "Resources/app/bin/code", *self.flags, *args],
                                       cwd=self.root, env=self.env, stderr=subprocess.DEVNULL,
                                       text=True, timeout=90).strip()

    def install(self):
        require(not self._cli("--list-extensions"), "isolated test profile")
        self._cli("--install-extension", self.package)
        require(self._cli("--list-extensions", "--show-versions") == EXTENSION + "@" + self.version,
                "only the pinned extension")
        return self._cli("--version").splitlines()[0], installed(self.root, self.package, version=self.version, pin=self.pin)

    def uninstall(self):
        installed(self.root, self.package, version=self.version, pin=self.pin)
        self._cli("--uninstall-extension", EXTENSION)
        require(not self._cli("--list-extensions"), "clean extension list")

    @contextmanager
    def open(self, pw):
        marker = self.profile / "DevToolsActivePort"
        old = _read(marker, 1024) if marker.exists() else None
        args = [EDITOR, *self.flags, "--use-mock-keychain", "--skip-welcome", "--skip-release-notes",
                "--new-window", "--disable-crash-reporter", "--disable-background-networking",
                "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0", self.workspace]
        with subprocess.Popen(args, cwd=self.root, env=self.env, stdin=subprocess.DEVNULL, start_new_session=True,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                deadline = time.monotonic() + 40
                while process.poll() is None and time.monotonic() < deadline:
                    if marker.is_file() and marker.stat().st_size:
                        raw = _read(marker, 1024)
                        if raw != old and b"/devtools/browser/" in raw:
                            break
                    time.sleep(.1)
                else:
                    raise TimeoutError("temporary editor did not open")
                port, endpoint = raw.decode("ascii").splitlines()
                require(1024 <= int(port) <= 65535 and re.fullmatch(r"/devtools/browser/[a-f0-9-]+", endpoint),
                        "temporary editor endpoint")
                browser = pw.chromium.connect_over_cdp(f"ws://127.0.0.1:{port}{endpoint}", timeout=15_000)
                context, = browser.contexts
                page = context.pages[0] if context.pages else context.wait_for_event("page", timeout=30_000)
                page.wait_for_url(re.compile(r"^vscode-file:.*?/workbench\.html(?:$|[?#])"), timeout=45_000)
                page.set_default_timeout(15_000)
                yield page
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        raise
