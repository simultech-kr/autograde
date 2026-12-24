// Run with node --test tests/js/delivery-sshsig.test.cjs. No network, agent,
// user keys, installed web app, or third-party JavaScript packages are used.
'use strict';
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {webcrypto} = require('node:crypto');
const {mkdtempSync, readFileSync, rmSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {before, test} = require('node:test');
const vm = require('node:vm');

const source = join(__dirname, '../../scripts/delivery_signature/sshsig.js');
const script = new vm.Script(readFileSync(source, 'utf8'), {filename: source});
function load(crypto) {
  const context = vm.createContext({crypto, atob, btoa, Uint8Array});
  script.runInContext(context, {timeout: 1000});
  return context.verifyDeliverySignature;
}
const verify = load(webcrypto);
const namespace = 'autograde-evaluation@test.invalid';
const message = Buffer.from('{"title":"수업 시연","trial":true}\n');
let signed, differentNamespace, otherHash, fingerprint, otherFingerprint;

before(() => {
  const temp = mkdtempSync(join(tmpdir(), 'autograde-sshsig-'));
  const run = (args, input) => execFileSync('/usr/bin/ssh-keygen', args, {
    cwd: temp, input, timeout: 10000, encoding: 'utf8',
    env: {HOME: temp, PATH: '/usr/bin:/bin', LC_ALL: 'C', SSH_ASKPASS_REQUIRE: 'never'},
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  try {
    function generate(name) {
      run(['-q', '-t', 'ed25519', '-N', '', '-C', 'temporary test only', '-f', name]);
      return run(['-lf', name + '.pub', '-E', 'sha256']).trim().split(/\s+/)[1];
    }
    fingerprint = generate('signer');
    otherFingerprint = generate('other');
    function sign(name, hash = 'sha512') {
      return run(['-Y', 'sign', '-f', 'signer', '-n', name, '-O', 'hashalg=' + hash, '-'], message);
    }
    signed = sign(namespace);
    differentNamespace = sign('another-purpose');
    otherHash = sign(namespace, 'sha256');
  } finally {
    rmSync(temp, {recursive: true});
  }
});

function reject(code, armor = signed, manifest = message, key = fingerprint, purpose = namespace) {
  return assert.rejects(verify(armor, manifest, key, purpose), error => error.code === code);
}
function blob() {
  return Buffer.from(signed.trim().split('\n').slice(1, -1).join(''), 'base64');
}
function encode(raw) {
  return ['-----BEGIN SSH SIGNATURE-----', raw.toString('base64'), '-----END SSH SIGNATURE-----', ''].join('\n');
}
function field(raw, offset) {
  return offset + 4 + raw.readUInt32BE(offset);
}
function framed(raw) {
  const size = Buffer.alloc(4);
  size.writeUInt32BE(raw.length);
  return Buffer.concat([size, raw]);
}

test('browser script verifies real Ed25519 OpenSSH armor and SSH fingerprint', async () => {
  for (const armor of [signed, signed.trimEnd(), signed.replaceAll('\n', '\r\n'), encode(blob())]) {
    assert.equal(await verify(armor, message, fingerprint, namespace), true);
  }
});

test('pin and purpose are checked independently of signature validity', async () => {
  for (const pin of [otherFingerprint, null, '', fingerprint + '=', fingerprint + '\n', fingerprint.slice(7)]) {
    await reject('fingerprint', signed, message, pin);
  }
  await reject('namespace', differentNamespace);
  for (const purpose of ['another-purpose', '', null, namespace + '\0', 'x'.repeat(257)]) {
    await reject('namespace', signed, message, fingerprint, purpose);
  }
  await reject('signature', otherHash);
});

test('signature is over exact bytes, including newlines and non-ASCII text', async () => {
  await reject('signature', signed, message.subarray(0, -1));
  await reject('signature', signed, Buffer.from(message.toString().replace('시연', '자료')));
  await reject('signature', signed, message.toString());
  const tampered = blob();
  tampered[tampered.length - 1] ^= 1;
  await reject('signature', encode(tampered));
});

test('no extra envelopes, trailing content, illegal base64, or oversized input', async () => {
  for (const raw of ['', null, {}, signed + '\n', ' ' + signed, signed + signed, signed + 'file',
    signed.replace('\n', '\n\n'), signed.replace('U1NI', 'U1#I'), signed.replace('\n', '\r'),
    signed.replace('\n', '\n' + 'A'.repeat(4096)), signed.replace('END SSH', 'OTHER SSH')]) {
    await reject('signature', raw);
  }
});

test('exact SSH field framing, version and signature types', async () => {
  const raw = blob();
  const purpose = field(raw, 10);
  const reserved = field(raw, purpose);
  const algorithm = field(raw, reserved);
  const signature = field(raw, algorithm);
  for (const at of [0, 9, 10, 14, 18, field(raw, 14), algorithm + 4, signature,
                     signature + 4, signature + 8, field(raw, signature + 4)]) {
    const corrupt = Buffer.from(raw);
    corrupt[at] ^= 1;
    await reject('signature', encode(corrupt));
  }
  const padding = Buffer.from([0]);
  for (const start of [10, reserved, signature]) {
    const end = field(raw, start);
    const overfull = framed(Buffer.concat([raw.subarray(start + 4, end), padding]));
    await reject('signature', encode(Buffer.concat([raw.subarray(0, start), overfull, raw.subarray(end)])));
  }
  await reject('signature', encode(Buffer.concat([raw, padding])));
  for (let n = 0; n < raw.length; n++) {
    await reject('signature', encode(raw.subarray(0, n)));
  }
});

test('unsupported browsers fail closed with distinct errors', async () => {
  for (const crypto of [undefined, {}, {subtle: {
    digest: webcrypto.subtle.digest.bind(webcrypto.subtle),
    async importKey() { throw new DOMException('Unavailable', 'NotSupportedError'); },
    async verify() { throw new Error('unexpected call'); },
  }}]) {
    await assert.rejects(load(crypto)(signed, message, fingerprint, namespace),
      error => error.code === 'unsupported');
  }
});
