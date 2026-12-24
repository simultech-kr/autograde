// Start check_student_portal_fixture.py --scenario workbench and its Next.js server first.
// node scripts/check_portal_controls.cjs LOOPBACK_ORIGIN [PLAYWRIGHT_MODULE] [CHROME_EXECUTABLE]
const assert = require('node:assert/strict');
const [input, modulePath = 'playwright', executablePath] = process.argv.slice(2);
const origin = new URL(input);
assert.equal(origin.protocol, 'http:');
assert.equal(origin.hostname, '127.0.0.1');
assert.equal(origin.href, origin.origin + '/');

const {chromium} = require(modulePath);

async function control(locator, {target = 44, field = false} = {}) {
  await locator.waitFor({state: 'visible'});
  const metrics = await locator.evaluate(el => ({
    name: el.name || el.textContent.trim(), height: el.getBoundingClientRect().height,
    font: parseFloat(getComputedStyle(el).fontSize),
  }));
  assert.ok(metrics.height >= target, JSON.stringify(metrics));
  if (field) assert.ok(metrics.font >= 16, JSON.stringify(metrics));
}

async function layout(page) {
  const {width, content} = await page.evaluate(() => ({
    width: innerWidth, content: document.documentElement.scrollWidth,
  }));
  assert.ok(content <= width, page.url() + ' overflows by ' + (content - width));
}

async function focusWithKeyboard(page, locator) {
  await locator.focus();
  await page.keyboard.press('Tab');
  await page.keyboard.press('Shift+Tab');
  const focus = await locator.evaluate(el => ({
    focused: el === document.activeElement && el.matches(':focus-visible'),
    outline: getComputedStyle(el).outlineStyle, width: parseFloat(getComputedStyle(el).outlineWidth),
  }));
  assert.ok(focus.focused && focus.outline !== 'none' && focus.width >= 2, JSON.stringify(focus));
}

function contrast(first, second) {
  function luminance(rgb) {
    const [r, g, b] = rgb.match(/\d+/g).map(Number).map(value => value/255)
      .map(value => value <= .04045 ? value/12.92 : ((value+.055)/1.055)**2.4);
    return .2126*r + .7152*g + .0722*b;
  }
  const [high, low] = [luminance(first), luminance(second)].sort((a,b) => b-a);
  return (high+.05)/(low+.05);
}

async function check(browser, options) {
  const ctx = await browser.newContext({...options, locale: 'ko-KR',
    httpCredentials: {username:'reviewer', password:'synthetic-next-pilot-password', origin:origin.origin}});
  try {
    const page = await ctx.newPage();
    page.setDefaultTimeout(8000);
    const target = options.hasTouch ? 48 : 44;
    await page.goto(origin.origin + '/app/student');
    const student = page.locator('input[name=student_key]'), password = page.locator('input[name=password]');
    const login = page.locator('form').getByRole('button', {name:'로그인',exact:true});
    await control(student, {target, field:true});
    await control(password, {target, field:true});
    await focusWithKeyboard(page, student);
    await layout(page);
    // Hold only this synthetic login request to observe the real pending action.
    let resumeLogin, intercepted;
    const requestHeld = new Promise(resolve => { intercepted = resolve; });
    await page.route('**/student/api/login', async route => {
      await new Promise(resolve => { resumeLogin = resolve; intercepted(); });
      await route.continue();
    }, {times:1});
    await student.fill('20260001');
    await password.fill('synthetic portal password 1');
    await login.click();
    await Promise.race([requestHeld, page.waitForTimeout(8000).then(() => { throw new Error('Synthetic login did not reach its route'); })]);
    const pending = page.locator('form button:disabled');
    await pending.waitFor();
    try {
      const colors = await pending.evaluate(el => {
        const style = getComputedStyle(el);
        return {text: style.color, background: style.backgroundColor, opacity: style.opacity};
      });
      assert.equal(colors.opacity, '1');
      assert.ok(contrast(colors.text, colors.background) >= 4.5, JSON.stringify(colors));
    } finally { resumeLogin(); }
    await page.getByRole('button', {name:'나중에 선택',exact:true}).click();
    await control(page.getByRole('button',{name:'로그아웃',exact:true}), {target});
    await layout(page);

    await page.goto(origin.origin + '/app?course_key=come2201');
    const search = page.getByTestId('student-search');
    await control(search, {target, field:true});
    await control(page.getByTestId('assignment-select'), {target, field:true});
    await focusWithKeyboard(page, search);
    await layout(page);

    await page.goto(origin.origin + '/courses/come2201/instructor/students');
    await control(page.locator('input[name=q]'), {target, field:true});
    await control(page.locator('select[name=status]'), {target, field:true});
    await control(page.locator('.roster-state-details summary').first(), {target});
    await focusWithKeyboard(page,page.locator('input[name=q]'));
    await layout(page);

    await page.goto(origin.origin + '/courses/come2201');
    const choice = page.locator('label.assignment-choice').first();
    await control(choice, {target});
    const radio = choice.locator('input[type=radio]');
    await radio.check();
    await focusWithKeyboard(page, radio);
    await layout(page);
    console.log('PASS', options.viewport.width, options.colorScheme, options.forcedColors || 'normal');
  } finally { await ctx.close(); }
}

