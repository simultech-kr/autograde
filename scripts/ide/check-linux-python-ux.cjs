'use strict';

// Load the installed package only. This does not grant trust or launch the editor.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = fs.realpathSync(process.argv[2]);
const manifest = JSON.parse(fs.readFileSync(path.join(root, 'linux-package.json'), 'utf8'));
assert.equal(process.platform, 'linux');
assert.equal(process.arch, manifest.arch);
assert.equal(fs.realpathSync(process.execPath), fs.realpathSync(path.join(root, 'runtime/bin/node')));
const extension = path.join(root, 'editor/app/extensions/autograde');
assert.equal(require(path.join(extension, 'package.json')).version, manifest.extensionVersion);
const home = require(path.join(extension, 'out/learningHome.js'));
const { safeAssignmentDirectoryName } = require(path.join(extension, 'out/helpers.js'));
const { parseAcceptedAssignments } = require(path.join(extension, 'out/acceptedAssignmentCatalog.js'));
const state = {
  sharedSession: true, authenticated: false, trusted: false, hasWorkspace: true,
  serviceBaseUrl: 'https://demo.example.test',
};
const render = context => home.renderLearningHome(context, 'qa', {initialForm: 'claim'});
const before = render(state);
assert.match(before, /data-action="manageTrust"[^>]*>작업 영역 신뢰 설정 열기/);
assert.match(before, /상위 폴더는 신뢰하지 마세요/);
assert.match(before, /id="claim-code"[^>]* disabled/);
assert.equal(home.learningHomeCommand('manageTrust'), 'workbench.trust.manage');
assert.equal(home.learningHomeAction({type: 'learningAction', action: 'manageTrust', arguments: [true]}), undefined);
const after = render({...state, trusted: true});
assert.doesNotMatch(after, /data-action="manageTrust"/);
assert.match(after, /id="claim-code"(?![^>]* disabled)/);
const [entry] = parseAcceptedAssignments({assignments: [{
  title: '캠퍼스 자전거 대여료 계산하기', assignment_id: 'basn_1', course_key: 'demo',
  accepted_at: '2026-12-15T00:00:00Z', course_name: 'Python 첫 수업', status: 'available',
  current_session_authorized: true, can_submit: true, can_reconnect: false,
}]});
assert.equal(entry.courseLabel, 'Python 첫 수업');
const { title, assignmentId: id } = entry;
assert.equal(safeAssignmentDirectoryName({id, key: 'draft_DL11EekLsQHdhOFXRvRAOCJw', title}),
  '캠퍼스-자전거-대여료-계산하기');
assert.equal(safeAssignmentDirectoryName({id, key: 'lab01', title}), 'lab01');
console.log('PASS', manifest.extensionVersion, 'restricted and trusted home rendering, assignment folders');
