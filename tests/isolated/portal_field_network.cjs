'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function source(name) {
  return fs.readFileSync(path.join(__dirname, '../../scripts/portal_field', name + '.js'), 'utf8');
}
const {FieldNetwork, FieldModel} = vm.runInNewContext(
  source('network') + '\n' + source('model') + '\n({FieldNetwork, FieldModel})',
  {crypto: webcrypto}, {timeout: 1000});
const {parse, restore, compare, status} = FieldNetwork;
const now = Date.UTC(2026, 11, 16, 10);
const room = {created: now};
const iso = '2026-12-16T10:00:00Z';
const routes = ['public_next', 'public_web', 'public_api', 'ide_api', 'student_shell',
  'student_js', 'student_css', 'student_bootstrap', 'python_frame'];
function report(scope = 'browser', overrides = {}, checked_at = iso) {
  const checks = Object.fromEntries(routes.map(k => [k, 'ok']));
  if (scope === 'browser') checks.python_browser = 'ok';
  Object.assign(checks, overrides);
  return {schema: 'autograde.station.v1', portal_release: 'R10.34', checked_at, scope,
    ok: Object.values(checks).every(code => code === 'ok'), checks, production_approved: false};
}
const read = row => parse(JSON.stringify(row, null, 2) + '\r\n', room, now);
const invalid = {message: 'invalid'};
const clock = {message: 'clock'};

test('distinguishes a route check, an executed browser and a certificate warning', () => {
  assert.equal(status(null), 'missing');
  assert.equal(status(read(report('routes'))), 'routes');
  assert.equal(status(read(report())), 'passed');
  for (const scope of ['routes', 'browser']) {
    const warning = report(scope, {certificate: 'certificate_warning'}, '2026-12-16T10:00:00.004122Z');
    assert.equal(status(read(warning)), 'warning');
    assert.deepEqual(JSON.parse(JSON.stringify(read(warning))), warning);
    assert.equal(status(read(report(scope, {certificate: 'tls_error'}))), 'failed');
  }
  assert.equal(status(read(report('browser', {certificate: 'certificate_warning',
    python_browser: 'missing_playwright'}))), 'failed');
});

test('API failures still allow the browser check, portal failures prevent it', () => {
  for (const field of ['public_api', 'ide_api']) {
    const checks = {[field]: 'tls_expired'};
    assert.equal(status(read(report('browser', checks))), 'failed');
    assert.throws(() => read(report('browser', {...checks, python_browser: 'not_checked'})), invalid);
  }
  for (const [k, v] of Object.entries({
    public_next: 'dns_error', public_web: 'connection_refused', student_js: 'stale_bundle',
    student_css: 'missing_asset', student_bootstrap: 'cookie_policy', python_frame: 'frame_digest',
  })) {
    assert.equal(status(read(report('browser', {[k]: v, python_browser: 'not_checked'}))), 'failed');
    assert.throws(() => read(report('browser', {[k]: v})), invalid);
  }
  const unavailable = report('browser', {student_shell: 'unsafe_asset', student_js: 'not_checked',
    student_css: 'not_checked', python_browser: 'not_checked'});
  assert.equal(status(read(unavailable)), 'failed');
  for (const code of ['wrong_lab', 'unexpected_network', 'python_cleanup', 'invalid_response']) {
    assert.equal(status(read(report('browser', {python_browser: code}))), 'failed');
  }
});

test('accepts only the anonymous station schema and meaningful check codes', () => {
  const row = report();
  const {student_js, ...incomplete} = row.checks;
  const bad = [
    null, 1, true, [], {}, {...row, scope: 'routes'}, {...report('routes'), scope: 'browser'},
    {...row, schema: 'autograde.station.v2'}, {...row, scope: 'demo'}, {...row, portal_release: 'R10.39'},
    {...row, production_approved: true}, {...row, production_approved: 0}, {...row, ok: 1}, {...row, ok: false},
    {...report('routes', {public_api: 'timeout'}), ok: true},
    {...row, student: 'anonymous'}, {...row, name: 'private'}, {...row, checks: incomplete},
    ...[{certificate: 'ok'}, {certificate: 'certificate_warning', public_api: 'dns_error'},
      {portal: 'ok'}, {student_shell: 'https://example.org'}, {student_js: 'frame_policy'},
      {student_css: 'python_start'}, {python_frame: 'cookie_policy'}, {public_api: 'missing_asset'},
      {python_browser: 'tls_expired'}, {python_browser: false}, {public_next: null},
    ].map(checks => report('browser', checks)),
  ];
  for (const item of bad) {
    assert.throws(() => read(item), invalid);
    assert.throws(() => restore(item, room, now), invalid);
  }
  const raw = JSON.stringify(row);
  for (const text of [null, {}, '', 'bad', ' '.repeat(4096) + raw, '['.repeat(2020) + ']'.repeat(2020),
    raw.replace('"ok":true', '"ok":false, "ok":true'),
    raw.replace('"student_css":"ok"', '"student_css":"stale_bundle", "student_css":"ok"'),
    raw.replace('"checks"', '"__proto__":null,"checks"'), raw.replace('"browser"', '"brow ser"')]) {
    assert.throws(() => parse(text, room, now), invalid);
  }
});

