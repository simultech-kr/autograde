import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import test, {type TestContext} from "node:test";
import {crc32, deflateRawSync} from "node:zlib";
import {decodePracticePackage} from "../src/features/student/practicePackage.ts";

const lesson = {
  id:"assigned", topic:"수업 과제", title:"대여료 계산", task:'<b>30분</b> · ,\"worker\":',
  starter:'print("한글 < 1")\n# </script>', cases:[{name:"예제 1",input:"31\n",output:"500\n"}],
};
const runtime = {worker:"/* inert */", assets:{"example": "a"}, version:"3.12.7", pyodide:"0.27.7"};
const notices = [{title:"예시",url:"https://example.test",text:"text"}];
const filename = Buffer.from("Autograde-Python-Lab.html");
const prefix = Buffer.alloc(14991, 32);
const suffix = Buffer.alloc(18241304, 32);
suffix.write("," + JSON.stringify({...runtime,bridge:"not returned",notices}).slice(1) + "</script>");
const portalPrefix = Buffer.from(prefix);
portalPrefix.write("portal CSP");
const portalSuffix = Buffer.concat([suffix, Buffer.alloc(499, 32)]);
const fullNotices = Array.from({length:14}, (_, i) => ({...notices[0],title:"고지 " + (i + 1)}));
const fullSuffix = Buffer.alloc(18265524, 32);
fullSuffix.write("," + JSON.stringify({...runtime,bridge:"not returned",notices:fullNotices}).slice(1) + "</script>");
const independentPrefix = Buffer.from(prefix);
independentPrefix.write("per-case CSP");
const independentSuffix = Buffer.concat([fullSuffix, Buffer.alloc(405, 32)]);
const guardedPrefix = Buffer.from(prefix);
guardedPrefix.write("draft guard CSP");
const guardedSuffix = Buffer.concat([fullSuffix, Buffer.alloc(2142, 32)]);
const savePrefix = Buffer.from(prefix);
savePrefix.write("verified save CSP");
const saveSuffix = Buffer.concat([fullSuffix, Buffer.alloc(5825, 32)]);
const pendingPrefix = Buffer.concat([savePrefix, Buffer.alloc(78, 32)]);
pendingPrefix.write("pending editor CSP");
const pendingSuffix = Buffer.concat([saveSuffix, Buffer.alloc(91, 32)]);
const serialized = (lessons: unknown[]) => JSON.stringify(lessons).replaceAll("<","\\u003c");

// Stand-ins for the two reviewed ranges. Accept a fixture pin only if its
// actual digest matches, so a one-byte mutation still fails the integrity test.
// The installed Chrome test exercises the real public worker and WASM assets.
function fixturePins(t: TestContext) {
  const hash = (bytes: Uint8Array) => createHash("sha256").update(bytes).digest("hex");
  const pins = new Map([
    [hash(pendingPrefix),"2120c5841c059b99b9f44842255cd754aa10b21fe6b8c79849ffe6e32fdfde31"],
    [hash(pendingSuffix),"a6df4515bec72f5d068e53e563c3a3285bd41d35f125a13eadcf5281f6ca07c9"],
    [hash(savePrefix),"c83eb1926e7887af59d4055353d372b5a3539aa384717a91b9e4daa81973aa4e"],
    [hash(saveSuffix),"8cc400b43b165507be52561e21efa7111d710fc5acc864e6cfc9372cf8b37fe9"],
    [hash(guardedPrefix),"fdb39624845f031eba88a0998a3dadcd132d19704151e1b46a2d6c8c502c1493"],
    [hash(guardedSuffix),"4502384b2ade9cdf75317cd46ed3a3db347817d35a700f2c4903c7b0fbd16904"],
    [hash(independentPrefix),"1a645c8e1526bce11742081a5545f126398414b398e34fb6d8443e3e9e283b0a"],
    [hash(independentSuffix),"93287fc44a804565f4baee0bcff683a9a98a23669105ce14a22664677d3e8ba3"],
    [hash(prefix),"84dec42a46c2c165690a2e508a4a5cc4c765df44351d558051bef30cb4f733cb"],
    [hash(suffix),"a99a3451c4d35ae150e8483688583d31bdffbfe3767c37489aa7c4f3eb78e141"],
    [hash(portalPrefix),"8b0b13669c76887202c3dd82a0b37cef5f5d1427b781839b44ab62133a91cb78"],
    [hash(portalSuffix),"58faeb3399acbbdea19da099cc0767432047e86089c85f02276bfff5c45a25b4"],
    [hash(fullSuffix),"165485336486cc4c3c1d3cd7a1bbc4f22e2bd6da2b86639c7c28ab12f5f82310"],
  ]);
  t.mock.method(crypto.subtle,"digest",async (method:string, bytes:Uint8Array) => {
    assert.equal(method,"SHA-256");
    const digest = hash(bytes);
    return Uint8Array.from(Buffer.from(pins.get(digest) ?? digest, "hex")).buffer;
  });
}

