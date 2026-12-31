#!/usr/bin/env node
// Build-time only. Run on a staging copy before inventory and code signing.
import { createHash, randomUUID } from 'node:crypto';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { fileURLToPath } from 'node:url';
import { protectMacBuild } from './mac-build-privacy.mjs';

const resources = 'Contents/Resources';
const shared = '(isMacintosh && process.env.AUTOGRADE_LEARNING_LIFETIME === "shared")';
const renderer = 'workbench/workbench.desktop.main.js';

// Only the bundled renderer is loaded. Match the pinned Code-OSS close hook
// without relying on a specific esbuild variable name. Keep the original veto
// and progress path for every other window, including a cancelled close.
function closeConfirmation(source) {
  const match = /onBeforeShutdown\(\{veto:([\w$]+),reason:([\w$]+)\}\)\{if\(\2===1\)\{let [\w$]+=this\.configurationService\.getValue\("window\.confirmBeforeClose"\),([\w$]+)=[^;]{1,240};/g;
  const entries = [...source.matchAll(match)];
  if (entries.length !== 1) throw new Error('Unexpected desktop close handler');
  const [{0: header, 1: veto, 2: reason, 3: enabled, index}] = entries;
  const start = index + header.length;
  const end = source.indexOf(',"veto.confirmBeforeClose")', start);
  const original = `if(${enabled})return ${veto}((async()=>{`;
  const patched = `const autogradeSeat=globalThis.vscode?.process?.platform==="darwin"&&globalThis.vscode.process.env.AUTOGRADE_LEARNING_LIFETIME==="shared";` +
    `if(${enabled}||autogradeSeat)return ${veto}((async()=>{` +
    `if(autogradeSeat&&await this.nativeHostService.getWindowCount()===1){` +
    `const answer=await this.dialogService.confirm({message:"마지막 창을 닫고 공용 실습을 종료할까요?",` +
    `detail:"이 Mac의 실습 폴더와 강의자료, 로그인 정보가 삭제됩니다. 서버에 저장한 내용과 별도로 내보낸 파일은 남습니다. 저장 여부가 확실하지 않으면 취소한 뒤 서버 저장 상태를 확인하세요.",` +
    `primaryButton:"&&Close Window"});` +
    `if(answer.confirmed)this.progressOnBeforeShutdown(${reason});return !answer.confirmed;}`;
  const body = source.slice(start, end);
  if (end < start || body.length > 1800 || !body.includes('.confirmOnShutdown(') ||
      !body.includes('this.nativeHostService.getWindowCount()') || !body.includes('this.progressOnBeforeShutdown(')) {
    throw new Error('Unexpected desktop confirmation flow');
  }
  if (body.startsWith(patched)) return source;
  if (!body.startsWith(original)) throw new Error('Unexpected desktop close veto');
  return source.slice(0, start) + patched + source.slice(start + original.length);
}
// Electron emits window-all-closed after the close veto and any other windows.
// Its ordinary quit path runs Code-OSS shutdown and then the seat supervisor.
// A shared seat already opens its own workspace. A Dock activation during the
// close must not keep that seat alive by creating a second, empty window.
const edits = [
  {
    file: 'platform/lifecycle/electron-main/lifecycleMainService.js',
    anchor: 'const windowAllClosedListener = () => {',
    before: 'if (this._quitRequested || !isMacintosh) {',
    after: `if (this._quitRequested || !isMacintosh || ${shared}) {`,
    next: 'electron.app.quit();',
  },
  {
    file: 'code/electron-main/app.js',
    anchor: 'app.on("activate", async (event, hasVisibleWindows) => {',
    before: 'if (!hasVisibleWindows) {',
    after: `if (!hasVisibleWindows && !${shared}) {`,
    next: 'await this.windowsMainService?.openEmptyWindow({ context: OpenContext.DOCK });',
  },
];

function readAsset(app, relative) {
  let file = app;
  const parts = relative.split('/');
  for (const [index, name] of parts.entries()) {
    file = path.join(file, name);
    const stat = fs.lstatSync(file);
    if (index === parts.length - 1 ? !stat.isFile() : !stat.isDirectory()) {
      throw new Error(`Expected an unlinked bundle asset: ${relative}`);
    }
  }
  return fs.readFileSync(file, 'utf8');
}

export function patchMacSharedClose(app, {compact = false} = {}) {
  app = path.resolve(app);
  if (!app.endsWith('.app') || !fs.lstatSync(app).isDirectory()) throw new Error('Expected a staged Mac app');
  const bundle = JSON.parse(readAsset(app, resources + '/autograde/bundle.json'));
  if (bundle.schema !== 1 || bundle.distribution !== 'macos-shared-lab-pilot' || bundle.editorRoot !== 'editor/app') {
    throw new Error('Expected a shared Autograde Mac package');
  }
  // A full rebuild already scans the staging tree. The pinned delta builder
  // goes through this same privacy check before sealing the updated app.
  const privacy = compact ? protectMacBuild(path.join(app, resources, 'editor/app'), app) : undefined;
  // Check all upstream hooks, even on an already patched app, before writing.
  const plans = [...edits, {file: renderer}].map(({file, anchor, before, after, next}) => {
    const relative = `${resources}/editor/app/out/vs/${file}`;
    const source = readAsset(app, relative);
    let updated;
    if (file === renderer) {
      updated = closeConfirmation(source);
    } else {
      const original = source.includes(after) ? after : before;
      const location = source.indexOf(original);
      const body = source.slice(source.indexOf(anchor), location);
      if (source.split(anchor).length !== 2 || source.split(original).length !== 2 ||
          (original === after && source.includes(before)) || !body.startsWith(anchor) || body.includes('}') ||
          !source.slice(location + original.length).trimStart().startsWith(next)) {
        throw new Error(`Unexpected Code-OSS window lifecycle hook: ${file}`);
      }
      updated = source.replace(original, after);
    }
    return {path: relative, changed: updated !== source, updated,
      sha256: createHash('sha256').update(updated).digest('hex')};
  });
  const files = plans.map(({updated, ...record}) => {
    if (record.changed) {
      const target = path.join(app, record.path);
      const temporary = target + '.' + randomUUID();
      fs.writeFileSync(temporary, updated, {flag: 'wx', mode: fs.statSync(target).mode & 0o755});
      try { fs.renameSync(temporary, target); }
      finally { fs.rmSync(temporary, {force: true}); }
    }
    return record;
  });
  return {schema: 1, files, ...(privacy ? {privacy} : {})};
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const compact = args[0] === '--compact';
  if (compact) args.shift();
  if (args.length !== 2 || args[0] !== '--app') {
    throw new Error('Usage: node ide/code-oss/mac-shared-close.mjs [--compact] --app STAGING_COPY.app');
  }
  console.log(JSON.stringify(patchMacSharedClose(args[1], {compact})));
}
