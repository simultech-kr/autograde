"""Opt-in rehearsal overlay for the retail server and standalone lab proxy.

Run pytest with -p portal_lab_policy and tests/isolated on PYTHONPATH.
Only the disposable non-root TLS rehearsal sees the reviewed proxy variant.
"""
from contextlib import contextmanager
from pathlib import Path
import runpy
import tempfile

import pytest


@pytest.fixture(autouse=True)
def rehearsal_proxy(monkeypatch, request):
    module = request.module
    if module.__name__.split(".")[-1] != "test_python_institution_install":
        raise pytest.UsageError("Use portal_lab_policy only with the fresh institution installation rehearsal")
    proxy = module._proxy
    generate = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/portal_lab_proxy.py"))["generate"]

    @contextmanager
    def apply(root, conf, env, web):
        stage = Path(root).resolve().parent
        assert stage.parent == Path("/tmp").resolve() and stage.name.startswith("ag-setup-")
        assert Path(conf).resolve() == stage / "server/config/nginx.conf"
        with tempfile.TemporaryDirectory(dir=stage) as folder:
            candidate = Path(folder) / "nginx.conf"
            generate(Path(conf), candidate)
            module._check_claim_limits(candidate.read_text(encoding="utf-8"))
            print("Shared lab proxy · dedicated signup and activation limits", flush=True)
            with proxy(root, candidate, env, web):
                yield

    monkeypatch.setattr(module, "_proxy", apply)
