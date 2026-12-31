"""R10.49.54 installed asset checks. These inspect bundles, not browser geometry."""
import json
from pathlib import Path
import re


_EXPECTED = dict(routes=3, python_menu=True, compact_css=True, instructor_js=True,
                 student_breadcrumb=True, materials_visit=True)


def require_fit_assets(value):
    if (value != _EXPECTED or any(type(value[key]) is not type(item)
                                  for key, item in _EXPECTED.items())):
        raise ValueError("Missing or invalid installed menu fit evidence")


def _contains(data, *markers):
    for marker in markers:
        if marker not in data:
            raise ValueError(f"Missing menu fit marker {marker!r}")


def _bundle(build, files, suffix):
    result = []
    for name in dict.fromkeys(files):
        if not name.endswith(suffix):
            continue  # Webpack also lists numeric chunk IDs.
        path = build / name
        if (not name.startswith("static/") or ".." in Path(name).parts
                or not path.resolve().is_relative_to(build.resolve() / "static")
                or not path.is_file() or path.stat().st_size > 12 << 20):
            raise ValueError("Invalid menu fit asset path")
        result.append(path.read_bytes())
    if not result:
        raise ValueError(f"No route {suffix} assets")
    return b"\n".join(result)


def _route(build, route, component):
    # Only inspect chunks referenced by this build's actual route. Unused or
    # stale files from earlier versions must not satisfy these checks.
    ref = build / "server/app" / f"{route}_client-reference-manifest.js"
    _, _, data = ref.read_text().partition(f'globalThis.__RSC_MANIFEST["/{route}"]=')
    manifest = json.loads(data.strip().removesuffix(";"))
    chunks = (chunk for name, module in manifest["clientModules"].items()
              if name.endswith(f"/{component}.tsx") for chunk in module["chunks"])
    sheets = (item["path"] for name, entries in manifest["entryCSSFiles"].items()
              if name.endswith("/src/app/layout") for item in entries)
    return _bundle(build, chunks, ".js"), _bundle(build, sheets, ".css")


def check_fit_assets(root: Path):
    source = root / "source"
    installed = root / ".venv/lib/python3.12/site-packages/autograde"
    for name in ("web_tokens.css", "instructor_browser.py"):
        data = (installed / name).read_bytes()
        if data != (source / "src/autograde" / name).read_bytes():
            raise ValueError(f"Installed menu differs from release source: {name}")
        _contains(data, b"--menu-header-height")
        if name.endswith(".py"):
            _contains(data, b"ResizeObserver", b"scrollTop")
    build = source / "web/.next"
    for route, component in (("page", "InstructorDashboard"), ("classroom/page", "ClassroomDashboard")):
        js, css = _route(build, route, component)
        _contains(js, b"--menu-header-height", b"ResizeObserver", b"scrollTop")
        _contains(css, b".ag-task-menu", b"--menu-header-height", b"max-height:840px",
                  b"padding-block:8px", b"scrollbar-gutter:stable")
    js, css = _route(build, "student/page", "StudentPortal")
    _contains(js, b"contextLabel:", b".materialsVisit===", b"materialsVisit:")
    context = re.search(rb"\[data-compact\][^{}]+_context_[\w-]+\{([^}]+)\}", css)
    _contains(context[1] if context else b"", b"text-overflow:ellipsis", b"white-space:nowrap")
    return _EXPECTED.copy()
