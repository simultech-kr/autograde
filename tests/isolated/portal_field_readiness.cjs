'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = ['network', 'model', 'readiness'].map(name =>
  fs.readFileSync(path.join(__dirname, '../../scripts/portal_field', name + '.js'), 'utf8')).join('\n');
const {FieldNetwork, FieldModel, FieldReadiness} = vm.runInNewContext(
  source + '\n({FieldNetwork, FieldModel, FieldReadiness})', {crypto: webcrypto}, {timeout: 1000});
const now = Date.UTC(2026, 11, 16, 10);
const expiry = now + 8 * 60 * 60 * 1000;

function record(state, seat, isolation = 'ok', checked = now) {
  const row = {schema: 'autograde.desk.v1', room: state.room.id, seat,
    checked, elapsed: 50, examples: 'ok', isolation};
  FieldModel.merge(state, [JSON.stringify(row)], checked);
}

function next(state, link, kind, target, {distributed = false, at = now} = {}) {
  const counts = FieldModel.summary(state, at);
  const before = JSON.stringify(state);
  const result = FieldReadiness.recommend(counts, link, state.observations, distributed);
  assert.equal(result.kind, kind);
  assert.equal(result.target, target);
  if (target) assert.ok(result.button?.trim());
  else assert.equal(result.button, undefined);
  assert.ok(result.title?.trim() && result.detail?.trim());
  assert.equal(JSON.stringify(state), before);
  assert.equal(state.production_approved, false);
  return result;
}

test('an expired session is read only, then turnover risk outranks even a broken network', () => {
  const state = FieldModel.create(3, now);
  Object.assign(state.observations, {publish: 'blocked', turnover: 'blocked'});
  record(state, 1);
  record(state, 1, 'timeout');
  record(state, 2, 'runtime');
  for (const link of ['failed', 'conflict']) {
    next(state, link, 'hold', undefined, {at: expiry});
    const first = next(state, link, 'urgent', 'turnover');
    assert.match(first.detail, /이전 사용자/);
  }
  state.observations.turnover = 'solo';
  const failure = next(state, 'failed', 'urgent', 'network');
  const conflict = next(state, 'conflict', 'urgent', 'network');
  assert.notEqual(failure.title, conflict.title);
  next(state, 'warning', 'urgent', 'recheck');
  record(state, 1, 'ok', now + 1);
  next(state, 'warning', 'urgent', 'failed');
  record(state, 2, 'ok', now + 1);
  next(state, 'warning', 'urgent', 'publish');
  state.observations.publish = 'solo';
  const warning = next(state, 'warning', 'hold', 'network');
  assert.match(warning.title, /인증서/);
});

test('the first file handoff, partial collection and missing school network have distinct guidance', () => {
  const state = FieldModel.create(2, now);
  next(state, 'missing', 'guide', 'download');
  next(state, 'missing', 'guide', 'missing', {distributed: true});
  record(state, 1);
  const reopened = FieldModel.restore(JSON.stringify(state), now);
  next(reopened, 'missing', 'guide', 'missing');
  record(reopened, 2);
  next(reopened, 'missing', 'guide', 'network');
  next(reopened, 'routes', 'guide', 'publish');
  Object.assign(reopened.observations, {publish: 'helped', login: 'solo'});
  next(reopened, 'routes', 'guide', 'submit');
});

test('every manual task must be independently completed even if all seats and the browser passed', () => {
  const state = FieldModel.create(1, now);
  record(state, 1);
  const items = Object.keys(state.observations);
  assert.equal(items.length, 6);
  for (const id of items) state.observations[id] = 'blocked';
  next(state, 'passed', 'urgent', 'turnover');
  for (const id of items) state.observations[id] = 'solo';
  for (const id of items) {
    for (const [value, kind] of [['unseen', 'guide'], ['helped', 'hold'], ['blocked', 'urgent']]) {
      state.observations[id] = value;
      next(state, 'passed', kind, id);
      next(state, 'routes', kind, id);
    }
    state.observations[id] = 'solo';
  }
});

test('unknown network states cannot complete a rehearsal', () => {
  const state = FieldModel.create(1, now);
  record(state, 1);
  for (const id of Object.keys(state.observations)) state.observations[id] = 'solo';
  const counts = FieldModel.summary(state, now);
  for (const link of [undefined, null, '', true, 'ok', 'future-status']) {
    const decision = FieldReadiness.recommend(counts, link, state.observations, true);
    assert.equal(decision.kind, 'hold');
    assert.notEqual(decision.target, 'save');
  }
});

test('only an independent rehearsal with complete seats and an actual browser run leads to save', () => {
  const state = FieldModel.create(1, now);
  record(state, 1);
  for (const id of Object.keys(state.observations)) state.observations[id] = 'solo';
  const checks = Object.fromEntries(['public_next', 'public_web', 'public_api', 'ide_api',
    'student_shell', 'student_js', 'student_css', 'student_bootstrap', 'python_frame'].map(k => [k, 'ok']));
  const routes = {schema: 'autograde.station.v1', portal_release: 'R10.34', scope: 'routes', ok: true,
    checked_at: '2026-12-16T10:00:00Z', production_approved: false, checks};
  next(state, FieldNetwork.status(null), 'guide', 'network');
  state.network = FieldNetwork.parse(JSON.stringify(routes), state.room, now);
  const incomplete = next(state, FieldNetwork.status(state.network), 'hold', 'network');
  assert.match(incomplete.detail, /브라우저/);
  const browser = {...routes, scope: 'browser', checks: {...checks, python_browser: 'ok'}};
  state.network = FieldNetwork.parse(JSON.stringify(browser), state.room, now);
  const saved = FieldModel.restore(JSON.stringify(state), now);
  const link = FieldNetwork.status(saved.network);
  const done = next(saved, link, 'ok', 'save');
  assert.match(done.detail, /기관 승인.*별도/);
  next(saved, link, 'hold', undefined, {at: expiry});
  record(saved, 1, 'mismatch');
  next(saved, link, 'urgent', 'recheck');
  record(saved, 1, 'runtime', now + 1);
  next(saved, link, 'urgent', 'failed');
  record(saved, 1, 'ok', now + 2);
  next(saved, link, 'ok', 'save');
});