// Follow the exact links a teacher can distribute, opening them as a signed-out student.
async function publishedHandoff(browser) {
  const teacher = await browser.newContext({httpCredentials:{
    username:'reviewer', password:'synthetic-next-pilot-password', origin:origin.origin,
  }});
  const student = await browser.newContext({viewport:{width:390,height:844}, hasTouch:true});
  try {
    const author = await teacher.newPage();
    async function share(area, label) {
      await author.goto(origin.origin + '/courses/come2201/instructor/' + area);
      const href = await author.getByRole('link',{name:label,exact:true}).getAttribute('href');
      const link = new URL(href,origin);
      assert.equal(link.origin, origin.origin);
      return link.href;
    }
    const grades = await share('gradebook','학생용 시험·출석 성적 열기');
    const materials = await share('materials','학생 자료 페이지 열기');
    const page = await student.newPage();
    page.setDefaultTimeout(8000);
    await page.goto(grades);
    await page.locator('input[name=student_key]').fill('20260001');
    await page.locator('input[name=password]').fill('synthetic portal password 1');
    await page.locator('form').getByRole('button',{name:'로그인',exact:true}).click();
    await page.addLocatorHandler(page.getByRole('dialog'),async()=>page.getByRole('button',{name:'나중에 선택',exact:true}).click());
    await page.getByText('미입력',{exact:true}).waitFor();
    assert.equal(await page.getByRole('button',{name:'시험·출석 성적'}).getAttribute('aria-pressed'), 'true');
    const marks = await page.locator('[data-gradebook-item]').allTextContents();
    assert.ok(marks.includes('중간고사72') && marks.includes('출석9.5'));
    assert.ok(!marks.some(mark => mark.includes('OTHER_STUDENT_GRADE')));
    await page.goto(materials);
    const file = page.getByRole('button',{name:/Observer.*PDF 다운로드/});
    await file.waitFor();
    assert.equal(await page.getByText('OTHER_STUDENT_MATERIAL',{exact:true}).count(),0);
    const [download] = await Promise.all([page.waitForEvent('download'), file.click()]);
    const bytes = require('node:fs').readFileSync(await download.path());
    assert.equal(bytes.subarray(0,5).toString(), '%PDF-');
    await layout(page);
    console.log('PASS instructor share links, signed-out mobile login, own grades and PDF download');
  } finally { await student.close(); await teacher.close(); }
}

(async () => {
  const browser = await chromium.launch({headless:true, executablePath});
  try {
    await publishedHandoff(browser);
    for (const [width, hasTouch, colorScheme, forcedColors] of [
      [320,true,'light'], [390,true,'dark'], [1440,false,'light'], [1280,false,'dark','active'],
    ]) {
      await check(browser,{viewport:{width,height:900}, hasTouch,colorScheme,forcedColors});
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode=1; });
