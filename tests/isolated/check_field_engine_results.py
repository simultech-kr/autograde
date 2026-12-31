"""Compare the two verified Ubuntu field trials. Check the operator pages in an offline browser."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm")]
from check_field_guide import _capture
from practice import field_engine as host
from scripts.maintenance import qa_run
from scripts.portal_installer import field_compare as report
from scripts.qa_files import _cli_path, _read


def review(args):
    host.build.publish(args.engine_parent, check=True)
    record = host.verify(args.reports)
    engine = args.engine_parent / host.build.NAME / host.build.COMPARE
    widths = [320, 390, 640, 768, 1024, 1366]
    unexpected, printed, outputs = [], {}, {}
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        ctx = browser.new_context(locale="ko-KR", offline=True, java_script_enabled=False, service_workers="block")
        ctx.on("request", lambda request: unexpected.append(request.resource_type))
        ctx.route("**/*", lambda route: route.abort())
        page = ctx.new_page()
        page.set_default_timeout(5000)
        with qa_run.attempt(args.output, args.reports) as (work, result):
            for edition in ("standard", "google"):
                first = args.baseline / edition
                second = args.reports / edition
                comparison = work / (edition + ".html")
                subprocess.run([sys.executable, "-ISB", engine, "--baseline", first, "--dedicated", second,
                                "--output", comparison], check=True, cwd=work, timeout=15)
                table = _read(comparison, 128 << 10)
                assert table == report.compare(first, second, host.ENGINE)
                outputs[comparison.name] = table
                old, new = (report.series(report.engine.trial.pair(p)) for p in (first, second))
                rows = [f"{n[metric]:.3f}" for metric in ("p95", "max")
                        for pair in zip(old, new, strict=True) for n in pair]
                for view in ("report", "comparison"):
                    data = table if view == "comparison" else _read(second / "RESULT.html", 256 << 10)
                    page.set_content(data.decode())
                    assert page.locator("main h1").count() == 1
                    assert not page.locator("script,iframe,form,object,img,embed,link,a").count()
                    assert page.locator("table").count() == 2
                    if view == "report":
                        assert host.ENGINE[:12] in page.locator("main").inner_text()
                        assert page.locator("dd").all_inner_texts() == ["80 / 80건", "80 / 80건", "81건"]
                    else:
                        assert page.locator("td:not(:last-child)").all_inner_texts() == rows
                        assert page.locator("dd").all_inner_texts()[:2] == [f"{v[-1]['p95']:.3f}초" for v in (old, new)]
                    for theme in ("light", "dark"):
                        page.emulate_media(media="screen", color_scheme=theme)
                        for width in widths:
                            page.set_viewport_size(dict(width=width, height=850))
                            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                            assert page.locator("header,footer,td,th,dd,aside,section").evaluate_all(
                                "els=>els.every(e=>e.getBoundingClientRect().left>=-1 && "
                                "e.getBoundingClientRect().right<=innerWidth+1 && e.scrollWidth<=e.clientWidth+1)")
                            if (view == "comparison" and (edition, theme, width) in
                                    (("standard", "light", 1366), ("google", "dark", 390))):
                                outputs[f"{edition}-{width}.png"] = _capture(page, width)
                    page.emulate_media(media="print")
                    pages = len(re.findall(rb"/Type\s*/Page\b", page.pdf(format="A4")))
                    assert 1 <= pages <= 2
                    printed[edition + "_" + view] = pages
            ctx.close()
            assert not unexpected and record == host.verify(args.reports)
            for name, data in outputs.items():
                host._write(args.output / name, data)
                assert _read(args.output / name, 1 << 20) == data
            result.update(passed=True, production_approved=False, offline=True, external_requests=0,
                          chrome=version, javascript_enabled=False, views=48, widths=widths, print_pages=printed,
                          files=host.digests(outputs), tool_sha256=sha256(_read(engine, 1 << 20)).hexdigest(),
                          temporary_file_bytes=sum(p.stat().st_size for p in work.iterdir()))


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    for arg in ("engine-parent", "baseline", "reports", "output"):
        parser.add_argument("--" + arg, type=_cli_path, required=True)
    if not __debug__:
        parser.error("Use assertions")
    os.umask(0o077)
    options = parser.parse_args()
    review(options)
    print(json.dumps(json.loads(_read(options.output / "summary.json", 8192)), sort_keys=True))
