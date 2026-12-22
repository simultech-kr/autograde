// Only counts and fixed diagnostic codes cross the boundary to the instructor UI.
const SemesterCheck = (() => {
  "use strict";
  const MiB = 1024 * 1024;
  const policyText = {best: "공개 최고점", latest: "최신 제출"};
  const digest = value => typeof value === "string" && /^sha256:[0-9a-f]{64}$/.test(value);
  const text = s => typeof s === "string" && !/[\0\ud800-\udfff]/u.test(s);
  const present = s => text(s) && !!s.trim();
  const possible = n => Number.isFinite(n) && n >= 0;
  const bool = value => typeof value === "boolean";
  const instant = s => typeof s === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$/.test(s) &&
    Number.isFinite(Date.parse(s)) && new Date(s).toISOString() === s.slice(0, 23) + "Z";
  const codes = new Set(["pair", "manifest", "grades", "missing", "source", "limits", "cancelled", "unsupported"]);
  function check(value, code = "manifest") {
    if (!value) throw new Error(code);
  }
  function shape(obj, names) {
    check(obj && typeof obj === "object" && !Array.isArray(obj) &&
          Object.keys(obj).length === names.length && names.every(name => Object.hasOwn(obj, name)));
  }
  function unique(seen, value) {
    check(present(value) && !seen.has(value));
    seen.add(value);
  }
  function active(signal) {
    check(!signal?.aborted, "cancelled");
  }

  // Reject ambiguous keys before JSON.parse can silently keep the last value.
  // Bound allocation even for malformed data that cannot come from this exporter.
  function parseManifest(raw) {
    const stack = [];
    let objects = 0, commas = 0;
    for (let i = 0; i < raw.length; i++) {
      const c = raw[i];
      if (c === "{" || c === "[") {
        check(stack.length < 10 && ++objects <= 250000, "limits");
        stack.push(new Set());
      } else if (c === "}" || c === "]") {
        check(stack.pop());
      } else if (c === ",") {
        check(++commas <= 3000000, "limits");
      } else if (c === '"') {
        const start = i;
        for (i++; i < raw.length && raw[i] !== '"'; i++) if (raw[i] === "\\") i++;
        check(i - start <= 256 * 1024, "limits");
        let after = i + 1;
        while (after < raw.length && /[\t\r\n ]/.test(raw[after])) after++;
        if (raw[after] === ":") {
          const keys = stack.at(-1);
          check(keys && keys.size < 32 && i - start <= 128);
          const key = raw.slice(start + 1, i);
          unique(keys, key.includes("\\") ? JSON.parse(raw.slice(start, i + 1)) : key);
        }
      }
    }
    return JSON.parse(raw);
  }

  function csvText(value) {
    // Python str.lstrip uses Unicode whitespace plus four ASCII separators.
    return /^[\t\r\n]|^[\p{White_Space}\x1c-\x1f]*[=+\-@]/u.test(value) ? "'" + value : value;
  }

  // Match the exporter's title ordering, including collisions after spreadsheet escaping.
  function scoreHeader(columns) {
    const used = new Set(["학번", "이름", "총점"]);
    const nextSuffix = new Map();
    const header = ["학번", "이름"];
    for (const column of columns) {
      const base = csvText(column.title);
      let title = base, n = nextSuffix.get(base) ?? 2;
      while (used.has(title)) title = base + " (" + n++ + ")";
      nextSuffix.set(base, n);
      used.add(title);
      header.push(title);
    }
    return [...header, "총점"];
  }

  // Compare against the precise CSV dialect emitted by semester_csv. Reading a
  // field from its expected value keeps quoted newlines and commas unambiguous.
  function csvReader(csv) {
    check(csv.startsWith("\ufeff"), "grades");
    let cursor = 1;
    function take(token) {
      check(csv.startsWith(token, cursor), "grades");
      cursor += token.length;
    }
    function number(n) {
      // Both Python float and integer representations occur in server reports.
      if (Number.isSafeInteger(n) && csv.startsWith(String(n), cursor) &&
          /[,\r]/.test(csv[cursor + String(n).length])) return String(n);
      if (Object.is(n, -0)) return "-0.0";
      if (n !== 0 && (n < 1e-4 || n >= 1e16)) {
        return n.toExponential().replace(/e([+-])(\d)$/, "e$10$2");
      }
      return Number.isInteger(n) ? String(n) + ".0" : String(n);
    }
    function field(value) {
      if (value === null) return "";
      if (Number.isFinite(value)) return number(value);
      check(text(value), "grades");
      value = csvText(value);
      return /[",\r\n]/.test(value) ? '"' + value.replaceAll('"', '""') + '"' : value;
    }
    return {
      row(cells) {
        for (const [i, value] of cells.entries()) {
          if (i) take(",");
          take(field(value));
        }
        take("\r\n");
      },
      done() { check(cursor === csv.length, "grades"); }
    };
  }

  async function component(value) {
    const bytes = new TextEncoder().encode(value);
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const prefix = value.replace(/[^A-Za-z0-9_-]+/g, "-");
    let start = 0, end = prefix.length;
    while (start < end && prefix[start] === "-") start++;
    while (end > start && prefix[end - 1] === "-") end--;
    const label = prefix.slice(start, Math.min(start + 64, end)) || "submission";
    return label + "-" + Array.from(hash.subarray(0, 6), n => n.toString(16).padStart(2, "0")).join("");
  }

  // Entries are nonnegative. Accumulate exact binary units (2^-1074), then
  // round once for comparison with Python's math.fsum, including partial marks.
  function total(values) {
    const view = new DataView(new ArrayBuffer(8));
    let units = 0n;
    for (const value of values) {
      view.setFloat64(0, value);
      const bits = view.getBigUint64(0);
      const exponent = bits >> 52n;
      const fraction = bits & ((1n << 52n) - 1n);
      units += exponent ? (fraction | (1n << 52n)) << (exponent - 1n) : fraction;
    }
    const shift = Math.max(0, units.toString(2).length - 53);
    if (!shift) return Number(units) * Number.MIN_VALUE;
    let leading = units >> BigInt(shift);
    const rest = units - (leading << BigInt(shift));
    const half = 1n << BigInt(shift - 1);
    if (rest > half || (rest === half && (leading & 1n))) leading++;
    return Number(leading) * 2 ** (shift - 1074);
  }

  const labels = {
    verifying: "제출 요청 검증 중", pinning: "제출할 코드 버전 확인 중", received: "제출 접수",
    accepted: "제출 접수", queued: "채점 대기", running: "채점 중", graded: "채점 완료 · 공개 대기",
    published: "결과 공개", rejected: "제출 확인 필요", infra_failed: "서버 처리 오류",
    assessment_failed: "채점 설정 확인 필요", failed: "처리 오류", missing_receipt: "접수증 확인 필요",
    outside_window: "접수 기간 확인 필요"
  };
  const latestKeys = ["submission_id","received_at","state","status","has_receipt"];
  const cellKeys = [...latestKeys,"assignment_key","title","assignment_id","release_id","receipt_id",
    "version","source_digest","score","max_score","latest","needs_review","directory"];
  function attempt(entry) {
    check(instant(entry.received_at) && present(entry.state) && present(entry.status) &&
      entry.has_receipt === (entry.state !== "missing_receipt"));
    if (entry.state === "published" && entry.status === "공개 상태 확인 필요") return false;
    if (["graded","published"].includes(entry.state) && entry.status === "채점 결과 확인 필요") return false;
    check(entry.status === (Object.hasOwn(labels, entry.state) ? labels[entry.state] : "상태 확인 필요"));
    return entry.state === "published";
  }

  function inspectCell(cell, column, base, key, ids, counts) {
    shape(cell, cellKeys);
    check(cell.assignment_key === column.assignment_key && present(cell.title) &&
          present(cell.assignment_id) && present(cell.release_id) && possible(cell.max_score) &&
          bool(cell.has_receipt) && bool(cell.needs_review));
    const last = cell.latest;
    let published = false;
    if (last !== null) {
      shape(last, latestKeys);
      unique(ids.submissions, last.submission_id);
      published = attempt(last);
    }
    if (!cell.has_receipt) {
      check(["submission_id","receipt_id","version","source_digest","received_at","directory","score"]
        .every(k => cell[k] === null));
      check(["assignment_id","release_id","title","max_score"].every(k => cell[k] === column[k]));
      if (cell.state === "unsubmitted") {
        check(!last && cell.status === "미제출" && !cell.needs_review);
        counts.missing++;
      } else {
        check(counts.policy === "best" && last && cell.needs_review);
        if (cell.state === "incomparable") check(cell.status === "배점·채점 기준이 달라 비교 확인 필요");
        else check(!published && cell.state === "no_published_score" && cell.status === "공개 점수 없음 · " + last.status);
      }
    } else {
      check(last && digest(cell.source_digest) && Number.isSafeInteger(cell.version) && cell.version > 0);
      unique(ids.receipts, cell.receipt_id);
      const chosenPublic = attempt(cell);
      check(cell.needs_review === !published);
      if (counts.policy === "best") check(chosenPublic);
      if (last.submission_id === cell.submission_id) {
        check(latestKeys.every(k => last[k] === cell[k]));
      } else {
        check(counts.policy === "best" && cell.received_at <= last.received_at);
        unique(ids.submissions, cell.submission_id);
        counts.earlier++;
      }
      if (chosenPublic || (cell.state === "graded" && cell.status === labels.graded)) {
        check(cell.max_score > 0 && Number.isFinite(cell.score) && cell.score >= 0 && cell.score <= cell.max_score);
      } else check(cell.score === null);
      const directory = base + "/" + key + "-v" + cell.version;
      check(cell.directory === directory, "source");
      unique(ids.sources, directory);
      counts.submissions++;
    }
    if (cell.score === null) counts.unscored++;
  }

  function inspectSources(doc, archive, ids, counts) {
    const {files, directories} = archive;
    for (const dir of [...ids.roster, ...ids.sources]) check(directories.has(dir), "missing");
    const owner = path => path.split("/", 3).join("/");
    for (const dir of directories) {
      check(ids.roster.has(dir) || ids.sources.has(owner(dir)), "source");
    }
    const found = new Set();
    for (const path of files.keys()) {
      const root = owner(path);
      check(ids.sources.has(root) && path.length > root.length + 1, "source");
      found.add(root);
    }
    // A valid empty receipt still has a version directory. Only a complete
    // inventory distinguishes it from a dropped file in an older archive.
    if (!Object.hasOwn(doc, "file_inventory")) {
      check(found.size === ids.sources.size, "missing");
      return false;
    }
    const inventory = doc.file_inventory;
    shape(inventory, ["schema","files"]);
    check(inventory.schema === "autograde.semester-files.v1" && Array.isArray(inventory.files));
    check(inventory.files.length <= 10000, "limits");
    const names = new Set();
    for (const item of inventory.files) {
      shape(item, ["path","size","sha256"]);
      unique(names, item.path);
      const stored = files.get(item.path);
      check(stored, "missing");
      check(digest(item.sha256) && item.sha256 === stored.sha256 && Number.isSafeInteger(item.size) &&
            item.size >= 0 && item.size === stored.size, "source");
    }
    check(names.size === files.size, "source");
    counts.emptySubmissions = ids.sources.size - found.size;
    return true;
  }

  async function reconcile(csvBytes, archive, signal) {
    active(signal);
    check(globalThis.crypto?.subtle, "unsupported");
    check(csvBytes.length <= 25 * MiB && archive.manifest.length <= 128 * MiB &&
          archive.files.size + archive.directories.size + 2 <= 10000, "limits");
    check(csvBytes.length === archive.csv.length, "pair");
    for (let i = 0; i < csvBytes.length; i++) check(csvBytes[i] === archive.csv[i], "pair");
    const decoder = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true});
    const doc = parseManifest(decoder.decode(archive.manifest));
    const fields = ["schema","policy","snapshot_id","as_of","course_key","assignments","students",
                    "review_count","review_students"];
    if (Object.hasOwn(doc,"file_inventory")) fields.push("file_inventory");
    shape(doc, fields);
    check(doc.schema === "autograde.semester-submissions.v1" && present(doc.course_key) &&
          instant(doc.as_of) && typeof doc.snapshot_id === "string" && /^[0-9a-f]{64}$/.test(doc.snapshot_id));
    check(typeof doc.policy === "string" && Object.hasOwn(policyText, doc.policy) &&
          Array.isArray(doc.students) && Array.isArray(doc.assignments));
    const students = doc.students.length, assignments = doc.assignments.length;
    check(students <= 5000 && assignments <= 1000 && students * assignments <= 100000, "limits");
    const counts = {policy:doc.policy, students, assignments, submissions:0, files:archive.files.size,
                    review:0, missing:0, unscored:0, earlier:0, unsettled:0, emptySubmissions:0, noPoints:0, verified:false};
    const ids = {roster:new Set(), sources:new Set(), receipts:new Set(), submissions:new Set()};
    const keys = [], seen = new Set();
    const raw = decoder.decode(csvBytes);
    const csv = csvReader(raw);
    // Saved archives and bundled examples still use the original detailed header.
    const legacy = raw.startsWith("\ufeff수업 식별자,");
    const fullHeader = ["수업 식별자","기준 ID","기준 시각 (UTC)","반영 기준","학번","이름","수강 상태"];
    for (const column of doc.assignments) {
      shape(column, ["assignment_key","title","assignment_id","release_id","max_score","rubric_version"]);
      unique(seen, column.assignment_key);
      check(present(column.assignment_id) && present(column.title) && present(column.release_id) &&
            possible(column.max_score) && present(column.rubric_version));
      if (column.max_score === 0) counts.noPoints++;
      keys.push(await component(column.assignment_key));
      active(signal);
      if (legacy) {
        const label = column.title + " [" + column.assignment_key + "] ";
        for (const suffix of ["점수","배점","상태","제출 ID","최신 접수 상태","최신 접수 ID","점검 필요"]) {
          fullHeader.push(label + suffix);
        }
      }
    }
    csv.row(legacy ? [...fullHeader, "점검 건수","총점","총배점"] : scoreHeader(doc.assignments));
    let reviewStudents = 0;
    for (const student of doc.students) {
      active(signal);
      shape(student, ["student_key","name","active","total","total_max","review_count","directory","cells"]);
      check(present(student.student_key) && text(student.name) && bool(student.active) &&
            Array.isArray(student.cells) && student.cells.length === assignments);
      check(student.directory === "students/" + await component(student.student_key), "source");
      unique(ids.roster, student.directory);
      const row = legacy
        ? [doc.course_key, doc.snapshot_id, doc.as_of, policyText[doc.policy], student.student_key,
           student.name, student.active ? "수강 중" : "이전 수강생"]
        : [student.student_key, student.name];
      let review = 0;
      for (const [i, cell] of student.cells.entries()) {
        inspectCell(cell, doc.assignments[i], student.directory, keys[i], ids, counts);
        row.push(cell.score);
        if (legacy) {
          const last = cell.latest || cell;
          row.push(cell.max_score, cell.status, cell.submission_id,
                   last.status, last.submission_id, cell.needs_review ? "예" : "");
        }
        if (cell.needs_review) review++;
      }
      check(student.review_count === review);
      counts.review += review;
      if (review) reviewStudents++;
      const complete = assignments > 0 && student.cells.every(cell => cell.score !== null);
      if (!complete) counts.unsettled++;
      check(student.total_max === total(student.cells.map(cell => cell.max_score)) &&
            student.total === (complete ? total(student.cells.map(cell => cell.score)) : null));
      csv.row(legacy ? [...row, student.review_count, student.total, student.total_max] : [...row, student.total]);
    }
    active(signal);
    csv.done();
    check(doc.review_count === counts.review && doc.review_students === reviewStudents);
    counts.verified = inspectSources(doc, archive, ids, counts);
    return counts;
  }

  async function compare(csv, archive, signal) {
    try {
      return await reconcile(csv, archive, signal);
    } catch (error) {
      // Do not leak file contents, paths or a JSON.parse diagnostic into the UI.
      throw new Error(codes.has(error?.message) ? error.message : "manifest");
    }
  }
  return {compare};
})();
