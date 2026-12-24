'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../scripts/portal_field/model.js'), 'utf8');
const network = fs.readFileSync(path.join(__dirname, '../../scripts/portal_field/network.js'), 'utf8');
const {create, restore, merge, remove, summary, tone} =
  vm.runInNewContext(network + '\n' + source + '\nFieldModel', {crypto: webcrypto}, {timeout: 1000});
const now = Date.UTC(2026, 11, 16, 10);
const expiry = now + 8 * 60 * 60 * 1000;
const skew = 120000;
const plain = value => JSON.parse(JSON.stringify(value));
const row = (state, overrides = {}) => ({
  schema: 'autograde.desk.v1', room: state.room.id, seat: 1, checked: now, elapsed: 510,
  examples: 'ok', isolation: 'ok', ...overrides,
});
const report = (state, overrides) => JSON.stringify(row(state, overrides));
const counts = extra => ({added: 0, replaced: 0, duplicate: 0, older: 0, conflict: 0,
  invalid: 0, wrongRoom: 0, clock: 0, ...extra});

test('an offline session needs no DOM, local storage or network and has independent ids', () => {
  const state = create(1, now);
  assert.match(state.room.id, /^[0-9a-f]{16}$/);
  assert.notEqual(create(1, now).room.id, state.room.id);
  assert.deepEqual(plain(state), {
    schema: 'autograde.field.v2',
    room: {schema: 'autograde.room.v1', id: state.room.id, count: 1, created: now},
    reports: [], rechecks: [], network: null,
    observations: {publish: 'unseen', login: 'unseen', submit: 'unseen', turnover: 'unseen',
      reconcile: 'unseen', restore: 'unseen'},
    production_approved: false,
  });
  assert.equal(create(120, now).room.count, 120);
  for (const count of [0, 121, 1.5, '3', null, Infinity]) {
    assert.throws(() => create(count, now), /invalid_room/);
  }
  assert.throws(() => create(5, NaN), /invalid_room/);
  assert.throws(() => create(5, 0), /invalid_room/);
});

test('an unordered batch reconciles retries, failure after success, and existing reports', () => {
  const state = create(5, now);
  merge(state, [report(state), report(state, {seat: 3}), report(state, {seat: 4})], now);
  const before = JSON.stringify(state);
  const later = report(state, {checked: now + 12, isolation: 'mismatch'});
  const raws = [
    report(state), later, report(state, {seat: 3}), report(state, {seat: 5}), later,
    report(state, {seat: 4, checked: now - 200}), report(state, {seat: 5}),
    report(state, {seat: 2, examples: 'timeout', isolation: 'skipped'}),
  ];
  const expected = counts({added: 2, duplicate: 3, replaced: 1, older: 2});
  assert.deepEqual(plain(merge(state, raws, now)), expected);
  const alt = restore(before, now);
  assert.deepEqual(plain(merge(alt, raws.reverse(), now)), expected);
  assert.deepEqual(plain(alt), plain(state));
  assert.deepEqual(plain(state.reports).map(r => r.seat), [1, 2, 3, 4, 5]);
  assert.equal(state.reports[0].isolation, 'mismatch');
  assert.equal(state.reports[1].examples, 'timeout');
  assert.equal(remove(state, 4, now), true);
  assert.equal(remove(state, 4, now), false);
  assert.equal(remove(state, '5', now), false);
  Object.assign(state.observations, {publish: 'solo', login: 'helped', restore: 'blocked'});
  assert.deepEqual(plain(summary(state, now)), {
    passed: 2, failed: 2, missing: 1, recheck: 0, expired: false, solo: 1, helped: 1, blocked: 1, unseen: 3,
  });
  assert.deepEqual(plain(restore(JSON.stringify(state, null, 2), now)), plain(state));
});

