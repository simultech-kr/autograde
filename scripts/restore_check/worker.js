// Dedicated local worker. Only aggregate counters and fixed codes leave this scope.
(() => {
  "use strict";
  const pairs = new Map();
  const reasons = new Set(["policies", "scope", "inventory", "read", "archive", "limits",
    "unsupported", "manifest", "grades", "missing", "source", "pair"]);
  const encoder = new TextEncoder();
  const decoder = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true});

  function requireValue(ok, reason) {
    if (!ok) throw new Error(reason);
  }

  async function hash(bytes) {
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    return Array.from(digest, n => n.toString(16).padStart(2, "0")).join("");
  }

  // Preserve array order while ignoring JSON indentation and object key order.
  function canonical(row) {
    return JSON.stringify(row, (_, value) => value && typeof value === "object" && !Array.isArray(value)
      ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]])) : value);
  }

  // Hash a deterministic sequence of length-bounded groups instead of building
  // a second monolithic JSON copy of a wide semester manifest.
  async function fingerprint(rows) {
    const chunks = [];
    let buffer = "";
    for (const row of rows) {
      buffer += canonical(row) + "\n";
      if (buffer.length >= 256 * 1024) {
        chunks.push(await hash(encoder.encode(buffer)));
        buffer = "";
      }
    }
    if (buffer) chunks.push(await hash(encoder.encode(buffer)));
    return hash(encoder.encode(chunks.join("")));
  }

  function* content(doc, archive) {
    // The server's snapshot_id also describes fields outside the exported
    // manifest. Neither it nor the capture instant proves that a file is new.
    const {snapshot_id, as_of, students, file_inventory, ...common} = doc;
    yield common;
    yield* students;
    yield file_inventory.schema;
    yield* file_inventory.files;
    // SemesterCheck has matched each path, byte count and digest against the
    // actual ZIP files. Empty directories are absent from that inventory.
    yield* [...archive.directories].sort();
  }

  async function inspect(file, signal) {
    const archive = await SemesterZip.read(file, signal);
    const counts = await SemesterCheck.compare(archive.csv, archive, signal);
    requireValue(counts.verified === true, "inventory");
    const doc = JSON.parse(decoder.decode(archive.manifest));
    requireValue(Object.hasOwn(doc, "file_inventory"), "inventory");
    const scope = await fingerprint([doc.course_key, doc.assignments,
      ...doc.students.map(s => [s.student_key, s.name, s.active, s.directory])]);
    const latest = await fingerprint(doc.students.map(s => s.cells.map(c => c.latest)));
    const selections = new Map();
    const byDirectory = new Map();
    for (const student of doc.students) {
      for (const cell of student.cells) {
        if (!cell.has_receipt) continue;
        const entry = [cell, [], []];
        selections.set(cell.submission_id, entry);
        byDirectory.set(cell.directory, entry);
      }
    }
    for (const name of [...archive.directories].sort()) {
      if (name.split("/").length < 3) continue;
      byDirectory.get(name.split("/", 3).join("/"))[1].push(name);
    }
    for (const name of [...archive.files.keys()].sort()) {
      byDirectory.get(name.split("/", 3).join("/"))[2].push([name, archive.files.get(name)]);
    }
    return {
      counts, scope, latest, selections, instant:doc.as_of, original:archive.archiveDigest,
      manifest:await fingerprint(content(doc, archive)), csv:await hash(archive.csv)
    };
  }

  function combine(left, right) {
    requireValue(left.counts.policy !== right.counts.policy, "policies");
    const [latest, best] = left.counts.policy === "latest" ? [left, right] : [right, left];
    requireValue(latest.scope === best.scope && latest.latest === best.latest, "scope");
    for (const [id, chosen] of best.selections) {
      if (latest.selections.has(id)) {
        requireValue(canonical(latest.selections.get(id)) === canonical(chosen), "scope");
      }
    }
    const a = latest.counts, b = best.counts;
    // Never retain the parsed manifests, file objects or per-submission maps
    // between messages. Store only fingerprints, instants and totals.
    return {
      scope:latest.scope, instants:[latest.instant, best.instant],
      originals:[latest.original, best.original],
      signature:[latest.manifest, latest.csv, best.manifest, best.csv],
      counts:{students:a.students, assignments:a.assignments, latest:a.submissions, best:b.submissions,
        review:Math.max(a.review, b.review), unsettled:Math.max(a.unsettled, b.unsettled),
        empty:Math.max(a.emptySubmissions, b.emptySubmissions)}
    };
  }

  function compare(before, after) {
    if (!before || !after) return "waiting";
    if (before.scope !== after.scope) return "scope";
    if (before.originals.some(x => after.originals.includes(x)) ||
        before.instants.some(x => after.instants.includes(x))) return "reused";
    // Validated UTC timestamps have six fractional digits. Date.parse loses
    // microseconds, so use their lexicographic order, independent of file names.
    if (after.instants.some(a => before.instants.some(b => a < b))) return "reversed";
    return before.signature.every((value, i) => after.signature[i] === value) ? "matched" : "changed";
  }

  async function receive(data) {
    const slot = data?.slot;
    if (slot !== "before" && slot !== "after") return;
    pairs.delete(slot);
    try {
      const files = data.files;
      requireValue(Array.isArray(files) && files.length === 2, "policies");
      for (const file of files) {
        requireValue(Number.isSafeInteger(file?.size) && typeof file.arrayBuffer === "function", "read");
        requireValue(file.size <= 100 * 1024 * 1024, "limits");
      }
      const signal = new AbortController().signal;
      const progress = done => self.postMessage({phase:"progress", slot, done, total:2});
      progress(0);
      const first = await inspect(files[0], signal);
      progress(1);
      const pair = combine(first, await inspect(files[1], signal));
      progress(2);
      pairs.set(slot, pair);
      self.postMessage({phase:"result", slot, counts:pair.counts,
        status:compare(pairs.get("before"), pairs.get("after"))});
    } catch (error) {
      pairs.delete(slot);
      const reason = reasons.has(error?.message) ? error.message : "read";
      self.postMessage({phase:"failed", slot, reason});
    }
  }

  // Serialize all reads even if a second choice arrives before the first result.
  let queue = Promise.resolve();
  self.onmessage = ({data}) => {
    queue = queue.then(() => receive(data));
    return queue;
  };
})();
