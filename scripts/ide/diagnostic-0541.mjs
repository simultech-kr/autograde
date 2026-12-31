// Reproduce the individual checker already shipped in both 0.5.41 kits.
// Never include current diagnostics under the archived release's identity.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

export function checker0541(current) {
  const original = Buffer.from(current.toString('utf8').replaceAll(", '0.5.42'", '')
    .replace('These builds use the four reviewed', 'Both 0.5.40 and 0.5.41 use the four reviewed'));
  if (createHash('sha256').update(original).digest('hex') !==
      '18e59bbe458f42ed1432db794d43d75bb1e24e622c72c5abebe04518588d7846') {
    throw new Error('Unrecognized classroom diagnostic for the 0.5.41 kit');
  }
  return original;
}

if (import.meta.main) process.stdout.write(checker0541(readFileSync(new URL('./check-ubuntu-classroom.mjs', import.meta.url))));
