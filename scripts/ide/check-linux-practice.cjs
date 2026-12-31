'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

// This script also runs alone inside the isolated Linux trial. Keep its
// allowlist in lockstep with the classroom checker's practiceDigests.
function checksPracticeExamples(version) {
  if (['0.5.34', '0.5.36', '0.5.38', '0.5.40', '0.5.41', '0.5.42'].includes(version)) return true;
  if (typeof version === 'string' && /^0\.5\.(2[6-9]|3[0-3])$/.test(version)) return false;
  throw new Error('Unreviewed IDE version');
}

async function main() {
  const directory = fs.realpathSync(process.argv[2]);
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, 'linux-package.json'), 'utf8'));
  assert.equal(process.platform, 'linux');
  assert.equal(process.arch, manifest.arch);
  assert.equal(fs.realpathSync(process.execPath), fs.realpathSync(path.join(directory, manifest.executable)),
    'Run the practice check using the packaged Electron in Node mode');

  // Match the extension host: load only the files shipped in the finished app.
  const extension = path.join(directory, manifest.editorRoot, 'extensions', 'autograde');
  const examples = checksPracticeExamples(manifest.extensionVersion);
  const pkg = JSON.parse(fs.readFileSync(path.join(extension, 'package.json'), 'utf8'));
  assert.equal(pkg.version, manifest.extensionVersion, 'Packaged extension version does not match the IDE');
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
  if (examples) {
    const { normalizeAssignments } = require(path.join(extension, 'out/helpers.js'));
    const { comparePracticeOutput } = require(path.join(extension, 'out/practiceExamples.js'));
    const [lesson] = normalizeAssignments({assignments: [{
      assignment_id: 'practice-sample', environment_package: 'python-3.12',
      practice_examples: [{title: '무료 시간 직후 첫 1분', input: '31\n', output: '500\n'}],
    }]});
    const [example] = lesson.practiceExamples;
    for (const [formula, match] of [['n // 10', false], ['(n + 9) // 10', true]]) {
      const program = 'n = int(input()) - 30\nprint((' + formula + ') * 500)\n';
      const run = await runLocalPractice({
        files: [{path: 'main.py', content: program}], entrypoint: 'main.py', stdin: example.input,
      });
      assert.equal(run.status, 'completed');
      assert.equal(comparePracticeOutput(run.stdout, example.output).match, match);
    }
    console.log('Packaged Linux practice: input 31, mismatch 0, match 500');
  }
}

module.exports.checksPracticeExamples = checksPracticeExamples;
if (require.main === module) main().catch(error => { console.error(error); process.exitCode = 1; });
