// Real synthetic authoring responses; every request is fulfilled locally, never sent to a server.
// node scripts/check_grading_upload_browser.cjs FIXTURE PLAYWRIGHT_MODULE [CHROME_BINARY]
const fs = require('node:fs'), assert = require('node:assert/strict');
const [fixturePath, modulePath = 'playwright', executablePath] = process.argv.slice(2);
const {chromium} = require(modulePath);
const fixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));
(async () => {
  const browser = await chromium.launch({headless: true, ...(executablePath ? {executablePath} : {})});
  let checks = 0;
  try {
    const context = await browser.newContext();
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(String(error)));
    let state = 'initial', posts = [], expectedAction;
    const dialogs = [];
    page.on('dialog', async dialog => {
      if (dialog.type() !== 'beforeunload') dialogs.push(dialog.message());
      await dialog.accept();
    });
    await page.addInitScript(() => {
      window.invalidFields = [];
      window.submitted = [];
      document.addEventListener('invalid', event => window.invalidFields.push(event.target.name), true);
      window.addEventListener('submit', event => window.submitted.push({
        inline: event.defaultPrevented,
        status: event.target.querySelector('[data-save-status]')?.textContent || '',
      }));
    });
    await page.route('**/*', async route => {
      const request = route.request();
      assert.equal(new URL(request.url()).origin, new URL(fixture.url).origin);
      if (request.method() === 'POST') {
        const path = new URL(request.url()).pathname;
        assert.equal(path, expectedAction, 'only the explicitly submitted section may write');
        expectedAction = undefined;
        assert.equal(request.resourceType(), 'fetch');
        assert.equal(request.headers().accept, 'application/json');
        posts.push(path);
        state = path.endsWith('/uploads/starter') ? 'starter' : path.endsWith('/grading-template') ? 'grading' : 'problem';
        const receipt = fixture.receipts[state];
        const payload = await new Response(request.postDataBuffer(), {
          headers: {'content-type': request.headers()['content-type']}
        }).formData();
        assert.equal(payload.get('inline_save'), 'yes');
        assert.equal(payload.get('revision'), String(receipt.previous_revision));
        assert.match(payload.get('save_request'), /^[a-f0-9]{32}$/);
        if (state !== 'problem') {
          assert.equal(payload.get(state + '_confirm'), 'yes');
          assert.equal(payload.get('file').name, state === 'starter' ? 'starter.zip' : 'grading-private.zip');
        }
        await route.fulfill({json: receipt});
      } else {
        assert.equal(request.method(), 'GET');
        await route.fulfill({contentType: 'text/html', headers: {'Content-Security-Policy': fixture.csp}, body: fixture.states[state]});
      }
    });
    const upload = () => page.locator('form[action$="/grading-template"]');
    const status = () => upload().locator('[data-save-status]');
    const file = {name: 'grading-private.zip', mimeType: 'application/zip', buffer: Buffer.from('synthetic-never-sent-to-server')};
    const open = async value => {
      state = value; posts = [];
      await page.goto(fixture.url);
    };
    const submit = async button => {
      const revision = Number(await page.locator('[data-draft-revision]').innerText());
      expectedAction = await button.evaluate(element => element.form.getAttribute('action'));
      await button.click();
      await page.waitForFunction(next => document.querySelector('[data-draft-revision]').textContent === next,
        String(revision + 1), {timeout: 5000});
      assert.equal(expectedAction, undefined);
      assert.match(await page.locator('[data-draft-save-overview]').innerText(), /서버 저장 완료/);
    };
    const unload = () => page.evaluate(() => !window.dispatchEvent(new Event('beforeunload', {cancelable: true})));
    const uploadButton = () => upload().getByRole('button', {name: '채점 템플릿 한 번에 저장', exact: true});

    await open('initial');
    assert.equal(await page.locator('form form').count(), 0);
    assert.equal(await page.locator('[data-save-status]').filter({hasText: '미저장'}).count(), 0); checks++;
    await page.locator('form[data-form-kind=problem] [name=description]').fill('저장한 문제 설명');
    await submit(page.getByRole('button', {name: '문제·일정 저장', exact: true}));
    const starter = page.locator('form[action$="/uploads/starter"]');
    await starter.locator('[type=file]').setInputFiles({...file, name: 'starter.zip'});
    assert.match(await starter.locator('[data-save-status]').innerText(), /파일 선택됨.*아직 서버에 저장되지/); checks++;
    await starter.locator('[name=starter_confirm]').check();
    await submit(starter.getByRole('button', {name: '자료 등록', exact: true}));
    await upload().locator('[type=file]').setInputFiles(file);
    assert.match(await status().innerText(), /파일 선택됨.*아직 서버에 저장되지/); checks++;
    await upload().locator('[name=grading_confirm]').check();
    await submit(uploadButton());
    assert.equal(posts.length, 3);
    const submitted = await page.evaluate(() => window.submitted);
    assert.equal(submitted.length, 3);
    assert.match(submitted[1].status, /전송·서버 저장 확인 중.*아직 저장 완료가 아닙니다/);
    assert.match(submitted[2].status, /전송·서버 저장 확인 중.*아직 저장 완료가 아닙니다/);
    assert.ok(submitted.every(item => item.inline));
    assert.equal(await unload(), false);
    assert.match(await page.locator('.draft-summary').innerText(), /교수자 채점 자료\s*서버 등록 완료/);
    assert.match(await page.locator('main').innerText(), /저장 버전 4/); checks++;

    await open('starter');
    await upload().locator('[type=file]').setInputFiles(file);
    await uploadButton().click();
    assert.equal(posts.length, 0);
    assert.deepEqual(await page.evaluate(() => invalidFields), ['grading_confirm']);
    assert.match(await status().innerText(), /필수 검토 확인란.*아직 서버로 전송되지/);
    assert.equal(await upload().locator('[name=grading_confirm]').getAttribute('required'), ''); checks++;
    await upload().locator('[name=grading_confirm]').check();
    assert.match(await status().innerText(), /파일 선택됨.*아직 서버에 저장되지/); checks++;

    await open('starter');
    await upload().locator('[name=grading_confirm]').check();
    await uploadButton().click();
    assert.equal(posts.length, 0);
    assert.deepEqual(await page.evaluate(() => invalidFields), ['file']);
    assert.match(await status().innerText(), /ZIP 파일을 선택.*아직 서버로 전송되지/); checks++;

    await open('starter');
    await uploadButton().click();
    assert.equal(posts.length, 0);
    assert.deepEqual(await page.evaluate(() => invalidFields), ['file', 'grading_confirm']);
    assert.match(await status().innerText(), /ZIP 파일을 선택.*필수 검토 확인란.*서버로 전송되지/); checks++;

    await open('starter');
    await page.locator('form[data-form-kind=problem] [name=description]').fill('저장하지 않은 설명');
    await upload().locator('[type=file]').setInputFiles(file);
    await upload().locator('[name=grading_confirm]').check();
    assert.equal(posts.length, 0);
    // Unlike a full-page POST, an inline upload keeps unrelated edits intact.
    await submit(uploadButton());
    assert.equal(posts.length, 1);
    assert.equal(await page.locator('form[data-form-kind=problem] [name=description]').inputValue(), '저장하지 않은 설명');
    assert.match(await page.locator('[data-draft-save-overview]').innerText(), /다른 미저장 입력/);
    assert.equal(await unload(), true); checks++;

    await open('problem');
    const pendingStarter = page.locator('form[action$="/uploads/starter"]');
    await pendingStarter.locator('[type=file]').setInputFiles({...file, name: 'starter.zip'});
    await pendingStarter.locator('[name=starter_confirm]').check();
    await upload().locator('[type=file]').setInputFiles(file);
    await upload().locator('[name=grading_confirm]').check();
    await submit(pendingStarter.getByRole('button', {name: '자료 등록', exact: true}));
    assert.equal(posts.length, 1);
    assert.ok(posts[0].endsWith('/uploads/starter'));
    assert.equal(await pendingStarter.locator('[type=file]').inputValue(), '');
    assert.match(await upload().locator('[type=file]').inputValue(), /grading-private\.zip$/);
    assert.equal(await upload().locator('[name=grading_confirm]').isChecked(), true);
    assert.equal(await unload(), true); checks++;
    await submit(uploadButton());
    assert.equal(posts.length, 2);
    assert.ok(posts[1].endsWith('/grading-template'));
    assert.equal(await upload().locator('[type=file]').inputValue(), '');
    assert.equal(await upload().locator('[name=grading_confirm]').isChecked(), false);
    assert.equal(await unload(), false); checks++;

    await open('invalidBeforeProblem');
    await page.locator('form[data-form-kind=problem] [name=description]').fill('저장한 문제 설명');
    await submit(page.getByRole('button', {name: '문제·일정 저장', exact: true}));
    assert.match(await page.getByRole('alert').innerText(), /올바른 채점 템플릿 ZIP/);
    assert.equal(await unload(), true); checks++;

    await open('invalid');
    assert.match(await page.getByRole('alert').innerText(), /올바른 채점 템플릿 ZIP/);
    assert.equal(await upload().locator('[type=file]').inputValue(), '');
    assert.equal(await upload().locator('[name=grading_confirm]').isChecked(), false);
    await uploadButton().click();
    assert.equal(posts.length, 0);
    assert.deepEqual(await page.evaluate(() => invalidFields), ['file', 'grading_confirm']);
    assert.match(await status().innerText(), /ZIP 파일을 선택.*필수 검토 확인란.*서버로 전송되지/); checks++;
    await upload().locator('[type=file]').setInputFiles(file);
    await upload().locator('[name=grading_confirm]').check();
    await upload().locator('[type=file]').setInputFiles({...file, buffer: Buffer.from('replacement')});
    assert.equal(await upload().locator('[name=grading_confirm]').isChecked(), false);
    assert.equal(await page.locator('[data-draft-input-error]').count(), 1); checks++;
    await upload().locator('[name=grading_confirm]').check();
    assert.match(await status().innerText(), /파일 선택됨.*아직 서버에 저장되지/);
    await submit(uploadButton());
    assert.equal(posts.length, 1);
    assert.equal(await page.locator('[data-draft-input-error]').count(), 0);
    assert.equal(await page.getByRole('alert').count(), 0);
    assert.match(await status().innerText(), /저장 완료 · 버전 4/); checks++;
    assert.deepEqual(dialogs, []);
    assert.deepEqual(errors, []);
    console.log(`${checks} grading upload browser feedback checks passed`);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