function zip(lessons = serialized([lesson]), change?: (page:Buffer) => void, head = prefix, tail = suffix) {
  const page = Buffer.concat([head,Buffer.from(lessons),tail]);
  change?.(page);
  const raw = deflateRawSync(page,{level:1});
  const local = Buffer.alloc(30 + filename.length);
  local.writeUInt32LE(0x04034b50);
  local.writeUInt16LE(20,4);
  local.writeUInt16LE(8,8);
  local.writeUInt16LE(33,12);
  local.writeUInt32LE(crc32(page),14);
  local.writeUInt32LE(raw.length,18);
  local.writeUInt32LE(page.length,22);
  local.writeUInt16LE(filename.length,26);
  filename.copy(local,30);
  const dir = Buffer.alloc(46 + filename.length);
  dir.writeUInt32LE(0x02014b50);
  dir.writeUInt16LE(0x0314,4);
  local.copy(dir,6,4,30);
  dir.writeUInt32LE(0o100644 * 65536,38);
  filename.copy(dir,46);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50);
  end.writeUInt16LE(1,8);
  end.writeUInt16LE(1,10);
  end.writeUInt32LE(dir.length,12);
  end.writeUInt32LE(local.length+raw.length,16);
  return Buffer.concat([local,raw,dir,end]);
}

const decode = (zip: Uint8Array<ArrayBuffer>,signal = new AbortController().signal) =>
  decodePracticePackage(new Blob([zip]),signal);
const invalid = /^Error: 공개 연습 파일을 확인할 수 없습니다\. 과제를 새로 열고 다시 시도하세요\.$/;

test("accepts only matched portal guide and CSP, including during installer upgrades", async t => {
  fixturePins(t);
  const current = zip(undefined, undefined, portalPrefix, portalSuffix);
  assert.deepEqual(await decode(current), {lesson,runtime,notices});
  await assert.rejects(decode(zip(undefined, undefined, prefix, portalSuffix)), invalid);
  await assert.rejects(decode(zip(undefined, undefined, portalPrefix, suffix)), invalid);
  const changed = zip(undefined, page => { page[page.length - 1] ^= 1; }, portalPrefix, portalSuffix);
  await assert.rejects(decode(changed), invalid);
});

test("full course notices use the same CSP, but a different pinned body, without changing earlier ZIPs", async t => {
  fixturePins(t);
  const same = zip(undefined, undefined, portalPrefix, fullSuffix);
  assert.deepEqual(await decode(same), {lesson,runtime,notices:fullNotices});
  await assert.rejects(decode(zip(undefined, undefined, prefix, fullSuffix)), invalid);
  const altered = zip(undefined, bytes => { bytes[bytes.length-fullSuffix.length+127] ^= 1; }, portalPrefix, fullSuffix);
  await assert.rejects(decode(altered), invalid);
  const long = {...lesson,task:'한글 ],"worker":' + '가'.repeat(10000)};
  const legacy = await decode(zip(serialized([long]),undefined,portalPrefix,portalSuffix));
  assert.deepEqual(legacy,{lesson:long,runtime,notices});
});

test("the startup guard accepts the longer header only with its own boot code", async t => {
  fixturePins(t);
  const fresh = await decode(zip(undefined, undefined, pendingPrefix, pendingSuffix));
  assert.deepEqual(fresh, {lesson, runtime, notices:fullNotices});
  await assert.rejects(decode(zip(undefined, undefined, pendingPrefix, saveSuffix)), invalid);
  await assert.rejects(decode(zip(undefined, undefined, savePrefix, pendingSuffix)), invalid);
  await assert.rejects(decode(zip(undefined, p => { p[pendingPrefix.length-1] ^= 1; }, pendingPrefix, pendingSuffix)), invalid);
});