test('an inconsistent tie quarantines a prior pass or an empty seat, independently of file order', () => {
  const state = create(5, now);
  merge(state, [report(state)], now);
  const original = JSON.stringify(state);
  const conflict = [
    report(state, {seat: 2, checked: now + 10}), report(state, {seat: 2, checked: now + 10, elapsed: 500}),
    report(state, {seat: 2}), report(state, {checked: now + 30}),
    report(state, {checked: now + 30, isolation: 'runtime'}),
  ];
  for (const raws of [conflict, [...conflict].reverse()]) {
    const saved = restore(original, now);
    assert.deepEqual(plain(merge(saved, raws, now)), counts({conflict: 4, older: 1}));
    assert.deepEqual(plain(saved.reports), plain(state.reports));
    assert.deepEqual(plain(saved.rechecks), [
      {seat: 1, reason: 'conflict', after: now + 30},
      {seat: 2, reason: 'conflict', after: now + 10},
    ]);
    const reopened = restore(JSON.stringify(saved), now);
    assert.equal(remove(reopened, 1, now), false);
    assert.equal(remove(reopened, 2, now), false);
    const retry = new Set();
    assert.deepEqual(plain(merge(reopened, [conflict[0], conflict[3]], now, retry)), counts({older: 2}));
    assert.deepEqual([...retry].sort(), [1, 2]);
    assert.deepEqual(plain(reopened), plain(saved));
    assert.deepEqual(plain(summary(reopened, now)), {
      passed: 0, failed: 0, missing: 3, recheck: 2, expired: false, solo: 0, helped: 0, blocked: 0, unseen: 6,
    });
    assert.equal(tone(reopened, 1), 'recheck');
    assert.equal(tone(reopened, 2), 'recheck');
    assert.equal(tone(reopened, 3), 'missing');
    assert.deepEqual(plain(merge(reopened, [
      report(saved, {checked: now + 31}), report(saved, {seat: 2, checked: now + 11, isolation: 'runtime'}),
    ], now)), counts({added: 1, replaced: 1}));
    assert.equal(tone(reopened, 1), 'passed');
    assert.equal(tone(reopened, 2), 'failed');
    assert.equal(summary(reopened, now).recheck, 0);
  }
  assert.deepEqual(plain(merge(state, [report(state, {elapsed: 509})], now)), counts({conflict: 1}));
  const reversed = Object.fromEntries(Object.entries(row(state)).reverse());
  assert.deepEqual(plain(merge(state, [JSON.stringify(reversed)], now)), counts({duplicate: 1}));
  assert.equal(tone(restore(JSON.stringify(state), now), 1), 'recheck');
  assert.equal(remove(state, 1, now), false);
  assert.deepEqual(plain(state.reports), [row(state)]);
});

test('a clock outlier holds the seat, not the room, until a later valid run', () => {
  const initial = create(4, now);
  merge(initial, [report(initial), report(initial, {seat: 2, checked: now + 25})], now);
  const batch = [
    report(initial, {checked: now - skew - 1}),
    report(initial, {checked: now + 20}),
    report(initial, {seat: 2, checked: expiry + 86400000}),
    report(initial, {seat: 3, checked: now + 11 + skew}),
    report(initial, {seat: 4}),
  ];
  for (const raws of [batch, [...batch].reverse()]) {
    const state = restore(JSON.stringify(initial), now);
    const retry = new Set();
    assert.deepEqual(plain(merge(state, raws, now + 10, retry)), counts({clock: 4, added: 1}));
    assert.deepEqual([...retry].sort(), [1, 2, 3]);
    assert.deepEqual(plain(state.rechecks), [
      {seat: 1, reason: 'clock', after: now + 20},
      {seat: 2, reason: 'clock', after: now + 25},
      {seat: 3, reason: 'clock', after: now + 10},
    ]);
    assert.deepEqual(plain(state.reports.slice(0, 2)), plain(initial.reports));
    const again = restore(JSON.stringify(state), now + 25);
    const replay = again.rechecks.map(({seat, after}) => report(again, {seat, checked: after}));
    assert.deepEqual(plain(merge(again, replay, now + 25)), counts({older: 2, duplicate: 1}));
    assert.equal(remove(again, 1, now + 25), false);
    assert.equal(summary(again, now + 25).recheck, 3);
    assert.equal(summary(again, now + 25).passed, 1);
    assert.equal(summary(again, now + 25).missing, 0);
    const fixed = again.rechecks.map(({seat, after}) => report(again, {seat, checked: after + 1}));
    assert.deepEqual(plain(merge(again, fixed, now + 26)), counts({added: 1, replaced: 2}));
    assert.equal(summary(again, now + 26).passed, 4);
    assert.equal(summary(again, now + 26).recheck, 0);
  }
});

test('only allowlisted anonymous reports are retained, irrespective of the other inputs', () => {
  const state = create(90, now);
  const wrongRoom = create(90, now);
  const bad = [
    {seat: '1'}, {seat: 0}, {seat: 91}, {seat: 1.1}, {checked: 20.5}, {elapsed: '5'}, {elapsed: -1},
    {elapsed: 120001}, {schema: 'autograde.station.v1'}, {room: state.room.id + 'a'},
    {isolation: 'skipped'}, {examples: 'skipped', isolation: 'skipped'},
    {examples: 'timeout'}, {examples: 'unsupported', isolation: 'timeout'},
    {examples: 'offline'}, {isolation: 'unchecked'}, {examples: ['ok']},
    {examples: 'ok '}, {seatKey: 'private'}, {filename: 'private'}, {production_approved: false},
  ].map(fields => report(state, fields));
  bad.push([], null, '', 'null', '[1]', 4, '{', '{"__proto__":{"seat":1}}', ' '.repeat(2050) + report(state),
    report(state).replace('"seat":1', '"seat":3,"seat":1'),
    report(state).replace('"seat":1', '"seat":1.0000000000000000001'),
    report(state).replace('"seat":1', '"__proto__":null,"seat":1'));
  const safe = report(state, {seat: 90, examples: 'unsupported', isolation: 'skipped', elapsed: 0});
  const stats = merge(state, [...bad, report(wrongRoom), safe], now);
  assert.deepEqual(plain(stats), counts({invalid: bad.length, wrongRoom: 1, added: 1}));
  assert.deepEqual(plain(state.reports), [JSON.parse(safe)]);
  assert.equal(JSON.stringify(state).includes('private'), false);
});

