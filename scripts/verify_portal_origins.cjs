#!/usr/bin/env node
'use strict';

// Verify the four npm SLSA statements for one reviewed portal build.
// Use the sigstore package bundled with a trusted npm installation. No package
// is installed or loaded from the evidence directory. TUF obtains public
// trust metadata from its default mirror using an empty private cache.
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { parseArgs } = require('node:util');

const SLSA = 'https://slsa.dev/provenance/v1';
const NEXT = {
  repository: 'https://github.com/vercel/next.js',
  version: '16.4.6',
  commit: '54b876b6b161b0ecda19562eb264bec637e60d6d',
  file: '.github/workflows/build_and_deploy.yml',
};
const VIPS = {
  repository: 'https://github.com/lovell/sharp-libvips',
  version: '1.3.4',
  commit: 'ebb95f8add54eee8bed840e3fb587e4cbec857d7',
  file: '.github/workflows/ci.yml',
};

// The verifier can run on a machine with a different CPU from the target.
// Select the two native packages together and never infer a target from input.
const NATIVE = {
  mac: {
    swc: {
      name: '@next/swc-darwin-arm64',
      sha256: '6d252442d1c16a01bcdbd59af4c9eef097b90c53023c4bcf60d9796e5c16e369',
      integrity: 'sha512-kJ4VVZkley17xKaJx72QN2IBqjrj7zenCQZaUF0l9ShS/1Mt2kW4+Z5KGG6vgr3L/J562xTOizVyM1iA/u5nlg==',
    },
    vips: {
      name: '@img/sharp-libvips-darwin-arm64',
      sha256: '5e550624158068056c81d049483f7ac23c63323c2624fa7fb0ce67b3fe50f1f9',
      integrity: 'sha512-5R89nBYiRdUlSWJxPhO+GVtaXzXSxKnRu/xqMn3KTA3L9EB9Oy/P+Nn2f2vlhPuUdy/Zusb2DarbyTpGCfEDuw==',
    },
  },
  'linux-x64': {
    swc: {
      name: '@next/swc-linux-x64-gnu',
      sha256: 'b2976d207666193c44f0ed544d2b75d1d8b498d6d0f620dbb32f8a68f439a974',
      integrity: 'sha512-oOpbNa8XOW1qCGd9VvzC4fbkkRxEls7/WI6tz+YHC0xRA7KpV1U7DrAnCPjzVyOk/karzWEepCOcTIDmwK8FwQ==',
    },
    vips: {
      name: '@img/sharp-libvips-linux-x64',
      sha256: 'ed879c4d27973dacada349c8a5645d31a56040bb735fd0997ef225d30f78f56b',
      integrity: 'sha512-GJ//SSXbnwSDes02umB3nDJLFcQzw8a18V8fyhqr6tV515tOEMdImjjxj1AoafMRz56F3PHgftnj1QEKSU1zkw==',
    },
  },
  'linux-arm64': {
    swc: {
      name: '@next/swc-linux-arm64-gnu',
      sha256: '465e9177b46ea14a11620548313247cf52362674dfd895a88083ea89c2bf5333',
      integrity: 'sha512-9nI6O8vvczH2D9ZNdMGqb/3NuT15T9ksOZnAmx9/gjF2cOi74+xxyf1Hk96uIMfm14c9y6wHeBq6SH8g6udvcA==',
    },
    vips: {
      name: '@img/sharp-libvips-linux-arm64',
      sha256: 'e8536a6a822999c70f0603a74fd5332ca658349e12c6b07d3844a7fc905b0763',
      integrity: 'sha512-Y3dgX/6lE2QhQb+Gxy0WZxfg9MEm/JBjamZpS2IklP7xIQoKN4hzAm7KcMVGtaVDt3neE9OKBC7vAfonA/Lr1A==',
    },
  },
};

function options(args) {
  const { values, positionals } = parseArgs({
    args, allowPositionals: true, options: {
      platform: { type: 'string', multiple: true },
      'self-test': { type: 'boolean', multiple: true },
    },
  });
  assert.equal(positionals.length, 3);
  assert(!values.platform || values.platform.length === 1);
  assert(!values['self-test'] || values['self-test'].length === 1);
  const platform = values.platform?.[0] ?? 'mac';
  assert(Object.hasOwn(NATIVE, platform));
  const native = NATIVE[platform];
  const pins = [
    {
      ...NEXT, key: 'env', name: '@next/env',
      sha256: 'e7b10477ede6bee9a86578d80705a46e2691e3585a7df5a57d68fe228c73d8a6',
      integrity: 'sha512-SunBjJ6t+oBtecS3dTjdVuMhUogP5wD/vrGL5EVuQYM1iS4O5ilL51HkiJ3sPjMzRHiCChvr4dbaSJbR7F3lxA==',
    },
    { ...NEXT, key: 'swc', ...native.swc },
    {
      ...NEXT, key: 'next', name: 'next',
      sha256: '5ade78e1c5694e06f63eadf7de3b49d483d4fd6ff6dd5da86f46ee3be9cc3bbe',
      integrity: 'sha512-QZJiYhaZLJMo2KpkQGQIwvmd79WVsAWeYIU554a8d7zArS3si/IRy3lBNV/rtYhE70oLwdLYhPAXLPx8HwcwtA==',
    },
    { ...VIPS, key: 'vips', ...native.vips },
  ];
  return { pins, selfTest: Boolean(values['self-test']), paths: positionals.map(item => path.resolve(item)) };
}

