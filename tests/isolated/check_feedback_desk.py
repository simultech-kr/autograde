"""Offline desk regression. Run .cache/asgi-acceptance/bin/python tests/isolated/check_feedback_desk.py"""
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


TEMPLATE = Path(__file__).resolve().parents[2] / "scripts/faculty_tryout/feedback-desk.html"
SEED = dict(id="bike", title="자전거", seed=True, practice=True, submission=True, web=True)
PARTIAL = dict(id="other", title="내 과제", seed=False, practice=False, submission=True, web=False)
WAITING = dict(ack=False, status="waiting", version=1, latest=None, delta=None, resolved3=False)
IMPROVED = dict(ack=True, status="improved", version=1, latest=2, delta=40, resolved3=True)
FILES = dict(downloads=0, failed=2, reviews=0)


def snapshot(a=None, b=None, c=None, *, verified=0, token="a"):
    return dict(ok=True, lessons=[SEED, PARTIAL], selected="bike", status={"a": "100점"},
                files=FILES, followup=dict(a=a, b=b, c=c), checks=[i < verified for i in range(4)],
                reviewId=token * 24)


# Keep the same async boundary as the local browser binding. Only the desk sees
# these synthetic responses. No course, local server or file download is needed.
MOCK = """
initial => {
  window.state = initial;
  window.calls = [];
  window.facultyAction = async command => {
    calls.push(command);
    if (command === 'progress') {
      const result = state;
      if (window.delayPoll) {
        window.delayPoll = false;
        await new Promise(resolve => window.releasePoll = resolve);
      }
      return result;
    }
    if (command === 'file-counts') {
      if (window.countUnavailable) throw Error('unavailable');
      if (window.delayCounts) {
        await new Promise(resolve => window.releaseCounts = resolve);
        return {ok:true, files:{downloads:0, reviews:0, failed:0}};
      }
      return {ok:true, files:state.files};
    }
    if (command.startsWith('review:')) return {ok:false};
    if (command.startsWith('prepared:')) return {ok:!window.staleTransfer,reason:'archive'};
    if (command.startsWith('select:')) return state;
    if (command === 'settings:other') return {ok:true};
    if (command.startsWith('recover:')) {
      const role = command.split(':')[1];
      if (window.failRecovery) return {ok:false, reason:'recovery'};
      return {ok:true,role,selected:state.selected,importing:!state.selected};
    }
    throw Error('Unexpected command ' + command);
  };
}
"""


def poll(page, state):
    page.evaluate("value => window.state = value", state)
    page.clock.fast_forward(3000)


