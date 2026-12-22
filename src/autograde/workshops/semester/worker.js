// Dedicated one-shot worker. It receives local files and expected hashes, never a URL.
// No readable archive content or error text goes back to the main window.
self.onmessage = async ({data}) => {
  const {csv,zip,expected} = data;
  const step = (phase, done=0, total=0) => self.postMessage({phase, done, total});
  try {
    if (!self.crypto?.subtle || typeof DecompressionStream === "undefined") throw new Error("unsupported");
    if (csv.size > 25*1024*1024 || zip.size > 100*1024*1024) throw new Error("limits");
    step("csv");
    const grade = new Uint8Array(await csv.arrayBuffer());
    if (expected) {
      const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", grade));
      if ("sha256:" + Array.from(digest, v=>v.toString(16).padStart(2,"0")).join("") !== expected.csv)
        throw new Error("wrong_csv");
    }
    const signal = new AbortController().signal;
    const archive = await SemesterZip.read(zip, signal, (done,total) => {
      if (done % 25 === 0 || done === total) step("zip",done,total);
    });
    step("review");
    const result = await SemesterCheck.compare(grade,archive,signal);
    if (expected && (expected.archive !== archive.archiveDigest || result.policy !== expected.policy || !result.verified))
      throw new Error("wrong_zip");
    self.postMessage({phase:"result",result});
  } catch (e) {
    const allowed = ["unsupported","limits","archive","pair","manifest","grades","missing","source","wrong_csv","wrong_zip"];
    self.postMessage({phase:"failed",reason:allowed.includes(e?.message) ? e.message : "read"});
  }
};