function readBundle(directory, pin) {
  const file = path.join(directory, pin.key + '.att');
  const stat = fs.lstatSync(file);
  assert(stat.isFile() && stat.nlink === 1 && stat.size > 0 && stat.size <= 128 * 1024);
  const data = fs.readFileSync(file);
  assert.equal(createHash('sha256').update(data).digest('hex'), pin.sha256);
  const items = JSON.parse(data).attestations.filter(item => item.predicateType === SLSA);
  assert.equal(items.length, 1);
  return items[0].bundle;
}

// The signatures authenticate a statement. Independently require its subject
// to be the exact package archive and its source to be the reviewed commit.
function checkStatement(bundle, pin) {
  const envelope = bundle.dsseEnvelope;
  assert.equal(envelope.payloadType, 'application/vnd.in-toto+json');
  const statement = JSON.parse(Buffer.from(envelope.payload, 'base64'));
  assert.equal(statement._type, 'https://in-toto.io/Statement/v1');
  assert.equal(statement.predicateType, SLSA);
  assert.deepEqual(statement.subject, [{
    name: 'pkg:npm/' + pin.name.replace(/^@/, '%40') + '@' + pin.version,
    digest: { sha512: Buffer.from(pin.integrity.slice(7), 'base64').toString('hex') },
  }]);
  const build = statement.predicate.buildDefinition;
  const ref = 'refs/tags/v' + pin.version;
  assert.equal(build.buildType, 'https://slsa-framework.github.io/github-actions-buildtypes/workflow/v1');
  assert.deepEqual(build.externalParameters.workflow, { ref, repository: pin.repository, path: pin.file });
  assert.deepEqual(build.resolvedDependencies, [{
    uri: 'git+' + pin.repository + '@' + ref, digest: { gitCommit: pin.commit },
  }]);
}

async function negativeTests(verifier, other, bundle, pin) {
  const changed = structuredClone(bundle);
  changed.dsseEnvelope.signatures[0].sig = 'ZmFrZQ==';
  await assert.rejects(async () => verifier.verify(changed));
  await assert.rejects(async () => other.verify(bundle));
  assert.throws(() => checkStatement(bundle, { ...pin, commit: '0'.repeat(40) }));
  assert.throws(() => checkStatement(bundle, { ...pin, integrity: 'sha512-AA==' }));
  assert.throws(() => checkStatement(bundle, { ...pin, name: pin.name + '-other' }));
}

let stage = 'arguments';
async function main() {
  const { pins, selfTest, paths: [library, cache, tuf] } = options(process.argv.slice(2));
  stage = 'npm sigstore';
  const manifest = JSON.parse(fs.readFileSync(path.join(library, 'package.json')));
  assert.equal(manifest.name, 'sigstore');
  assert.match(manifest.version, /^4\./);
  const { createVerifier } = require(library);
  stage = 'attestation cache';
  assert(fs.lstatSync(cache).isDirectory());
  const bundles = pins.map(pin => readBundle(cache, pin));
  stage = 'fresh TUF cache';
  if (!fs.existsSync(tuf)) fs.mkdirSync(tuf, { mode: 0o700 });
  assert(fs.lstatSync(tuf).isDirectory() && fs.readdirSync(tuf).length === 0);
  stage = 'trust metadata';
  const workflows = pins.map(pin => pin.repository + '/' + pin.file + '@refs/tags/v' + pin.version);
  const verifiers = new Map();
  for (const workflow of new Set(workflows)) {
    verifiers.set(workflow, await createVerifier({
      certificateIdentityURI: workflow,
      certificateIssuer: 'https://token.actions.githubusercontent.com',
      ctLogThreshold: 1, tlogThreshold: 1, tufCachePath: tuf,
      retry: 1, timeout: 15_000,
    }));
  }
  const verified = [];
  for (const [i, pin] of pins.entries()) {
    stage = pin.key;
    const bundle = bundles[i], workflow = workflows[i], verifier = verifiers.get(workflow);
    await verifier.verify(bundle);
    checkStatement(bundle, pin);
    if (selfTest) {
      const other = verifiers.get(workflows.find(candidate => candidate !== workflow));
      await negativeTests(verifier, other, bundle, pin);
    }
    verified.push({ key: pin.key, attestation_sha256: pin.sha256, commit: pin.commit, workflow });
  }
  process.stdout.write(JSON.stringify({ schema: 'autograde.portal-origins.v1', verified }) + '\n');
}

if (require.main === module) main().catch(() => {
  // Suppress registry details, certificate contents, absolute paths and names.
  console.error(stage === 'arguments'
    ? 'Usage: node verify_portal_origins.cjs <npm-sigstore> <attestation-cache> <fresh-tuf-directory> [--platform mac|linux-x64|linux-arm64] [--self-test]'
    : 'Portal origin verification failed (' + stage + ').');
  process.exitCode = 1;
});

module.exports = { options, checkStatement };
