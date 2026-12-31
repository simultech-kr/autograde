"""One real session, from a private transfer to an instructor's diff in the second section."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect

from section_rehearsal import STUDENT, room_status
from section_student_journey import PARTIAL, exercise_student
from section_teacher_journey import check_results, publish_copy


def exercise(trial, copy, source, original, evidence=None, *, checkpoint=lambda code: None):
    control = trial.control
    admin, target = trial.admin, trial.target
    if evidence:
        evidence = Path(evidence)
        evidence.mkdir(mode=0o700, parents=True, exist_ok=False)

    def status(expected):
        control.bring_to_front()
        control.locator('#refresh').click()
        expect(control.locator('#desk')).to_have_attribute('data-phase', expected, timeout=15000)
        assert room_status(admin, target)[0]['phase'] == expected
        assert not trial.errors, trial.errors
        if evidence:
            control.screenshot(path=evidence / f'desk-{expected}.png', full_page=True, animations='disabled')

    def open_view(action, role):
        control.locator('#' + action).click()
        expect(control.locator('#' + action)).to_be_enabled(timeout=25000)
        expect(control.locator('#notice')).to_be_empty()
        tab = trial.roles[role].pages[-1]
        assert tab.evaluate('typeof window.sections') == 'undefined'
        return tab

    checkpoint('CHECKCOPY')
    status('copy')
    control.locator('#end').click()
    control.locator('#cancel').click()
    assert trial.active()
    assert not control.evaluate("window.sections('learner')")['ok'] and 'learner' not in trial.roles
    assert not control.evaluate("window.sections('not-a-role')")['ok']
    assert control.context.cookies() == []
    instructor = open_view('teacher', 'teacher')
    instructor.context.clear_cookies()
    instructor.goto(trial.origin + '/instructor/login')
    assert open_view('teacher', 'teacher') is instructor
    assert instructor.url == f'{trial.origin}/courses/{target}/instructor/assignments'
    copy(instructor, admin, source, target, original, target_members=(STUDENT,))
    status('policy')
    expect(control.locator('#learner')).not_to_be_visible()
    assert open_view('teacher', 'teacher') is instructor
    checkpoint('CHECKPUBLISH')
    link, assignment = publish_copy(instructor, admin, target, evidence=evidence)
    status('solve')
    # Independent instructor switches. Withdrawing practice alone must close
    # access from the desk, even when the official submission grant is valid.
    instructor.bring_to_front()
    sharing = instructor.get_by_test_id('practice-sharing')
    sharing.get_by_role('button', name='연습 ZIP 배포 중단', exact=True).click()
    expect(instructor.locator('#web-submission h3')).to_contain_text('허용 중')
    status('web')
    expect(control.locator('#learner')).not_to_be_visible()
    assert not control.evaluate("window.sections('learner')")['ok'] and 'learner' not in trial.roles
    instructor.bring_to_front()
    sharing.locator('[name=confirm]').check()
    sharing.get_by_role('button', name='학생 포털에 배포', exact=True).click()
    expect(instructor.locator('#browser-setup')).to_contain_text('2/2')
    status('solve')
    expect(control.locator('#repair')).not_to_be_visible()
    control.locator('#sample summary').click()
    expect(control.locator('#code')).to_contain_text('blocks = extra_minutes // 10')
    assert control.locator('#code').text_content() == PARTIAL.read_text(encoding='utf-8')
    assert '(extra_minutes + 9)' not in control.content().split('<pre')[1].split('</pre>')[0]
    control.locator('#sample summary').click()
    learner = open_view('learner', 'learner')
    assert learner.url == link and learner.context != instructor.context
    assert not trial.action({'page': learner, 'frame': learner.main_frame}, 'teacher')['ok']
    assert not trial.action({'page': control, 'frame': learner.main_frame}, 'end')['ok']
    assert not ({c['value'] for c in learner.context.cookies()} &
                {c['value'] for c in instructor.context.cookies()})

    def first_feedback():
        status('retry')
        expect(control.locator('#count')).to_have_text('1회')
        expect(control.locator('#latest')).to_have_text('60점')
        expect(control.locator('#previous')).to_have_text('—')
        correction = control.locator('#repair code')
        expect(correction).not_to_be_visible()
        control.locator('#repair summary').click()
        expect(correction).to_be_visible()
        assert correction.text_content() == '    blocks = (extra_minutes + 9) // 10'
        if evidence:
            control.screenshot(path=evidence / 'desk-correction.png', full_page=True, animations='disabled')
        assert open_view('learner', 'learner') is learner

    record = exercise_student(learner, trial.origin, target, assignment, evidence=evidence,
                              on_feedback=first_feedback, checkpoint=checkpoint)
    checkpoint('CHECKRESULTS')
    status('results')
    expect(control.locator('#repair')).not_to_be_visible()
    for key, text in [('latest', '100점'), ('previous', '60점'), ('count', '2회')]:
        expect(control.locator('#' + key)).to_have_text(text)
    expect(control.locator('#explain')).to_contain_text('+40점')
    control.set_viewport_size({'width': 375, 'height': 810})
    control.emulate_media(color_scheme='dark')
    assert control.evaluate('document.documentElement.scrollWidth <= innerWidth')
    if evidence:
        control.set_viewport_size({'width': 375, 'height': control.evaluate('document.documentElement.scrollHeight')})
        control.screenshot(path=evidence / 'desk-mobile.png', animations='disabled')
    control.set_viewport_size({'width': 1280, 'height': 720})
    control.emulate_media(color_scheme='light')
    results = open_view('results', 'teacher')
    assert urlsplit(results.url).path == f'/courses/{target}/instructor/assignments/{assignment}'
    modern = check_results(results, target, assignment, STUDENT, evidence=evidence)
    assert modern, 'The second section must be routed to Next.js'
    assert admin.get_draft(source, original['draft_id']) == original
    # A closed student window must be recoverable without a second enrollment or submission.
    learner.close()
    control.bring_to_front()
    reopened = open_view('learner', 'learner')
    assert reopened.url == link and reopened is not learner
    task = reopened.locator(f'article[data-assignment="{assignment}"]')
    expect(task).to_be_visible()
    reopened.context.clear_cookies()
    reopened.reload()
    expect(reopened.locator('form input[name=student_key]')).to_be_visible()
    assert open_view('learner', 'learner') is reopened
    expect(task).to_be_visible()
    assert reopened.url == link
    assert control.context.cookies() == []
    assert room_status(admin, target)[0]['count'] == 2
    assert not trial.errors, trial.errors
    control.locator('#end').click()
    control.locator('#finish').click()
    assert not trial.active()
    return dict(student=record, teacher_validation=[100, 0], next_results=modern, original_unchanged=True, result_diff=True,
                isolated_roles=True, reopened_learner=True, restored_logins=['teacher', 'learner'],
                practice_withdraw_and_restore=True, chrome=trial.browser.version,
                desktop='1280x720', mobile='375x810 dark')
