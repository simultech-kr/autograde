// Start check_student_portal_fixture.py --scenario roles and a local Next server.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const [input, modulePath = 'playwright', executablePath, evidenceDir] = process.argv.slice(2);
const origin = new URL(input);
assert.equal(origin.protocol, 'http:');
assert.equal(origin.hostname, '127.0.0.1');
assert.equal(origin.href, origin.origin + '/');

const course = 'come2201';
const catalog = '/courses/' + course + '/instructor/assignments';
const {chromium} = require(modulePath);

async function check(browser, width) {
  const viewport = {width, height: width === 390 ? 844 : 900};
  const staff = await browser.newContext({viewport, httpCredentials: {
    origin: origin.origin, username: 'teacher', password: 'synthetic-next-pilot-password',
  }});
  const learner = await browser.newContext({viewport});
  staff.setDefaultTimeout(9000);
  learner.setDefaultTimeout(9000);
  try {
    const instructor = await staff.newPage();
    await instructor.goto(new URL(catalog, origin).href);
    const checkbox = instructor.getByRole('checkbox', {name: /^과제 03 · 반복자 실습 · 마감 .* KST 선택$/});
    await checkbox.waitFor();
    const name = (await checkbox.getAttribute('aria-label')).replace(/ 선택$/, '');
    const heading = '과제 03 · 반복자 실습';
    const context = name.slice(heading.length + ' · '.length);
    assert.match(context, /^마감 .* KST$/);
    await checkbox.check();
    const review = instructor.getByRole('button', {name: '보관 검토'});
    if (!await review.isVisible()) await instructor.getByText('선택 과제 관리', {exact:true}).click();
    await review.click();
    const preview = instructor.getByRole('table').getByRole('row').last();
    assert((await preview.innerText()).includes(heading));
    assert((await preview.innerText()).includes(context));
    assert(!(await preview.innerText()).includes('qa_score_only'));
    await instructor.getByRole('link', {name:'취소 · 과제 목록으로'}).click();
    assert.equal(await checkbox.isChecked(), false);

    const student = await learner.newPage();
    await student.goto(new URL('/app/student?course_key=' + course, origin).href);
    await student.getByLabel('학번', {exact:true}).fill('20260001');
    await student.locator('input[name=password]').fill('synthetic portal password 1');
    await student.locator('form').getByRole('button', {name:'로그인', exact:true}).click();
    await student.addLocatorHandler(student.getByRole('dialog'), () =>
      student.getByRole('button', {name:'나중에 선택', exact:true}).click());
    const assignment = student.locator('[data-assignment="qa_feedback"]');
    await assignment.getByRole('heading', {name:heading, exact:true}).waitFor();
    await assignment.getByText(context, {exact:true}).waitFor();
    await assignment.getByRole('button', {name:/코드 발급/}).click();
    const claim = student.getByRole('region', {name:'과제 수령 코드'});
    await claim.getByRole('heading', {name:heading + ' · IDE에서 이어가기', exact:true}).waitFor();
    await claim.getByText(context, {exact:true}).waitFor();
    await student.getByRole('button', {name:'코드 지우기', exact:true}).click();
    await assignment.getByRole('button', {name:name + ' · 평가 결과 보기', exact:true}).click();
    const result = student.locator('[data-score-assignment="qa_feedback"]');
    await student.waitForFunction(() => document.activeElement?.getAttribute('data-score-assignment') === 'qa_feedback');
    assert.equal(await result.locator('dl dd').first().innerText(), '35 / 100점');
    assert.equal(await result.locator('dl dd').nth(1).innerText(), '95 / 100점');

    await instructor.getByRole('link', {name:'제출 현황 보기 · ' + name + ' · 제출·미제출 명단', exact:true}).click();
    const row = instructor.getByTestId('result-row').filter({hasText:'20260001'});
    await row.waitFor();
    const selected = instructor.getByTestId('assignment-select').locator('option:checked');
    assert.equal(await selected.innerText(), name);
    assert.equal(await instructor.getByTestId('assignment-selection').innerText(), name);
    assert.match(await row.getByTestId('current-score').innerText(), /35\s*\/\s*100/);
    assert.match(await row.getByTestId('previous-best').innerText(), /95\s*\/\s*100/);
    assert((await result.innerText()).includes(await row.locator('time').first().innerText()));
    if (evidenceDir) {
      fs.mkdirSync(evidenceDir, {recursive:true});
      await row.screenshot({path:path.join(evidenceDir, 'instructor-result-' + width + '.png')});
      await result.screenshot({path:path.join(evidenceDir, 'student-result-' + width + '.png')});
    }
    console.log(width + 'px: same assignment, claim, receipt time and both scores verified');
  } finally {
    await learner.close();
    await staff.close();
  }
}

(async () => {
  const browser = await chromium.launch({headless:true, ...(executablePath ? {executablePath} : {})});
  try {
    for (const width of [390, 1440]) await check(browser, width);
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode = 1;});