test('rejects normalized dates and non-UTC or malformed producer timestamps', () => {
  for (const value of [now, null, [], {}, '2026-12-16', '2026-12-16T10:00:00+00:00',
    '2026-12-16T10:00:00.0000001Z', '2026-12-16T10:00:00.1Z', '2026-12-16T10:00:00.Z',
    '2026-12-16T10:00:60Z', '2026-02-29T10:00:00Z', '2026-12-15T24:00:00Z', '0000-01-01T00:00:00Z']) {
    assert.throws(() => read(report('browser', {}, value)), invalid);
  }
  for (const time of [0, -1, NaN, Number.MAX_SAFE_INTEGER, '1', null]) {
    assert.throws(() => restore(report(), room, time), invalid);
    assert.throws(() => restore(report(), {created: time}, now), invalid);
  }
});

test('preserves microsecond precision at both clock margins and room expiry', () => {
  const at = stamp => report('browser', {}, '2026-12-16T' + stamp + 'Z');
  assert.equal(status(read(at('09:58:00'))), 'passed');
  assert.equal(status(read(at('10:02:00'))), 'passed');
  assert.throws(() => read(at('09:57:59.999999')), clock);
  assert.throws(() => read(at('10:02:00.000001')), clock);
  const later = now + 9 * 3600000;
  assert.equal(status(restore(at('17:59:59.999999'), room, later)), 'passed');
  assert.throws(() => restore(at('18:00:00'), room, later), clock);
  assert.throws(() => restore(at('18:00:00.000001'), room, later), clock);
});

test('order ignores key order and never uses ties to drop contrary evidence', () => {
  const first = read(report('routes'));
  const reordered = report('routes');
  reordered.checks = Object.fromEntries(Object.entries(first.checks).reverse());
  assert.equal(compare(first, null), 'new');
  assert.equal(compare(read(reordered), first), 'same');
  assert.equal(compare(read(report('routes', {}, '2026-12-16T10:00:00.000000Z')), first), 'same');
  assert.equal(compare(read(report('routes', {certificate: 'certificate_warning'})), first), 'conflict');
  assert.equal(compare(read(report()), first), 'conflict');
  const later = read(report('routes', {public_next: 'timeout'}, '2026-12-16T10:00:00.000001Z'));
  assert.equal(compare(later, first), 'new');
  assert.equal(compare(first, later), 'older');
  const marker = {schema: 'autograde.station-conflict.v1', checked_at: iso};
  assert.throws(() => read(marker), invalid);
  assert.throws(() => restore({...marker, checks: {}}, room, now), invalid);
  assert.throws(() => restore({...marker, checked_at: '2026-12-16T09:57:59Z'}, room, now), clock);
  assert.equal(status(restore(marker, room, now)), 'conflict');
  assert.equal(compare(first, marker), 'conflict');
  assert.equal(compare(later, marker), 'new');
  assert.equal(compare(first, {...marker, checked_at: later.checked_at}), 'older');
});

test('network evidence round trips independently of seat or manual completion', () => {
  const state = FieldModel.create(120, now);
  for (const value of [report('routes'), report(), {schema: 'autograde.station-conflict.v1', checked_at: iso}]) {
    state.network = value;
    const copy = FieldModel.restore(JSON.stringify(state, null, 2), now);
    assert.equal(status(copy.network), status(value));
    const counts = FieldModel.summary(copy, now);
    assert.equal(counts.missing, 120);
    assert.equal(counts.unseen, 6);
    assert.throws(() => FieldModel.restore(JSON.stringify({...state, network: {...value, url: 'private'}}), now), invalid);
  }
});
