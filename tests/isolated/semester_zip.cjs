'use strict';
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {createHash, webcrypto} = require('node:crypto');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const script = readFileSync(path.resolve(__dirname, '../../src/autograde/workshops/semester/zip.js'), 'utf8');
const reader = (extra = {}) => vm.runInNewContext(script + '\nSemesterZip', {
  TextDecoder, TextEncoder, ReadableStream, DecompressionStream, crypto:webcrypto, ...extra,
});
const {read} = reader();
const file = data => new Blob([data]);
const MiB = 1024 * 1024;
const decoder = new TextDecoder('utf-8', {ignoreBOM:true});
const digest = value => 'sha256:' + createHash('sha256').update(value).digest('hex');
const denied = (promise,code = 'archive') => assert.rejects(promise,
  error => error.name === 'Error' && error.message === code);
const manifest = ['manifest.json','{"policy":"latest"}\n'];
const csv = ['grades.csv','\ufeff점수,배점\r\n60,100\r\n'];
const root = [manifest,csv];
const folder = 'students/0001/a-v1';
const program = [folder+'/풀이.py','print("안녕하세요")\n'];
const valid = [...root,['students/0001/',''],[folder+'/',''],program,[folder+'/empty.txt','']];

// Use the official producer's Unix ZIP32 entry shape. No files are extracted.
function fixtures(groups) {
  const src = [
    'import base64,io,json,stat,sys,warnings,zipfile',
    'warnings.simplefilter("ignore",UserWarning)',
    'for entries in json.load(sys.stdin):',
    '    output=io.BytesIO()',
    '    with zipfile.ZipFile(output, "w") as z:',
    '        for name,data in entries:',
    '            info=zipfile.ZipInfo(name)',
    '            info.compress_type=zipfile.ZIP_DEFLATED',
    '            info.create_system=3',
    '            info.external_attr=((stat.S_IFDIR|0o755) if name.endswith("/") else (stat.S_IFREG|0o644)) << 16',
    '            z.writestr(info, data.encode("utf-8"))',
    '    print(base64.b64encode(output.getvalue()).decode())',
  ].join('\n');
  const reply = execFileSync(process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3'),
    ['-ISB','-c',src],{input:JSON.stringify(groups),encoding:'utf8'});
  return reply.trim().split('\n').map(row => Buffer.from(row,'base64'));
}

const [sample] = fixtures([valid]);
const central = sample.readUInt32LE(sample.length-6);
const second = central + 46 + sample.readUInt16LE(central+28);
const secondLocal = sample.readUInt32LE(second+42);
const changed = edit => {
  const raw = Buffer.from(sample);
  edit(raw);
  return raw;
};

test('official shape returns UTF-8 bytes and only digests for the submissions', async () => {
  const progress = [];
  let reads = 0;
  const selected = {size:sample.length, arrayBuffer() { reads++; return file(sample).arrayBuffer(); }};
  const result = await read(selected,new AbortController().signal,(count,total) => progress.push([count,total]));
  assert.equal(reads,1);
  assert.equal(result.archiveDigest,digest(sample));
  assert.equal(decoder.decode(result.csv), csv[1]);
  assert.equal(decoder.decode(result.manifest), manifest[1]);
  assert.deepEqual([...result.directories],['students/0001',folder]);
  assert.deepEqual([...result.files.keys()],[program[0],folder+'/empty.txt']);
  assert.equal(result.files.get(program[0]).sha256, digest(program[1]));
  assert.equal(result.files.get(program[0]).size, Buffer.byteLength(program[1]));
  assert.equal(result.files.get(folder+'/empty.txt').sha256, digest(''));
  assert.deepEqual(Object.keys(result.files.get(program[0])).sort(),['sha256','size']);
  assert.deepEqual(progress,Array.from({length:7},(_,i) => [i,6]));
});

test('unsubmitted class and long legal nested names are preserved', async () => {
  const remote = 'a'.repeat(230);
  const deep = 'students/0001/a-v1/' + (remote+'/').repeat(16) + 'x.py';
  const [empty, nested] = fixtures([[...root,['students/0001/','']],[...root,[deep,'x']]]);
  assert.equal((await read(file(empty))).files.size,0);
  assert.equal((await read(file(nested))).files.get(deep).sha256,digest('x'));
});

test('server-accepted fullwidth punctuation retains the exact original file paths',async () => {
  const names = [folder+'/문서：참고.txt',folder+'/자료＜1＞/함수？.py'];
  const [raw] = fixtures([[...root,...names.map(name => [name,'x'])]]);
  assert.deepEqual([...(await read(file(raw))).files.keys()], names);
});

