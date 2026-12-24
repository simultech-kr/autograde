import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';

const entry = 'vs/workbench/workbench.desktop.main';

function regular(file) {
  const info = fs.lstatSync(file);
  if (!info.isFile()) throw new Error(`A regular desktop asset is required: ${file}`);
  return info;
}

function copyAsset(file, destination) {
  const info = regular(file);
  fs.copyFileSync(file, destination, fs.constants.COPYFILE_EXCL);
  if (process.platform !== 'win32') fs.chmodSync(destination, info.mode & 0o755);
}

// Keep our packaged main process, extension host, policy and HTML security
// settings. Only the renderer and its local assets come from the desktop bundle.
export function installDesktopWorkbench(renderer, appOut) {
  const js = path.join(renderer, entry + '.js');
  regular(js);
  const bundle = fs.readFileSync(js, 'utf8');
  for (const marker of ['_autograde.installCourseExtension', '_autograde.controlOwnWindowShare', 'AUTOGRADE_LINUX_DESKTOP']) {
    if (!bundle.includes(marker)) throw new Error(`Compiled desktop workbench lacks the Autograde policy: ${marker}`);
  }
  const target = path.join(appOut, entry + '.js');
  regular(target);
  fs.copyFileSync(js, target);
  copyAsset(path.join(renderer, entry + '.css'), path.join(appOut, entry + '.css'));
  const media = path.join(renderer, 'media');
  regular(path.join(media, 'codicon.ttf'));
  const mediaOut = path.join(appOut, 'media');
  fs.mkdirSync(mediaOut);
  for (const name of fs.readdirSync(media)) copyAsset(path.join(media, name), path.join(mediaOut, name));
  const stylesheet = '<link rel="stylesheet" href="../../../workbench/workbench.desktop.main.css">';
  for (const filename of ['workbench-dev.html', 'workbench.html']) {
    const htmlFile = path.join(appOut, 'vs/code/electron-browser/workbench', filename);
    regular(htmlFile);
    const html = fs.readFileSync(htmlFile, 'utf8');
    if (html.split('</head>').length !== 2) throw new Error(`Unexpected desktop workbench template: ${filename}`);
    if (!html.includes('href="../../../workbench/workbench.desktop.main.css"')) {
      fs.writeFileSync(htmlFile, html.replace('</head>', `${stylesheet}\n\t</head>`));
    }
  }
}

export function workbenchBuildEnvironment(node, inherited = process.env) {
  // Use one PATH even on Windows. Keep interpreter, loader and esbuild
  // overrides and any account credentials out of the upstream build.
  const env = {};
  for (const [key, value] of Object.entries(inherited)) {
    const name = key.toUpperCase();
    if (/^(PATH|HOME|USERPROFILE|LANG|LC_ALL|LC_CTYPE|TMPDIR|TMP|TEMP|SYSTEMROOT|WINDIR|PATHEXT|COMSPEC|LOCALAPPDATA|APPDATA)$/.test(name)) {
      env[name] = value;
    }
  }
  env.PATH = [path.dirname(node), env.PATH].filter(Boolean).join(path.delimiter);
  // Respect the full build's memory limits. A standalone or quick package
  // can use the normal esbuild parallelism of the machine.
  if (/^[1-9]\d*GiB$/.test(inherited.GOMEMLIMIT)) env.GOMEMLIMIT = inherited.GOMEMLIMIT;
  for (const name of ['GOGC', 'GOMAXPROCS']) {
    if (/^[1-9]\d*$/.test(inherited[name])) env[name] = inherited[name];
  }
  return env;
}

// The pinned build/next CLI cleans path.join(REPO_ROOT, --out) recursively.
// Give it a private child of a fresh sibling on the source drive, even if the
// Windows package is on a different volume. Keep reusable out/ intact.
export function bundleDesktopWorkbench(source, node, appOut) {
  source = fs.realpathSync(source);
  const relative = path.relative(source, fs.realpathSync(appOut));
  if (!path.isAbsolute(relative) && !relative.startsWith('..' + path.sep)) {
    throw new Error('Stage the desktop workbench outside the Code-OSS source');
  }
  const temporary = fs.mkdtempSync(path.join(path.dirname(source), '.ag-workbench-'));
  try {
    const renderer = path.join(temporary, 'renderer');
    execFileSync(node, ['build/next/index.ts', 'bundle', '--target', 'desktop', '--minify', '--out', path.relative(source, renderer)],
      { cwd: source, stdio: 'inherit', env: workbenchBuildEnvironment(node) });
    installDesktopWorkbench(renderer, appOut);
  } finally {
    fs.rmSync(temporary, { recursive: true, force: true, maxRetries: 3 });
  }
}