test('clock tolerance, eight-hour expiry, and post-expiry read-only review', () => {
  const state = create(4, now);
  const reports = [-skew, -skew - 1, skew, skew + 1].map((offset, i) =>
    report(state, {checked: now + offset, seat: i + 1}));
  assert.deepEqual(plain(merge(state, reports, now)), counts({clock: 2, added: 2}));
  assert.equal(summary(state, expiry - 1).expired, false);
  assert.equal(summary(state, expiry).expired, true);
  assert.equal(summary(state, now - skew - 1).expired, true);
  assert.equal(summary(state, NaN).expired, true);
  const raw = JSON.stringify(state);
  assert.deepEqual(plain(merge(state, reports, expiry)), counts({clock: 4}));
  assert.equal(remove(state, 1, expiry), false);
  assert.equal(JSON.stringify(state), raw);
  assert.deepEqual(plain(restore(raw, expiry + 1)), plain(state));
  assert.throws(() => restore(raw, now - skew - 1), /invalid_field/);
  const retries = new Set();
  assert.deepEqual(plain(merge(state, [report(state, {checked: expiry})], expiry - 1, retries)), counts({clock: 1}));
  assert.deepEqual([...retries], [1]);
  assert.deepEqual(plain(merge(state, [report(state, {checked: expiry - 1})], expiry - 1)), counts({older: 1}));
  assert.equal(tone(state, 1), 'recheck');
  assert.deepEqual(plain(restore(JSON.stringify(state), expiry)), plain(state));
  state.reports[0].checked = expiry;
  assert.throws(() => restore(JSON.stringify(state), expiry + skew), /invalid_field/);
});

test('invalid and ambiguous saved records never restore, including edited approval flags', () => {
  const state = create(4, now);
  merge(state, [report(state), report(state, {seat: 3})], now);
  const failures = [
    s => {s.schema = 'v2';}, s => {s.production_approved = true;}, s => {delete s.production_approved;},
    s => {s.room.count = 0;}, s => {s.room.created = now + skew + 1;}, s => {s.room.id = 'not-a-room';},
    s => {s.room.user = 'private';}, s => {s.observations.x = 'solo';}, s => {delete s.observations.login;},
    s => {s.observations.publish = 'approved';}, s => {s.observations = null;}, s => {s.filename = 'private';},
    s => {s.reports.reverse();}, s => {s.reports[1].seat = 1;}, s => {s.reports[0].name = 'private';},
    s => {s.reports[0].room = create(1, now).room.id;}, s => {s.reports = [null];},
    s => {s.reports[0].checked = now - skew - 1;}, s => {s.reports[0].seat = 5;},
  ];
  for (const edit of failures) {
    const changed = plain(state);
    edit(changed);
    assert.throws(() => restore(JSON.stringify(changed), now), /invalid_field/);
  }
  for (const invalid of [null, '[]', 'null', '{}', '{',
    ' '.repeat(65536) + JSON.stringify(state),
    JSON.stringify(state).replace('"production_approved":false', '"production_approved":true,"production_approved":false')]) {
    assert.throws(() => restore(invalid, now), /invalid_field/);
  }
});

test('a restored hold must reference a real seat and cannot have a stale or out-of-range cutoff', () => {
  const state = create(4, now);
  merge(state, [report(state), report(state, {seat: 3})], now);
  merge(state, [report(state, {elapsed: 1}), report(state, {seat: 3, elapsed: 2})], now);
  const failures = [
    s => {delete s.rechecks;}, s => {delete s.network;}, s => {s.rechecks = null;},
    s => {s.rechecks[0] = null;}, s => {s.rechecks.reverse();}, s => {s.rechecks[1].seat = 1;},
    s => {s.rechecks[1].seat = 5;}, s => {s.rechecks[0].seat = '1';},
    s => {s.rechecks[0].reason = 'clear';}, s => {s.rechecks[0].name = 'private';},
    s => {s.rechecks[0].after = now - 1;}, s => {s.rechecks[0].after = now + skew + 1;},
    s => {s.rechecks[0].after = '123';}, s => {s.rechecks[0].after = now + 0.25;},
    s => {s.schema = 'autograde.field.v1';},
    s => {s.reports = []; s.rechecks[0].after = now - skew - 1;},
  ];
  for (const edit of failures) {
    const changed = plain(state);
    edit(changed);
    assert.throws(() => restore(JSON.stringify(changed), now), /invalid_field/);
  }
  state.rechecks[1].after = expiry;
  assert.throws(() => restore(JSON.stringify(state), expiry), /invalid_field/);
});

