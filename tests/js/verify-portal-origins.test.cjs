// Offline checks of the target selection and signed statement requirements.
// Exercise real signatures separately with verify_portal_origins.cjs --self-test.
'use strict';

const assert = require('node:assert/strict');
const { test } = require('node:test');
const { options, checkStatement } = require('../../scripts/verify_portal_origins.cjs');
const packages = require('../../web/package-lock.json').packages;
const mac = require('../../scripts/portal_origins.lock.json');
const paths = ['library', 'evidence', 'trust'];
const targets = {
  mac: ['@next/swc-darwin-arm64', '@img/sharp-libvips-darwin-arm64'],
  'linux-x64': ['@next/swc-linux-x64-gnu', '@img/sharp-libvips-linux-x64'],
  'linux-arm64': ['@next/swc-linux-arm64-gnu', '@img/sharp-libvips-linux-arm64'],
};

test('default target still selects the four original Mac attestations', () => {
  const original = options(paths);
  assert.deepEqual(original, options([...paths, '--platform', 'mac']));
  assert.equal(original.selfTest, false);
  for (const pin of original.pins) assert.equal(pin.sha256, mac[pin.key + '.att'].sha256);
});

test('each platform is paired with the two correct native npm archives', () => {
  const unique = new Set();
  for (const [name, [swc, vips]] of Object.entries(targets)) {
    const { pins, selfTest } = options(['--platform', name, ...paths, '--self-test']);
    assert.equal(selfTest, true);
    assert.deepEqual(pins.map(p => p.key), ['env', 'swc', 'next', 'vips']);
    assert.deepEqual(pins.map(p => p.name), ['@next/env', swc, 'next', vips]);
    for (const pin of pins) {
      const pkg = packages['node_modules/' + pin.name];
      assert.equal(pin.version, pkg.version);
      assert.equal(pin.integrity, pkg.integrity);
      assert.match(pin.sha256, /^[0-9a-f]{64}$/);
      unique.add(pin.sha256);
    }
  }
  assert.equal(unique.size, 8);
});

test('reject unknown, incomplete and ambiguous options before touching evidence', () => {
  for (const invalid of [
    ['--platform'], ['--platform', ''], ['--platform', 'x64'], ['--platform', 'constructor'],
    ['--platform', '__proto__'], ['--platform=linux-arm64', '--platform=linux-x64'],
    ['--self-test', '--self-test'], ['--skip-verification'], ['spare-path'],
  ]) assert.throws(() => options([...paths, ...invalid]));
});

function example(pin) {
  const ref = 'refs/tags/v' + pin.version;
  const statement = {
    _type: 'https://in-toto.io/Statement/v1',
    predicateType: 'https://slsa.dev/provenance/v1',
    subject: [{
      name: 'pkg:npm/' + encodeURIComponent(pin.name).replace('%2F', '/') + '@' + pin.version,
      digest: { sha512: Buffer.from(pin.integrity.split('-')[1], 'base64').toString('hex') },
    }],
    predicate: {
      buildDefinition: {
        buildType: 'https://slsa-framework.github.io/github-actions-buildtypes/workflow/v1',
        externalParameters: { workflow: { repository: pin.repository, path: pin.file, ref } },
        resolvedDependencies: [{ uri: 'git+' + pin.repository + '@' + ref, digest: { gitCommit: pin.commit } }],
      },
    },
  };
  return { dsseEnvelope: {
    payloadType: 'application/vnd.in-toto+json',
    payload: Buffer.from(JSON.stringify(statement)).toString('base64'),
  } };
}

test('shared repository, commit and workflow cannot authorize a different CPU or archive', () => {
  const sets = Object.keys(targets).map(key => options([...paths, '--platform', key]).pins);
  for (const pins of sets) {
    for (const index of [1, 3]) {
      const pin = pins[index];
      const bundle = example(pin);
      assert.doesNotThrow(() => checkStatement(bundle, pin));
      for (const other of sets) {
        if (other === pins) continue;
        assert.throws(() => checkStatement(bundle, other[index]));
        assert.throws(() => checkStatement(bundle, { ...pin, name: other[index].name }));
        assert.throws(() => checkStatement(bundle, { ...pin, integrity: other[index].integrity }));
      }
    }
  }
});
