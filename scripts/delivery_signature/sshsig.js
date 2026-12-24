// Detached OpenSSH signature profile for the offline delivery manifest.
// See openssh-portable/PROTOCOL.sshsig. The trusted fingerprint and namespace
// must come from the caller, never from the file under review.
async function verifyDeliverySignature(armor, manifestBytes, expectedFingerprint, namespace) {
  function fail(code = 'signature') {
    throw Object.assign(new Error(code), {code});
  }
  const subtle = globalThis.crypto?.subtle;
  if (!subtle || typeof subtle.digest !== 'function' || typeof subtle.importKey !== 'function' ||
      typeof subtle.verify !== 'function' || typeof atob !== 'function' || typeof btoa !== 'function') {
    fail('unsupported');
  }
  if (typeof expectedFingerprint !== 'string' || !/^SHA256:[A-Za-z0-9+/]{43}$/.test(expectedFingerprint)) {
    fail('fingerprint');
  }
  if (typeof namespace !== 'string' || !/^[\x21-\x7e]{1,256}$/.test(namespace)) fail('namespace');
  if (!(manifestBytes instanceof Uint8Array) || typeof armor !== 'string' || armor.length > 4096) fail();

  // Keep binary strings byte-exact. Decoding labels as text could drop a BOM.
  const binary = bytes => String.fromCharCode(...bytes);
  const lines = armor.replace(/\r\n/g, '\n').split('\n');
  if (lines.at(-1) === '') lines.pop();
  if (lines.shift() !== '-----BEGIN SSH SIGNATURE-----' ||
      lines.pop() !== '-----END SSH SIGNATURE-----' ||
      !lines.length || lines.some(line => !line)) fail();
  const body = lines.join('');
  if (!/^[A-Za-z0-9+/]+={0,2}$/.test(body) || body.length % 4) fail();
  const decoded = atob(body);
  if (btoa(decoded) !== body) fail();
  const blob = Uint8Array.from(decoded, c => c.charCodeAt(0));

  function reader(bytes) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    let offset = 0;
    function take(size) {
      if (size > bytes.length - offset) fail();
      offset += size;
      return bytes.subarray(offset - size, offset);
    }
    function u32() {
      take(4);
      return view.getUint32(offset - 4, false);
    }
    return {
      take, u32, field: () => take(u32()), position: () => offset,
      end() { if (offset !== bytes.length) fail(); },
    };
  }
  function ed25519(bytes, size) {
    const part = reader(bytes);
    if (binary(part.field()) !== 'ssh-ed25519') fail();
    const raw = part.field();
    if (raw.length !== size) fail();
    part.end();
    return raw;
  }

  const input = reader(blob);
  const magic = input.take(6);
  if (binary(magic) !== 'SSHSIG' || input.u32() !== 1) fail();
  const keyBlob = input.field();
  const key = ed25519(keyBlob, 32);
  const start = input.position();
  if (binary(input.field()) !== namespace) fail('namespace');
  if (input.field().length || binary(input.field()) !== 'sha512') fail();
  const fields = blob.subarray(start, input.position());
  const signature = ed25519(input.field(), 64);
  input.end();

  try {
    // OpenSSH fingerprints hash the entire RFC 4253 public-key blob. The
    // detached signature covers a different frame with the message digest.
    const [identity, hash] = await Promise.all([
      subtle.digest('SHA-256', keyBlob), subtle.digest('SHA-512', manifestBytes),
    ]);
    const fingerprint = 'SHA256:' + btoa(binary(new Uint8Array(identity))).replace(/=+$/, '');
    if (fingerprint !== expectedFingerprint) fail('fingerprint');
    const signed = new Uint8Array(magic.length + fields.length + 4 + hash.byteLength);
    signed.set(magic);
    signed.set(fields, magic.length);
    new DataView(signed.buffer).setUint32(magic.length + fields.length, hash.byteLength, false);
    signed.set(new Uint8Array(hash), magic.length + fields.length + 4);
    const publicKey = await subtle.importKey('raw', key, 'Ed25519', false, ['verify']);
    if (!await subtle.verify('Ed25519', publicKey, signature, signed)) fail();
    return true;
  } catch (error) {
    if (error?.code === 'fingerprint') throw error;
    fail(error?.name === 'NotSupportedError' ? 'unsupported' : 'signature');
  }
}
