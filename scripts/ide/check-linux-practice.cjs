'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

async function main() {
  const directory = fs.realpathSync(process.argv[2]);
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, 'linux-package.json'), 'utf8'));
  assert.equal(process.platform, 'linux');
  assert.equal(process.arch, manifest.arch);
  assert.equal(fs.realpathSync(process.execPath), fs.realpathSync(path.join(directory, manifest.executable)),
    'Run the practice check using the packaged Electron in Node mode');

  // Match the extension host: load only the files shipped in the finished app.
  const extension = path.join(directory, manifest.editorRoot, 'extensions', 'autograde');
  const { runLocalPractice } = require(path.join(extension, 'out', 'localPractice.js'));
  const result = await runLocalPractice({
    entrypoint: 'main.py',
    files: [
      {path: 'main.py', content: 'import sys\nfrom helper import double\nprint(sys.version_info[:2], double(int(input())))'},
      {path: 'helper.py', content: 'def double(value): return value * 2'},
    ],
    stdin: '21\n',
  });
  assert.deepEqual(result, {status: 'completed', stdout: '(3, 12) 42\n', stderr: '', exitCode: 0});
  console.log('Packaged Linux Electron ran the bundled Python practice with stdin and a sibling import');
}

main().catch(error => { console.error(error); process.exitCode = 1; });