def prepared(page):
    find = page.locator
    token = "c" * 24
    title = "<b>예제</b>" + "가" * 170
    state = dict(snapshot(), author=True, prepared=token, preparedTitle=title)
    poll(page, state)
    expect(find("#prepared-title")).to_have_text(title)
    expect(find("#prepared-info b")).to_have_count(0)
    expect(find("#prepared")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.evaluate("window.staleTransfer = true")
    find("#prepared").click()
    expect(find("#status")).to_contain_text("교수자용 ZIP을 다시")
    expect(find("#prepared")).to_be_hidden()
    expect(find("#prepared-info")).to_be_hidden()
    assert page.evaluate("window.calls.at(-1)") == "prepared:" + token
    page.evaluate("window.staleTransfer = false")
    poll(page, dict(state, preparedTitle=None))
    expect(find("#prepared")).to_be_hidden()
    poll(page, dict(state, prepared="d" * 24))
    find("#prepared").click()
    expect(find("#status")).to_contain_text("교수자 창")
    expect(find("#prepared")).to_be_hidden()
    expect(find("#prepared-title")).to_have_text("")


def recipients(page):
    find = page.locator
    expect(find("#example")).to_be_visible()
    for rows, warning in [
        ((WAITING, None, None), "B에게 보낸 피드백이 없습니다"),
        ((None, WAITING, None), "A에게 보낸 피드백이 없습니다"),
        ((WAITING, WAITING, WAITING), "C에게도"),
        ((dict(WAITING, version=2), WAITING, None), "재제출본"),
    ]:
        poll(page, snapshot(*rows))
        expect(find("#lesson-notice")).to_contain_text(warning)
        expect(find("#teacher[data-next]")).to_have_count(1)
        expect(find("#example")).to_be_hidden()
        expect(find("#record-0 option[value=independent]")).to_be_disabled()
    poll(page, snapshot(IMPROVED, WAITING, verified=4))
    expect(find("#a-activity")).to_contain_text("+40점")
    expect(find("#b-activity")).to_contain_text("재제출 대기")
    find("#review summary").click()
    find("#record-0").select_option("independent")
    find("#record-2").select_option("assisted")
    poll(page, dict(snapshot(), followup=None, checks=None, reviewId=None))
    expect(find("#a-score")).to_have_text("100점")
    expect(find("#a-activity")).to_have_text("피드백 조회 불가")
    expect(find(".role[data-next]")).to_have_count(0)
    expect(find("#record-2")).to_be_disabled()
    expect(find("#record-save")).to_be_disabled()
    expect(find("#example")).to_be_hidden()


def review_and_close(page):
    find = page.locator
    poll(page, snapshot(IMPROVED, WAITING, verified=4, token="b"))
    expect(find("#record-2")).to_have_value("assisted")
    # The server rejects the old evidence. Its next snapshot no longer
    # verifies the improvement, but still verifies the intended audience.
    page.evaluate("value => window.state = value", snapshot(WAITING, WAITING, verified=1, token="c"))
    find("#record-save").click()
    reviews = page.evaluate("calls.filter(x => x.startsWith('review:'))")
    assert reviews == ["review:" + "b" * 24 + ":independent,unanswered,assisted,unanswered"]
    expect(find("#status.error")).to_contain_text("저장하지 못했습니다")
    expect(find("#record-message")).to_contain_text("미기록")
    expect(find("#record-2")).to_have_value("unanswered")
    expect(find("#record-2 option[value=assisted]")).to_be_disabled()
    expect(find("#record-0")).to_have_value("independent")
    expect(find("#record-save")).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    find("#end").click()
    expect(find("#review-warning")).to_be_visible()
    expect(find("#end-files")).to_contain_text("저장 실패 2건")
    expect(find("#view-files")).to_be_visible()
    assert find("#ending").evaluate("d => d.scrollWidth <= d.clientWidth")
    find("#cancel-end").click()
    # A cancelled request must not overwrite the next dialog's warnings.
    page.evaluate("window.delayCounts = true")
    find("#end").click()
    find("#cancel-end").click()
    page.evaluate("window.countUnavailable = true")
    find("#end").click()
    page.evaluate("releaseCounts()")
    expect(find("#end-files")).to_contain_text("확인할 수 없습니다")
    expect(find("#end-files")).to_contain_text("저장 실패 2건")
    expect(find("#view-files")).to_be_visible()
    expect(find("#review-warning")).to_be_visible()
    find("#cancel-end").click()
    expect(find("#file-alert")).to_contain_text("저장 실패 2건")
    expect(find("#record-0")).to_have_value("independent")
    assert not page.evaluate("calls.includes('end')")


def permissions(page):
    find = page.locator
    # A late poll for the bicycle lesson must never repaint a new selection.
    page.evaluate("window.delayPoll = true")
    page.clock.fast_forward(3000)
    other = dict(snapshot(), selected="other", followup=None, checks=None, reviewId=None,
                 status={"a": "아직 제출하지 않음"})
    page.evaluate("value => window.state = value", other)
    find("#lesson").select_option("other")
    page.evaluate("releasePoll()")
    expect(find("#lesson")).to_have_value("other")
    expect(find("#a-score")).to_have_text("아직 제출하지 않음")
    for selector in ("#review", "#seed-steps", "#a-activity", "#example"):
        expect(find(selector)).to_be_hidden()
    expect(find("#setup-status")).to_contain_text("연습 ZIP 배포")
    expect(find("#setup-status")).not_to_contain_text("웹 공식 제출")
    find("#settings").click()
    assert page.evaluate("calls.filter(x => x !== 'progress').slice(-2)") == ["select:other", "settings:other"]
    other["lessons"] = [SEED, dict(PARTIAL, practice=True, submission=False)]
    poll(page, other)
    expect(find("#setup-status")).to_contain_text("웹 공식 제출")
    expect(find("#setup-status")).not_to_contain_text("연습 ZIP 배포")
    other["lessons"] = [SEED, dict(PARTIAL, practice=True, web=True)]
    poll(page, other)
    expect(find("#setup")).to_be_hidden()
    expect(find("#my-steps")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def recover(page):
    find = page.locator
    open_role, dialog = find("#recover"), find("#role-recovery")
    role, confirm = find("#recover-role"), find("#confirm-recover")
    open_role.click()
    expect(role).to_have_value("")
    expect(confirm).to_be_disabled()
    role.select_option("b")
    expect(find("#recover-target")).to_contain_text("학생 B")
    assert dialog.evaluate("node => node.scrollWidth <= node.clientWidth")
    find("#cancel-recover").click()
    assert not page.evaluate("calls.some(x=>x.startsWith('recover:'))")
    expect(open_role).to_be_focused()
    open_role.click()
    expect(confirm).to_be_disabled()
    role.select_option("c")
    page.evaluate("window.failRecovery = true")
    confirm.click()
    expect(find("#status")).to_contain_text("복구하지 못했습니다")
    expect(find("#lesson")).to_have_value("bike")
    page.evaluate("window.failRecovery = false")
    open_role.click()
    role.select_option("a")
    confirm.click()
    expect(find("#status")).to_contain_text("학생 A 시연 계정을 새 창")
    open_role.click()
    role.select_option("b")
    poll(page, dict(snapshot(), selected=None, lessons=[], checks=None, followup=None))
    expect(dialog).not_to_be_visible()
    open_role.click()
    expect(role.locator("option[value=a]")).to_be_disabled()
    role.select_option("teacher")
    expect(find("#recover-target")).to_contain_text("교수자")
    confirm.click()
    expect(find("#status")).to_contain_text("교수자 시연 계정을 새 창")
    assert page.evaluate("calls.filter(x=>x.startsWith('recover:'))") == ["recover:c", "recover:a", "recover:teacher"]
    open_role.click()
    page.clock.fast_forward(2700_000)
    expect(dialog).not_to_be_visible()
    expect(open_role).to_be_disabled()


def main():
    html = TEMPLATE.read_text(encoding="utf-8").replace("REMAINING_SECONDS", "2700")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        for width, scheme in [(320, "dark"), (1280, "light")]:
            page = browser.new_page(offline=True, service_workers="block", color_scheme=scheme,
                                    viewport=dict(width=width, height=850))
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: errors.append(request.url))
            page.route("**/*", lambda route: route.abort())
            page.clock.install(time="2026-01-01T00:00:00Z")
            page.clock.pause_at("2026-01-01T00:00:01Z")
            page.evaluate(MOCK, snapshot())
            page.set_content(html)
            prepared(page)
            page.evaluate(MOCK, snapshot())
            page.set_content(html)
            recover(page)
            page.evaluate(MOCK, snapshot())
            page.set_content(html)
            recipients(page)
            review_and_close(page)
            permissions(page)
            assert not errors, errors
            page.close()
            print(f"PASS · feedback desk · {width}px {scheme} · recovery, recipients, review, closing, permissions and stale poll")
        browser.close()


if __name__ == "__main__":
    main()