test('reject missing required files and paths that would collide after extraction',async () => {
  for (const raw of fixtures([[manifest],[csv]])) await denied(read(file(raw)),'missing');
  const names = [
    ['/tmp/a'],['../a'],['a/./b'],['a//b'],['a/..'],['x '],['a\\b'],['a:b'],
    ['a/COM².txt'],['a/aux'],['a/.git/config'],['a/.AUTOGRADE/hidden'],['a/'.repeat(2200)+'a'],
    ['한'.repeat(86)],['file','file'],['grades.csv/'],['grades.csv/a'],['a/b','a'],
    ['a','a/'],['a/b','A/c'],['한/b','한'.normalize('NFD')+'/c'],['aa/sS','aa/ß'],['a／b'],
    ['함수?.py'],['문서:참고.txt'],['a/．．/b'],['Ｃ：test'],['a/ＣＯＮ：x'],['a＼b'],
    ['참고：함수.py','참고﹕함수.py'],
  ];
  // An explicit directory may follow its first descendant.
  const [ok,...cases] = fixtures([['a/b','a/'],...names].map(paths => [...root,...paths.map(name => [name,''])]));
  assert.equal((await read(file(ok))).directories.has('a'),true);
  for (const raw of cases) await denied(read(file(raw)));
});

test('reject malformed layout and inconsistencies before reporting any output', async () => {
  const cases = [
    b => b.writeUInt32LE(0,central),
    b => b.writeUInt32LE(0,second+42),
    b => b.writeUInt32LE(secondLocal+1,second+42),
    b => b.writeUInt16LE(1,b.length-14),
    b => b.writeUInt32LE(1,b.length-10),
    b => b.writeUInt16LE(1,28),
    b => b.writeUInt16LE(1,central+28),
    b => b.writeUInt16LE(0,central+46),
    b => b.writeUInt16LE(0,30),
    b => b.writeUInt32LE(0,14),
    b => b.writeUInt32LE(99,18),
    b => b.writeUInt32LE(99,22),
    b => b.writeUInt32LE(0xa1ff0000,central+38),
    b => b.writeUInt32LE(0x81a40400,central+38),
    b => b.writeUInt16LE(0xffff,central+46),
  ];
  for (const edit of cases) {
    let callbacks = 0;
    await denied(read(file(changed(edit)),undefined,() => callbacks++));
    assert.equal(callbacks,0);
  }
  await denied(read(file(sample.subarray(1))));
  await denied(read(file(Buffer.concat([sample,Buffer.of(0)]))));
});

test('reject unsupported ZIP features, changed CRC and output length mismatches',async () => {
  for (const [offset,value] of [[4,0x014],[6,45],[8,1],[8,8],[10,0],[10,12],[30,5],[34,1]]) {
    await denied(read(file(changed(b => b.writeUInt16LE(value,central+offset)))),'unsupported');
  }
  for (const [offset,value] of [[16,0],[24,1],[24,500]]) {
    await denied(read(file(changed(b => {
      b.writeUInt32LE(value,central+offset);
      b.writeUInt32LE(value,offset-2);
    }))));
  }
  await denied(read(file(changed(b => { b[30+manifest[0].length] ^= 255; }))));
});

test('size and member caps precede loads and inflation, and read errors stay private',async () => {
  let reads = 0;
  await denied(read({size:100*MiB+1,arrayBuffer:()=>reads++}),'limits');
  assert.equal(reads,0);
  await denied(read({size:40,arrayBuffer:async()=>{throw new Error('/private/student');}}));
  await denied(read({size:40,arrayBuffer:async()=>sample}));
  await denied(read(file(changed(b=>b.writeUInt16LE(10001,b.length-12)))),'limits');
  await denied(read(file(changed(b => {
    b.writeUInt32LE(128*MiB,central+24);
    b.writeUInt32LE(128*MiB,22);
  }))),'limits');
  await denied(reader({DecompressionStream:undefined}).read(file(sample)),'unsupported');
  await denied(reader({crypto:undefined}).read(file(sample)),'unsupported');
});

test('abort before the read, between members or at the final callback never returns a partial result',async () => {
  const stop = new AbortController();
  stop.abort();
  await denied(read(file(sample),stop.signal),'cancelled');
  for (const n of [0,2,6]) {
    const controller = new AbortController();
    const seen = [];
    await denied(read(file(sample),controller.signal,index=>{
      seen.push(index);
      if (n === index) controller.abort();
    }),'cancelled');
    assert.equal(seen.at(-1),n);
  }
});
