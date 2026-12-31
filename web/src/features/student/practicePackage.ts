/** Decode the single public exercise served by python_lab_browser._render_zip.
 * The HTML is never loaded, interpreted as markup, or used as a frame URL.
 */
export type PythonRuntime = {
  worker: string; assets: Record<string, string>; version: string; pyodide: string;
};
export type PracticePackage = {
  lesson: {
    id: "assigned"; topic: "수업 과제"; title: string; task: string; starter: string;
    cases: {name: string; input: string; output: string}[];
  };
  runtime: PythonRuntime;
  notices: {title: string; url: string; text: string}[];
};

// R10.41 adds five notices without changing the course script or its CSP.
// Only the public lesson varies in length. Match both reviewed ranges.
const afterLesson = new TextEncoder().encode('],"worker":');
const shells = [
  // R10.49.33 disables editing during loading. Both HTML controls and the
  // boot script changed. The previous prefix and suffix must still travel together.
  {prefix:"2120c5841c059b99b9f44842255cd754aa10b21fe6b8c79849ffe6e32fdfde31", prefixSize:15069,
   suffix:"a6df4515bec72f5d068e53e563c3a3285bd41d35f125a13eadcf5281f6ca07c9", size:18271440},
  // R10.49.20 adds explicit student save confirmation. Keep previous versions
  // paired with their own CSP prefix so a rolling server upgrade is safe.
  {prefix:"c83eb1926e7887af59d4055353d372b5a3539aa384717a91b9e4daa81973aa4e",
   suffix:"8cc400b43b165507be52561e21efa7111d710fc5acc864e6cfc9372cf8b37fe9", size:18271349},
  // Guarded offline drafts and a fresh interpreter for every public example.
  {prefix:"fdb39624845f031eba88a0998a3dadcd132d19704151e1b46a2d6c8c502c1493",
   suffix:"4502384b2ade9cdf75317cd46ed3a3db347817d35a700f2c4903c7b0fbd16904", size:18267666},
  {prefix:"1a645c8e1526bce11742081a5545f126398414b398e34fb6d8443e3e9e283b0a",
   suffix:"93287fc44a804565f4baee0bcff683a9a98a23669105ce14a22664677d3e8ba3", size:18265929},
  {prefix:"8b0b13669c76887202c3dd82a0b37cef5f5d1427b781839b44ab62133a91cb78",
   suffix:"165485336486cc4c3c1d3cd7a1bbc4f22e2bd6da2b86639c7c28ab12f5f82310", size:18265524},
  {prefix:"8b0b13669c76887202c3dd82a0b37cef5f5d1427b781839b44ab62133a91cb78",
   suffix:"58faeb3399acbbdea19da099cc0767432047e86089c85f02276bfff5c45a25b4", size:18241803},
  {prefix:"84dec42a46c2c165690a2e508a4a5cc4c765df44351d558051bef30cb4f733cb",
   suffix:"a99a3451c4d35ae150e8483688583d31bdffbfe3767c37489aa7c4f3eb78e141", size:18241304},
].map(shell => ({...shell, prefixSize: shell.prefixSize ?? 14991}));
const prefixSizes = new Set(shells.map(shell => shell.prefixSize));
const maxLessonBytes = 640 * 1024;
const pageName = new TextEncoder().encode("Autograde-Python-Lab.html");
const localSize = 30 + pageName.length, directorySize = 46 + pageName.length;
const invalid = "공개 연습 파일을 확인할 수 없습니다. 과제를 새로 열고 다시 시도하세요.";

function check(ok: unknown): asserts ok {
  if (!ok) throw new Error(invalid);
}

// No data descriptors, options, comments, directories, alternate names or
// extra members. Every offset is derived from the actual response length.
function member(bytes: Uint8Array<ArrayBuffer>) {
  const view = new DataView(bytes.buffer);
  const word = (i: number) => view.getUint16(i, true);
  const long = (i: number) => view.getUint32(i, true);
  const end = bytes.length - 22, dir = end - directorySize;
  check(dir > localSize && long(end) === 0x06054b50 && long(end + 4) === 0 &&
    word(end + 8) === 1 && word(end + 10) === 1 && long(end + 12) === directorySize &&
    long(end + 16) === dir && word(end + 20) === 0);
  check(long(0) === 0x04034b50 && word(4) === 20 && word(6) === 0 && word(8) === 8 &&
    word(10) === 0 && word(12) === 33 && long(18) === dir - localSize &&
    word(26) === pageName.length && word(28) === 0 && pageName.every((b,i) => bytes[30+i] === b));
  check(long(dir) === 0x02014b50 && word(dir + 4) === 0x0314 && long(dir + 32) === 0 &&
    word(dir + 36) === 0 && long(dir + 38) === 0o100644 * 65536 && long(dir + 42) === 0 &&
    bytes.subarray(4, 30).every((b,i) => bytes[dir+6+i] === b) &&
    pageName.every((b,i) => bytes[dir+46+i] === b));
  const size = long(22);
  // Includes worst-case escaping of the public text, source and five cases.
  check(shells.some(shell => size > shell.prefixSize + shell.size && size <= shell.prefixSize + shell.size + maxLessonBytes));
  return {raw:bytes.subarray(localSize,dir), size, crc:long(14)};
}

