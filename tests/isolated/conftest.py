import pytest


def pytest_addoption(parser):
    parser.addoption("--recovery-python", help="Trusted Python environment with the new institutional wheel installed")
    parser.addoption("--recovery-baseline-python", help="Trusted isolated Python environment for the earlier backup")
    parser.addoption("--deployment-wheel", help="Explicit trusted server wheel for a disposable local deployment smoke test")
    parser.addoption("--classroom-nginx", help="native (non-root Nginx) or a preloaded nginx@sha256:... on Docker Desktop")
    parser.addoption("--classroom-next", default="web", help="Path to built Next.js web directory for HTTPS acceptance")
    parser.addoption("--classroom-long-wait", action="store_true",
                     help="Hold the live receipt in the disposable classroom queue across the two-minute boundary")
    parser.addoption("--classroom-extension-out", help="With --classroom-long-wait, use the compiled VS Code client for the submission")
    parser.addoption("--classroom-http-server", choices=("builtin-pilot", "uvicorn-asgi"), default="builtin-pilot",
                     help="HTTP transport for both backend listeners in the disposable HTTPS classroom")
    parser.addoption("--classroom-size", type=int, default=20, help="Number of synthetic students (20–60)")
    parser.addoption("--classroom-workers", type=int, default=4, choices=range(1, 17), metavar="1..16",
                     help="Shared grading workers in the disposable HTTPS classroom only (default 4)")
    parser.addoption("--institution-class-size", type=int, choices=range(20, 61), metavar="20..60",
                     help="Also test concurrent enrollment, submissions and grade exports on a new installation")
    parser.addoption("--institution-web-class-size", type=int, choices=range(20, 61), metavar="20..60",
                     help="Test simultaneous portal-only Python practice downloads and submissions on a new installation")
    parser.addoption("--institution-workers", type=int, choices=range(1, 17), metavar="1..16",
                     help="Override grading workers only for a fresh institution web or IDE class trial (default 4)")
    parser.addoption("--classroom-concurrent-login", action="store_true",
                     help="Begin all synthetic web logins simultaneously before the two submission waves")
    parser.addoption("--python-editor-browser", choices=("chrome", "chromium"),
                     help="Installed browser for the opt-in instructor authoring acceptance test")
    parser.addoption("--learning-runtime-image", default=None, help="Preloaded learning worker Linux Docker image ID (sha256:...)")
    parser.addoption("--linux-ide-package", help="Extracted Linux desktop package for the official Python grading test")
    parser.addoption("--mac-ide-app", help="Mac Autograde IDE.app for the Python classroom workflow")
    parser.addoption("--mac-ide-gui", action="store_true",
                     help="Open a disposable Mac IDE window and trust its new, empty workspace only")
    parser.addoption("--python-offline-wheel", help="Local server wheel for a new Mac kit test")
    parser.addoption("--python-offline-payload", help="Reviewed wheel and Docker archive directory for a Mac kit test")
    parser.addoption("--python-presenter", help="Reviewed instructor-only ZIP for a disposable Mac workshop test")
    parser.addoption("--python-presenter-sha256", help="Trusted SHA-256 of the complete instructor handoff")
    parser.addoption("--rehearse-institution-install", action="store_true",
                     help="Install a verified candidate or build the checkout on a dedicated test host")
    parser.addoption("--candidate-archive", help="Absolute path to a prebuilt institution kit instead of building the checkout")
    parser.addoption("--candidate-sha256", help="Independently verified SHA-256 of the candidate institution kit")
    parser.addoption("--upgrade-from-archive", help="Trusted previous institution kit for the optional upgrade and rollback rehearsal")
    parser.addoption("--upgrade-from-sha256", help="Independently verified SHA-256 of the previous institution kit")
    parser.addoption("--python-grading-image", default=None,
        help="Preloaded immutable OCI reference built from examples/direct-bundle/runner (Python 3.12)")
    parser.addoption("--isolated-grading-image", default=None,
        help="Preloaded immutable Linux OCI image with Python3, GCC and G++ for real container acceptance")
    parser.addoption("--replacement-grading-image", default=None,
        help="A second preloaded Python 3.12 image pinned by digest for grading image upgrade tests")
    parser.addoption("--isolated-grading-runtime", default="docker", choices=("docker", "podman"))


@pytest.fixture
def isolated_image(request):
    image = request.config.getoption("--isolated-grading-image")
    if not image:
        pytest.skip("Real OCI acceptance requires --isolated-grading-image; no host fallback")
    return image


@pytest.fixture
def isolated_runtime(request):
    return request.config.getoption("--isolated-grading-runtime")
