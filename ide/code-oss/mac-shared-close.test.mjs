import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { EventEmitter } from 'node:events';
import * as fs from 'node:fs';
import { tmpdir } from 'node:os';
import * as path from 'node:path';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import { patchMacSharedClose } from './mac-shared-close.mjs';

// Small inert stand-ins for the two main-process modules and the minified
// workbench. Execute the transformed callbacks instead of checking strings.
function fixture(t) {
  const root = fs.mkdtempSync(path.join(tmpdir(), 'autograde-close-'));
  t.after(() => fs.rmSync(root, {recursive: true, force: true}));
  const app = path.join(root, 'Autograde IDE.app');
  const write = (relative, source) => {
    const file = path.join(app, 'Contents/Resources', relative);
    fs.mkdirSync(path.dirname(file), {recursive: true});
    fs.writeFileSync(file, source);
    return file;
  };
  const manifest = write('autograde/bundle.json', JSON.stringify({
    schema: 1, distribution: 'macos-shared-lab-pilot', editorRoot: 'editor/app',
  }));
  const lifecycle = write('editor/app/out/vs/platform/lifecycle/electron-main/lifecycleMainService.js', `
    const windowAllClosedListener = () => {
      if (this._quitRequested || !isMacintosh) { electron.app.quit(); }
    };
    app.on("window-all-closed", windowAllClosedListener);`);
  const activation = write('editor/app/out/vs/code/electron-main/app.js', `
    app.on("activate", async (event, hasVisibleWindows) => {
      if (!hasVisibleWindows) { await this.windowsMainService?.openEmptyWindow({ context: OpenContext.DOCK }); }
    });`);
  const renderer = write('editor/app/out/vs/workbench/workbench.desktop.main.js',
    '({onBeforeShutdown({veto:e,reason:t}){if(t===1){let i=this.configurationService.getValue("window.confirmBeforeClose"),n=i==="always";' +
    'if(n)return e((async()=>{if(!isMacintosh)await this.nativeHostService.getWindowCount();let a=!0;' +
    'return n&&(a=await original.confirmOnShutdown()),a&&this.progressOnBeforeShutdown(t),!a})(),"veto.confirmBeforeClose")}' +
    'this.progressOnBeforeShutdown(t)}})');
  return {app, manifest, lifecycle, activation, renderer};
}

const read = file => fs.readFileSync(file, 'utf8');

function seat(files, {platform = 'darwin', lifetime = 'shared', count = 1, setting = 'never'} = {}) {
  const events = [], app = new EventEmitter(), prompts = [];
  app.quit = () => events.push('quit');
  const process = {platform, env: {AUTOGRADE_LEARNING_LIFETIME: lifetime}};
  const context = {
    app, electron: {app}, process, vscode: {process}, isMacintosh: platform === 'darwin', OpenContext: {DOCK: 3},
    windowsMainService: {openEmptyWindow: () => events.push('empty')},
    original: {confirmOnShutdown: () => { events.push('ordinary'); return true; }},
  };
  runInNewContext(read(files.lifecycle), context);
  runInNewContext(read(files.activation), context);
  const workbench = runInNewContext(read(files.renderer), context);
  return {events, prompts, app, async close(confirmed, reason = 1) {
    const veto = await workbench.onBeforeShutdown.call({
      configurationService: {getValue: () => setting},
      nativeHostService: {getWindowCount: async () => count},
      dialogService: {confirm: async prompt => { prompts.push(prompt); return {confirmed}; }},
      progressOnBeforeShutdown: () => events.push('progress'),
    }, {reason, veto: promise => promise});
    if (!veto && reason === 1 && --count === 0) app.emit('window-all-closed');
    return veto;
  }};
}

test('shared Mac last close always confirms, cancellation keeps the seat and Dock cannot reopen it during shutdown', async t => {
  const files = fixture(t);
  patchMacSharedClose(files.app);
  const s = seat(files);
  assert.equal(await s.close(false), true);
  assert.deepEqual(s.events, []);
  const prompt = s.prompts[0];
  assert.match(prompt.message, /마지막 창/);
  assert.match(prompt.detail, /실습 폴더.*로그인 정보.*삭제.*취소.*서버 저장/);
  assert.equal(prompt.checkbox, undefined);
  assert.equal(prompt.primaryButton, '&&Close Window');
  const accepted = s.close(true);
  s.app.emit('activate', {}, false);
  assert.equal(await accepted, false);
  s.app.emit('activate', {}, false);
  assert.deepEqual(s.events, ['progress', 'quit']);
  assert.equal(s.prompts.length, 2);
});

test('other windows retain the original preference, and reload does not close the seat', async t => {
  const files = fixture(t);
  patchMacSharedClose(files.app);
  for (const setting of ['always', 'never']) {
    const s = seat(files, {setting, count: 2});
    await s.close(true, 3);
    await s.close(true);
    assert.deepEqual(s.events, setting === 'always' ? ['progress', 'ordinary', 'progress'] : ['progress', 'progress']);
    assert.equal(s.prompts.length, 0);
    await s.close(true);
    assert.equal(s.prompts.length, 1);
    assert.equal(s.events.at(-1), 'quit');
  }
});

test('ordinary Mac and other operating systems retain their original close and activation behavior', async t => {
  const files = fixture(t);
  patchMacSharedClose(files.app);
  const personal = seat(files, {lifetime: 'persistent'});
  await personal.close(true);
  personal.app.emit('activate', {}, false);
  assert.deepEqual(personal.events, ['progress', 'empty']);
  for (const platform of ['linux', 'win32']) {
    const s = seat(files, {platform, setting: 'always'});
    await s.close(true);
    assert.deepEqual(s.events, ['ordinary', 'progress', 'quit']);
    assert.equal(s.prompts.length, 0);
  }
});

test('a staging copy receives verifiable hashes and a second pass leaves every byte untouched', t => {
  const files = fixture(t);
  const first = patchMacSharedClose(files.app);
  assert.equal(first.files.length, 3);
  for (const record of first.files) {
    assert.equal(record.changed, true);
    assert.equal(record.sha256, createHash('sha256').update(read(path.join(files.app, record.path))).digest('hex'));
  }
  assert.deepEqual(patchMacSharedClose(files.app).files, first.files.map(item => ({...item, changed: false})));
});

test('refuse upstream drift, duplicate callbacks and foreign bundles before changing any module', t => {
  for (const target of ['renderer', 'lifecycle', 'activation', 'manifest']) {
    const files = fixture(t);
    if (target === 'manifest') fs.writeFileSync(files.manifest, '{}');
    else fs.appendFileSync(files[target], read(files[target]));
    const unchanged = [files.lifecycle, files.activation, files.renderer].map(read);
    assert.throws(() => patchMacSharedClose(files.app), /Unexpected|Expected/);
    assert.deepEqual([files.lifecycle, files.activation, files.renderer].map(read), unchanged);
  }
});
