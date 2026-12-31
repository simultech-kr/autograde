"""Exercise the paired assignment import UI from either Python runtime."""
from hashlib import sha256
import re
from time import monotonic


def _publish_bicycle(owner, base, course, admin, folder):
    """Use the same downloaded ZIP a teacher sees, including both dry-run answers."""
    from playwright.sync_api import expect

    source = folder / "instructor-only/Autograde-Instructor-Bicycle.zip"
    payload = source.read_bytes()
    assert sha256(payload).hexdigest() == "554cc31218cf2f53919c9f4f2d056ecd5f67b1960ba27a16d0ffd261aa54ba4a"
    assert owner.goto(base + "/assignments/import").ok
    owner.locator("#assignment-archive").set_input_files(
        dict(name=source.name, mimeType="application/zip", buffer=payload))
    owner.locator("[data-import-preview]").click()
    expect(owner.locator("[data-import-summary]")).to_contain_text("캠퍼스 자전거 대여료 계산하기")
    owner.locator("form:has(#assignment-archive) [name=no_deadline]").check()
    owner.get_by_role("button", name="비공개 초안으로 가져오기", exact=True).click()
    expect(owner).to_have_url(re.compile("/drafts/[^/?#]+"))
    draft_url = owner.url
    key = draft_url.rsplit("/", 1)[1]
    assert admin.get_draft(course, key)["visibility"] == "draft"
    owner.locator("[name=trusted_code]").check()
    owner.locator('form[action$="/checks"] button[type=submit]').click()
    until = monotonic() + 60
    while not (draft := admin.get_draft(course, key))["can_publish"]:
        assert monotonic() < until and (draft["latest_check"] or {}).get("status") != "failed"
        owner.wait_for_timeout(200)
    assert [case["score"] for case in draft["latest_check"]["details"]["cases"]] == [100, 60]
    assert owner.goto(draft_url).ok
    publish = owner.locator('form[action$="/publish"]')
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    owner.get_by_test_id("browser-setup-link").click()
    result = admin.get_draft(course, key)["published_assignment_id"]
    assert result
    expect(owner).to_have_url(f"{base}/assignments/{result}#browser-setup")
    return result