test('v1 migration preserves observations and evidence but requires retests before counting passes', () => {
  const legacy = plain(create(3, now));
  delete legacy.rechecks;
  delete legacy.network;
  legacy.schema = 'autograde.field.v1';
  legacy.observations.turnover = 'blocked';
  legacy.reports = [row(legacy), row(legacy, {seat: 3, checked: now + 1, isolation: 'runtime'})];
  const saved = restore(JSON.stringify(legacy), now);
  assert.equal(saved.schema, 'autograde.field.v2');
  assert.equal(saved.network, null);
  assert.equal(saved.observations.turnover, 'blocked');
  assert.deepEqual(plain(saved.reports), legacy.reports);
  assert.deepEqual(plain(saved.rechecks), [
    {seat: 1, reason: 'legacy', after: now},
    {seat: 3, reason: 'legacy', after: now + 1},
  ]);
  const again = restore(JSON.stringify(saved), now);
  merge(again, legacy.reports.map(r => JSON.stringify(r)), now);
  assert.equal(summary(again, now).passed, 0);
  assert.equal(summary(again, now).recheck, 2);
  assert.equal(remove(again, 1, now), false);
  merge(again, [report(again, {checked: now + 1})], now);
  assert.equal(summary(again, now).passed, 1);
  assert.equal(summary(again, now).recheck, 1);
  assert.equal(summary(again, now).missing, 1);
  legacy.reports[0].name = 'private';
  assert.throws(() => restore(JSON.stringify(legacy), now), /invalid_field/);
});

test('restoring a room revalidates network evidence separately from offline seats', () => {
  const state = create(1, now);
  state.network = {
    schema: 'autograde.station.v1', portal_release: 'R10.34', scope: 'routes',
    checked_at: new Date(now).toISOString().replace('.000Z', 'Z'), ok: true,
    checks: {public_next: 'ok', public_web: 'ok', public_api: 'ok', ide_api: 'ok',
      student_shell: 'ok', student_js: 'ok', student_css: 'ok', student_bootstrap: 'ok', python_frame: 'ok'},
    production_approved: false,
  };
  const saved = restore(JSON.stringify(state, null, 2), now);
  assert.deepEqual(plain(saved.network), state.network);
  assert.equal(summary(saved, now).missing, 1);
  state.network.checks.python_frame = 'frame_policy';
  assert.throws(() => restore(JSON.stringify(state), now));
  state.network.ok = false;
  state.network.checked_at = new Date(expiry).toISOString().replace('.000Z', 'Z');
  assert.throws(() => restore(JSON.stringify(state), expiry));
  state.network = false;
  assert.throws(() => restore(JSON.stringify(state), now));
});

test('120 simultaneous reports, per-seat retests, and a portable saved session', () => {
  const state = create(120, now);
  const batch = Array.from({length: 120}, (_, i) => report(state,
    {seat: i + 1, elapsed: 120000, examples: 'unsupported', isolation: 'skipped'}));
  assert.deepEqual(plain(merge(state, batch.reverse(), now)), counts({added: 120}));
  assert.equal(summary(state, now).failed, 120);
  const saved = restore(JSON.stringify(state, null, 2), now);
  assert.deepEqual(plain(saved), plain(state));
  const fixed = saved.reports.map(r => report(saved, {seat: r.seat, checked: now + 1}));
  assert.deepEqual(plain(merge(saved, [...fixed, ...batch], now)), counts({replaced: 120, older: 120}));
  assert.equal(summary(saved, now).passed, 120);
  assert.equal(summary(saved, now).unseen, 6);
  assert.equal(saved.production_approved, false);
  const ties = saved.reports.map(r => report(saved, {seat: r.seat, checked: now + 1, elapsed: 120000}));
  assert.deepEqual(plain(merge(saved, ties, now)), counts({conflict: 120}));
  const full = JSON.stringify(saved, null, 2) + '\n';
  assert.ok(Buffer.byteLength(full) < 65536);
  const disputed = restore(full, now);
  assert.equal(summary(disputed, now).recheck, 120);
  assert.equal(summary(disputed, now).passed, 0);
});