const crcTable = Uint32Array.from({length:256}, (_, value) => {
  for (let i = 0; i < 8; i++) value = (value >>> 1) ^ ((value & 1) ? 0xedb88320 : 0);
  return value;
});

async function unpack(bytes: Uint8Array<ArrayBuffer>, signal: AbortSignal) {
  const {raw, size, crc} = member(bytes);
  let offset = 0;
  // Bound each compressed input chunk too, so a bad stream cannot expand
  // the entire response before we get a chance to check the output size.
  const source = new ReadableStream<Uint8Array<ArrayBuffer>>({
    pull(controller) {
      if (offset === raw.length) return controller.close();
      const chunk = raw.subarray(offset, offset + 8192);
      offset += chunk.length;
      controller.enqueue(chunk);
    }
  });
  const stream = source.pipeThrough(new DecompressionStream("deflate-raw"), {signal});
  const reader = stream.getReader();
  let written = 0, checksum = 0xffffffff;
  const page = new Uint8Array(size);
  try {
    for (;;) {
      const {value,done} = await reader.read();
      signal.throwIfAborted();
      if (done) break;
      check(value.byteLength <= size - written);
      page.set(value, written);
      written += value.length;
      for (let i = 0; i < value.length; i++)
        checksum = (checksum >>> 8) ^ crcTable[(checksum ^ value[i]) & 255];
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
  check(written === size && (~checksum >>> 0) === crc);
  return page;
}

async function digest(bytes: Uint8Array<ArrayBuffer>) {
  const hash = await crypto.subtle.digest("SHA-256",bytes);
  return Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,"0")).join("");
}

function publicLesson(text: string): PracticePackage["lesson"] {
  const lessons: unknown = JSON.parse(text);
  check(Array.isArray(lessons) && lessons.length === 1);
  const {title, task, starter, cases} = lessons[0];
  const plain = (s: unknown): s is string => typeof s === "string" && !/[\0\ud800-\udfff]/u.test(s);
  check(plain(title) && title.trim() && [...title].length <= 200 && plain(task) && [...task].length <= 20000);
  check(plain(starter) && starter.length <= 24000 && !starter.includes("\r"));
  check(Array.isArray(cases) && cases.length >= 1 && cases.length <= 5);
  const exampleText = (s: unknown, max: number) =>
    plain(s) && !s.includes("\r") && new TextEncoder().encode(s).length <= max;
  const lesson: PracticePackage["lesson"] = {
    id:"assigned", topic:"수업 과제", title, task, starter,
    cases:cases.map(({name,input,output}) => {
      check(exampleText(name,800) && [...name].length <= 200 &&
            exampleText(input,4096) && exampleText(output,4096));
      return {name,input,output};
    }),
  };
  // Match Python's compact, UTF-8, script-safe serialization. Reject duplicate
  // keys, unreviewed fields and extra objects even when JSON.parse accepts them.
  check(JSON.stringify([lesson]).replaceAll("<", "\\u003c") === text);
  return lesson;
}

export async function decodePracticePackage(blob: Blob, signal: AbortSignal): Promise<PracticePackage> {
  signal.throwIfAborted();
  if (!globalThis.crypto?.subtle || !globalThis.DecompressionStream) {
    throw new Error("이 브라우저에서는 바로 연습할 수 없습니다. Chrome에서 HTTPS로 접속하거나 연습 ZIP을 받으세요.");
  }
  try {
    check(blob.size > 0 && blob.size <= 8 * 1024 * 1024);
    const compressed = new Uint8Array(await blob.arrayBuffer());
    signal.throwIfAborted();
    const page = await unpack(compressed,signal);
    const prefixes = new Map<number,string>();
    for (const size of prefixSizes) prefixes.set(size, await digest(page.subarray(0,size)));
    signal.throwIfAborted();
    // The JSON array must end directly before the pinned suffix. A comma
    // in a title or the code cannot select a different unverified suffix.
    const shell = shells.find(item => {
      const boundary = page.length - item.size;
      return item.prefix === prefixes.get(item.prefixSize) && boundary > item.prefixSize &&
        boundary <= item.prefixSize + maxLessonBytes &&
        afterLesson.every((b, i) => page[boundary - 1 + i] === b);
    });
    check(shell);
    const end = page.length - shell.size;
    const suffix = page.subarray(end);
    const utf8 = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true});
    const lesson = publicLesson(utf8.decode(page.subarray(shell.prefixSize,end)));
    check(await digest(suffix) === shell.suffix);
    signal.throwIfAborted();
    // The pinned suffix begins with ,"worker":… and ends its data block
    // at the first '<'. Neither the HTML nor its embedded bridge is returned.
    const {worker, assets, version, pyodide, notices} = JSON.parse("{" + utf8.decode(suffix.subarray(1,suffix.indexOf(60))));
    return {lesson, runtime:{worker,assets,version,pyodide}, notices};
  } catch {
    signal.throwIfAborted();
    throw new Error(invalid);
  }
}
