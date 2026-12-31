"""Check catalog-source isolation, keyboard review and restoration in Chrome."""
from test_instructor_term_import_browser import _choose, _reply, _response, page  # noqa: F401

from autograde import instructor_term_import as transfer


def _catalog(page):
    # Deliberately finish old requests after switching the form source.
    page.evaluate("""() => {
        window.fetch = (url, {body, signal}) => new Promise(resolve => {
            requests.push({keys:[...body.keys()].sort(), spec:body.get('catalog'), signal, resolve});
        });
    }""")
    page.locator("[data-source-catalog]").click()
    return page.locator


def _preview(count):
    data = _response(3)["preview"]
    first = dict(data["items"][0], scheduled=False, public_count=3, practice_count=3, negative_score=60)
    data.update(workbook=True, items=[dict(first, index=i, title=f"0{i+1} · 연습") for i in range(count)])
    return dict(preview=data)


def test_direct_entry_condition_examples_and_source_history(page):
    from playwright.sync_api import expect

    page.goto("https://portal.test/course?page=2#examples")
    page.reload()
    ui = page.locator
    expect(ui("[name=file]")).to_be_disabled()
    expect(ui("[data-zip-note]")).to_be_hidden()
    expect(ui("[name=catalog]")).to_have_value("count-75,streak-80,best-4")
    examples = ui("[data-examples=streak]")
    examples.locator("summary").press("Enter")
    expect(examples).to_contain_text("81 82 79 80 80 85")
    ui("[data-value=streak]").select_option("85")
    expect(examples).to_contain_text("86 87 84 85 85 90")
    expect(examples.locator("[data-example]")).to_have_count(3)
    for width, theme in ((320, "dark"), (375, "light"), (768, "dark"), (1280, "light")):
        page.set_viewport_size({"width": width, "height": 740})
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert examples.locator("[data-example]").first.bounding_box()["x"] >= 0
    ui("[data-source-zip]").press("Enter")
    expect(page).to_have_url("https://portal.test/course?page=2")
    expect(ui("[name=catalog]")).to_be_disabled()
    page.go_back()
    expect(ui("[name=catalog]")).to_be_enabled()
    expect(ui("[name=catalog]")).to_have_value("count-75,streak-85,best-4")
    page.go_forward()
    expect(ui("[name=file]")).to_be_enabled()


def test_stale_responses_never_enable_creation_and_zip_is_omitted(page):
    from playwright.sync_api import expect

    _choose(page)
    page.locator("[data-term-preview]").click()
    ui = _catalog(page)
    ui("[data-term-preview]").click()
    ui("[data-include=count]").uncheck()
    ui("[data-term-preview]").click()
    assert page.evaluate("requests.slice(0,2).every(r => r.signal.aborted)")
    assert page.evaluate("requests[2].keys") == ["catalog", "csrf", "preview"]
    assert page.evaluate("requests[2].spec") == "streak-80,best-4"
    _reply(page, _preview(2))
    _reply(page, _preview(3), index=1)
    _reply(page, _response(), index=0)
    expect(ui("[data-term-summary] h4")).to_be_focused()
    expect(ui("[data-term-count]")).to_contain_text("합계 200점")
    expect(ui("[data-catalog-panel]")).to_be_hidden()
    ui("[name=confirmed]").check()
    ui("[type=submit]").click()
    assert page.evaluate("saved[0].catalog") == "streak-80,best-4"
    assert page.evaluate("saved[0].selection") == "0,1"
    assert not page.evaluate("'file' in saved[0]")
    ui("[data-edit-catalog]").press("Enter")
    expect(ui("[data-include=count]")).to_be_focused()
    expect(ui("[name=confirmed]")).not_to_be_checked()
    ui("[data-value=best]").select_option("3")
    expect(ui("[name=review_sha256]")).to_have_value("")
    expect(ui("[data-term-summary]")).to_be_hidden()
    expect(ui("[type=submit]")).to_be_disabled()
    ui("[data-include=streak]").uncheck()
    ui("[data-include=best]").uncheck()
    expect(ui("[data-term-preview]")).to_be_disabled()
    ui("[data-source-zip]").click()
    ui("[data-term-preview]").click()
    assert page.evaluate("requests.at(-1).keys") == ["csrf", "file", "preview"]


def test_recovered_catalog_is_not_replaced_by_default_conditions(page, monkeypatch):
    from playwright.sync_api import expect

    original = transfer._page
    for spec, expected in (("count-65,best-2", "count-65,best-2"), ("", ""), ("count-999", "")):
        def recovered(*args):
            return original(*args, context={"catalog": spec}, error="다시 선택하세요.")
        monkeypatch.setattr(transfer, "_page", recovered)
        page.goto("https://portal.test/course?page=" + str(len(spec)))
        expect(page.locator("[data-catalog-panel]")).to_be_visible()
        expect(page.locator("[name=catalog]")).to_have_value(expected)
        assert page.locator("[data-term-preview]").is_enabled() == bool(expected)
        expect(page.locator("[name=confirmed]")).not_to_be_checked()
        expect(page.locator("[type=submit]")).to_be_disabled()
