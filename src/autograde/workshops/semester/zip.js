// Read only the single-disk ZIP32 format used by InstructorSubmissionDownloads.
// Never extract paths, run submissions, or retain their contents in the result.
const SemesterZip = (() => {
  "use strict";
  const MiB = 1024 * 1024;
  const decoder = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true});
  const encoder = new TextEncoder();
  const crcTable = Uint32Array.from({length:256}, (_, byte) => {
    for (let i=0; i<8; i++) byte = (byte >>> 1) ^ ((byte & 1) ? 0xedb88320 : 0);
    return byte;
  });

  class Failure extends Error {}
  function requireValue(ok, code="archive") {
    if (!ok) throw new Failure(code);
  }
  function active(signal) {
    requireValue(!signal?.aborted, "cancelled");
  }

  async function sha256(bytes) {
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
    return "sha256:"+Array.from(digest,n => n.toString(16).padStart(2,"0")).join("");
  }

  // Match the server's portable spelling, including aliases of implicit parents.
  // A zero separator orders each parent immediately before its descendants.
  function pathKey(path) {
    const keys = [];
    for (const part of path.split("/")) {
      const key = part.normalize("NFKC").toLowerCase().replaceAll("ß","ss").replaceAll("ς","σ");
      // BundleStore checks Windows punctuation in the original spelling. Folding
      // is for collisions and path safety, so e.g. "함수？.py" remains valid.
      requireValue(key && !/[:<>"|?*]/.test(part) && !/[\/\\\x00-\x1f\x7f\ufeff]/u.test(key) &&
        !/^[a-z]:/.test(key) && !/[. ]$/.test(key) &&
        !/^(con|prn|aux|nul|com[1-9]|lpt[1-9])([.:]|$)/.test(key) &&
        key !== ".git" && key !== ".autograde");
      requireValue(part.length <= 85 || encoder.encode(part).length <= 255);
      keys.push(key);
    }
    return keys.join("\0");
  }

  function verifyPaths(entries) {
    const order = entries.map(({path,dir}) => ({path,dir,key:pathKey(path)}));
    order.sort((a,b) => a.key < b.key ? -1 : a.key > b.key ? 1 : 0);
    for (let i=1; i<order.length; i++) {
      const prev = order[i-1], row = order[i];
      requireValue(prev.key !== row.key && (prev.dir || !row.key.startsWith(prev.key+"\0")));
      const a = prev.key.split("\0"), b = row.key.split("\0");
      const left = prev.path.split("/"), right = row.path.split("/");
      for (let j=0; j<a.length && a[j] === b[j]; j++) requireValue(left[j] === right[j]);
    }
  }

  function directory(bytes) {
    const view = new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
    const u16 = i => view.getUint16(i,true), u32 = i => view.getUint32(i,true);
    const end = bytes.length - 22;
    requireValue(end >= 0 && u32(end) === 0x06054b50 && !u32(end+4) && !u16(end+20));
    const total = u16(end+10), index = u32(end+16);
    requireValue(total <= 10000, "limits");
    requireValue(u16(end+8) === total && index + u32(end+12) === end);
    let p = index, expanded = 0, next = 0;
    const entries = [];
    for (let i=0; i<total; i++) {
      requireValue(p+46 <= end && u32(p) === 0x02014b50);
      const flags = u16(p+8), method = u16(p+10), crc = u32(p+16);
      const packed = u32(p+20), size = u32(p+24), length = u16(p+28);
      const attrs = u32(p+38), kind = attrs >>> 28, offset = u32(p+42);
      // No ZIP64, comments, additional streams, encryption, descriptors or extras.
      requireValue(u16(p+4) === 0x314 && u16(p+6) === 20 && method === 8 &&
        !(flags & ~0x800) && !u32(p+30) && !u32(p+34), "unsupported");
      requireValue(length && length <= 4096+256 && p+46+length <= end);
      const rawName = bytes.subarray(p+46,p+46+length);
      requireValue((flags & 0x800) || rawName.every(byte => byte < 128));
      const name = decoder.decode(rawName), dir = name.endsWith("/");
      const path = dir ? name.slice(0,-1) : name;
      requireValue(dir ? (kind === 4 && !size) : (kind === 8 || !kind));
      requireValue(!(attrs & 0xffff & ~(dir ? 16 : 0)) && packed > 0);
      expanded += size;
      requireValue(expanded <= 128 * MiB, "limits");

      // The server writes entries in central-directory order, with no gaps.
      const start = offset + 30 + length;
      requireValue(offset === next && start + packed <= index && u32(offset) === 0x04034b50);
      requireValue(bytes.subarray(p+6,p+30).every((v,j) => v === bytes[offset+4+j]) &&
        !u16(offset+28) && rawName.every((v,j) => v === bytes[offset+30+j]));
      next = start + packed;
      entries.push({path,dir,start,packed,size,crc});
      p += 46 + length;
    }
    requireValue(next === index && p === end);
    verifyPaths(entries);
    for (const key of ["manifest.json", "grades.csv"]) {
      requireValue(entries.some(entry => !entry.dir && entry.path === key), "missing");
    }
    return entries;
  }

  async function inflate(bytes, entry, signal) {
    const {start, packed, size} = entry;
    let cursor = start, used = 0, crc = 0xffffffff;
    // Bound each compressed chunk, then enforce the declared size on actual output.
    const source = new ReadableStream({pull(controller) {
      if (cursor === start+packed) return controller.close();
      const until = Math.min(start+packed, cursor+4096);
      controller.enqueue(bytes.subarray(cursor,until));
      cursor = until;
    }});
    const reader = source.pipeThrough(new DecompressionStream("deflate-raw")).getReader();
    const result = new Uint8Array(size);
    try {
      while (true) {
        active(signal);
        const {done, value} = await reader.read();
        if (done) break;
        requireValue(used + value.length <= size);
        result.set(value,used);
        used += value.length;
        for (let i=0; i<value.length; i++) crc = crcTable[(crc ^ value[i]) & 255] ^ (crc >>> 8);
      }
    } catch (error) {
      await reader.cancel().catch(() => {});
      throw error;
    }
    requireValue(used === size && (~crc >>> 0) === entry.crc);
    return result;
  }

  async function read(file, signal, progress = () => {}) {
    try {
      active(signal);
      requireValue(Number.isSafeInteger(file?.size) && file.size >= 22);
      requireValue(file.size <= 100 * MiB, "limits");
      requireValue(typeof DecompressionStream === "function" && typeof ReadableStream === "function" &&
        typeof crypto !== "undefined" && crypto.subtle, "unsupported");
      try { new DecompressionStream("deflate-raw"); }
      catch { throw new Failure("unsupported"); }
      const bytes = new Uint8Array(await file.arrayBuffer());
      active(signal);
      requireValue(bytes.byteLength === file.size);
      const entries = directory(bytes);
      progress(0,entries.length);
      active(signal);
      const result = {files:new Map(), directories:new Set(), archiveDigest:await sha256(bytes)};
      for (const [i,entry] of entries.entries()) {
        active(signal);
        const value = await inflate(bytes,entry,signal);
        active(signal);
        if (entry.dir) result.directories.add(entry.path);
        else if (entry.path === "manifest.json") result.manifest = value;
        else if (entry.path === "grades.csv") result.csv = value;
        else {
          const digest = await sha256(value);
          active(signal);
          result.files.set(entry.path,{size:entry.size,sha256:digest});
        }
        progress(i+1,entries.length);
      }
      active(signal);
      return result;
    } catch (error) {
      active(signal);
      throw new Error(error instanceof Failure ? error.message : "archive");
    }
  }

  return {read};
})();