test("only the assigned exercise, notices and verified runtime reach the editor", async t => {
  const data = zip();
  await assert.rejects(decode(data), invalid); // Fixture content is never accepted in production.
  fixturePins(t);
  assert.deepEqual(await decode(data), {lesson,runtime,notices});
  for (const index of [0,-1]) {
    const changed = zip(undefined, page => { page[index < 0 ? page.length-1 : index] ^= 1; });
    await assert.rejects(decode(changed),invalid); // Valid CRC, wrong template bytes.
  }
});

test("rejects archive aliases, flags, extra members, truncation, bad bounds and bad checksums", async t => {
  fixturePins(t);
  const data = zip();
  const end = data.length-22, dir = end-46-filename.length;
  for (const offset of [0,4,6,8,26,28,30,dir,dir+6,dir+16,dir+32,dir+38,dir+42,dir+46,
                        end,end+4,end+8,end+10,end+12,end+16,end+20]) {
    const bytes = data.slice().map((v,i) => i === offset ? v^1 : v);
    await assert.rejects(decode(bytes),invalid);
  }
  await assert.rejects(decode(data.subarray(0,-1)),invalid);
  await assert.rejects(decode(Buffer.concat([data,Buffer.of(0)])),invalid);
  await assert.rejects(decode(new Uint8Array(8*1024*1024+1)),invalid);
  for (const [offset,value] of [[14,0], [18,1], [22,0xffffffff], [22,data.readUInt32LE(22)-1]]) {
    const bytes = Buffer.from(data);
    bytes.writeUInt32LE(value,offset);
    bytes.writeUInt32LE(value,dir+offset+2);
    await assert.rejects(decode(bytes),invalid);
  }
});

test("rejects duplicate, hidden, oversized, malformed and non-canonical lesson data", async t => {
  fixturePins(t);
  for (const data of [serialized([lesson,lesson]), serialized([{...lesson,private:"must not leak"}]),
    serialized([lesson]).replace('{"id":','{"id":"private","id":'), JSON.stringify([lesson]),
    ...[{id:"other"},{starter:"s".repeat(24001)},{cases:[]},{cases:Array(6).fill(lesson.cases[0])},
        {cases:[{...lesson.cases[0],input:"한".repeat(1366)}]},{cases:[{...lesson.cases[0],score:20}]}]
      .map(change=>serialized([{...lesson,...change}]))]) {
    await assert.rejects(decode(zip(data)),invalid);
  }
});

test("cancellation survives a corrupt input and an in-flight decode", async () => {
  const before = new AbortController();
  before.abort();
  await assert.rejects(decode(new Uint8Array(),before.signal), {name:"AbortError"});
  const during = new AbortController();
  const pending = decode(zip(),during.signal);
  during.abort();
  await assert.rejects(pending,{name:"AbortError"});
});

test("independent examples accept only the matched course shell, notices and runtime", async t => {
  fixturePins(t);
  assert.deepEqual(await decode(zip(undefined, undefined, savePrefix, saveSuffix)), {lesson, runtime, notices:fullNotices});
  await assert.rejects(decode(zip(undefined, undefined, guardedPrefix, saveSuffix)), invalid);
  await assert.rejects(decode(zip(undefined, undefined, savePrefix, guardedSuffix)), invalid);
  assert.deepEqual(await decode(zip(undefined, undefined, guardedPrefix, guardedSuffix)), {lesson, runtime, notices:fullNotices});
  await assert.rejects(decode(zip(undefined, undefined, guardedPrefix, independentSuffix)), invalid);
  await assert.rejects(decode(zip(undefined, undefined, independentPrefix, guardedSuffix)), invalid);
  const current = zip(undefined, undefined, independentPrefix, independentSuffix);
  assert.deepEqual(await decode(current), {lesson, runtime, notices:fullNotices});
  await assert.rejects(decode(zip(undefined, undefined, portalPrefix, independentSuffix)), invalid);
  await assert.rejects(decode(zip(undefined, undefined, independentPrefix, fullSuffix)), invalid);
  await assert.rejects(decode(zip(undefined, page => {page[page.length-1] ^= 1;},
    independentPrefix, independentSuffix)), invalid);
});
