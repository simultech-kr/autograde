// In-memory rehearsal records. These files are observations, not signed attestations.
const FieldModel = (() => {
  'use strict';
  const duration = 8 * 60 * 60 * 1000;
  const skew = 2 * 60 * 1000;
  const observations = ['publish', 'login', 'submit', 'turnover', 'reconcile', 'restore'];
  const results = ['ok', 'unsupported', 'timeout', 'runtime', 'mismatch'];
  const deskKeys = ['schema', 'room', 'seat', 'checked', 'elapsed', 'examples', 'isolation'];
  const integer = (n, low, high) => Number.isSafeInteger(n) && n >= low && n <= high;
  const timestamp = n => integer(n, 1, 8640000000000000);
  const identifier = x => typeof x === 'string' && /^[a-f0-9]{16}$/.test(x);
  const exact = (v, keys) => v !== null && typeof v === 'object' && !Array.isArray(v) &&
    Object.keys(v).length === keys.length && keys.every(k => Object.hasOwn(v, k));
  const expired = (room, now) => !timestamp(now) || now < room.created - skew || now >= room.created + duration;
  const passed = row => row.examples === 'ok' && row.isolation === 'ok';

  // The producer writes only ASCII tokens and integers. Permit indentation but
  // reject repeated JSON keys and rounded numbers hidden by ordinary JSON.parse.
  function parse(raw, limit) {
    if (typeof raw !== 'string' || raw.length > limit) return null;
    try {
      const value = JSON.parse(raw);
      return JSON.stringify(value) === raw.replace(/[ \t\n\r]/g, '') ? value : null;
    } catch {
      return null;
    }
  }

  function create(count, now = Date.now()) {
    if (!integer(count, 1, 120) || !timestamp(now)) throw new Error('invalid_room');
    const bytes = crypto.getRandomValues(new Uint8Array(8));
    const id = Array.from(bytes, n => n.toString(16).padStart(2, '0')).join('');
    return {
      schema: 'autograde.field.v2',
      room: {schema: 'autograde.room.v1', id, count, created: now},
      reports: [],
      rechecks: [],
      network: null,
      observations: Object.fromEntries(observations.map(key => [key, 'unseen'])),
      production_approved: false,
    };
  }

  function reject(row, room, now) {
    if (!exact(row, deskKeys) || row.schema !== 'autograde.desk.v1' ||
        !identifier(row.room) || !integer(row.seat, 1, 120) ||
        !timestamp(row.checked) || !integer(row.elapsed, 0, 120000) ||
        !results.includes(row.examples) ||
        !(row.examples === 'ok' ? results.includes(row.isolation) : row.isolation === 'skipped')) return 'invalid';
    if (row.room !== room.id) return 'wrongRoom';
    if (row.seat > room.count) return 'invalid';
    if (row.checked < room.created - skew || row.checked > now + skew ||
        row.checked >= room.created + duration) return 'clock';
    return null;
  }

  function restore(raw, now = Date.now()) {
    const state = parse(raw, 65536);
    const legacy = state?.schema === 'autograde.field.v1';
    const keys = ['schema', 'room', 'reports', 'observations', 'production_approved'];
    if (!legacy) keys.push('rechecks', 'network');
    if (!timestamp(now) || !exact(state, keys) ||
        (!legacy && state.schema !== 'autograde.field.v2') || state.production_approved !== false ||
        !exact(state.room, ['schema', 'id', 'count', 'created']) ||
        state.room.schema !== 'autograde.room.v1' || !identifier(state.room.id) ||
        !integer(state.room.count, 1, 120) || !timestamp(state.room.created) || state.room.created > now + skew ||
        !exact(state.observations, observations) ||
        !observations.every(key => ['unseen', 'solo', 'helped', 'blocked'].includes(state.observations[key])) ||
        !Array.isArray(state.reports) || state.reports.length > state.room.count ||
        state.reports.some((row, i, rows) => reject(row, state.room, now) ||
          (i > 0 && rows[i - 1].seat >= row.seat))) throw new Error('invalid_field');
    if (legacy) {
      // v1 discarded retry warnings. Keep the evidence, but don't clear a seat
      // based on a pass which may already have been disputed.
      state.schema = 'autograde.field.v2';
      state.rechecks = state.reports.map(row => ({seat: row.seat, reason: 'legacy', after: row.checked}));
      state.network = null;
    }
    const previous = new Map(state.reports.map(row => [row.seat, row.checked]));
    if (!Array.isArray(state.rechecks) || state.rechecks.length > state.room.count ||
        state.rechecks.some((r, i, rows) =>
          !exact(r, ['seat', 'reason', 'after']) || !integer(r.seat, 1, state.room.count) ||
          (i > 0 && rows[i - 1].seat >= r.seat) || !['legacy', 'conflict', 'clock'].includes(r.reason) ||
          !timestamp(r.after) || r.after < state.room.created - skew || r.after >= state.room.created + duration ||
          r.after > now + skew || r.after < (previous.get(r.seat) ?? 0))) throw new Error('invalid_field');
    if (state.network !== null) state.network = FieldNetwork.restore(state.network, state.room, now);
    return state;
  }

  function merge(state, raws, now = Date.now(), retrySeats = new Set()) {
    const counts = {added: 0, replaced: 0, duplicate: 0, older: 0, conflict: 0, invalid: 0, wrongRoom: 0, clock: 0};
    if (expired(state.room, now)) {
      counts.clock = raws.length;
      return counts;
    }
    const groups = new Map();
    const badClocks = new Set();
    for (const raw of raws) {
      const row = parse(raw, 2048);
      const issue = reject(row, state.room, now);
      if (issue) {
        counts[issue]++;
        if (issue === 'clock') badClocks.add(row.seat);
        continue;
      }
      if (!groups.has(row.seat)) groups.set(row.seat, []);
      groups.get(row.seat).push(row);
    }

    // Decide once per seat. A tie at the latest time must not choose a winner
    // by file order or silently fall back to an older file in this batch.
    const saved = new Map(state.reports.map(r => [r.seat, r]));
    const pending = new Map(state.rechecks.map(r => [r.seat, r]));
    function hold(seat, reason, after) {
      retrySeats.add(seat);
      if (after >= (pending.get(seat)?.after ?? 0)) pending.set(seat, {seat, reason, after});
    }
    // Quarantine the whole seat in a mixed batch. Never wait until an
    // erroneous future time to allow a corrected clock to report again.
    for (const seat of badClocks) {
      const batch = groups.get(seat) ?? [];
      const baseline = Math.max(now, saved.get(seat)?.checked ?? 0);
      hold(seat, 'clock', batch.reduce((max, row) => Math.max(max, row.checked), baseline));
      counts.clock += batch.length;
      groups.delete(seat);
    }
    for (const [seat, rows] of groups) {
      const prev = saved.get(seat);
      const newest = rows.reduce((a, b) => a && a.checked >= b.checked ? a : b, prev);
      const fresh = rows.filter(row => row.checked === newest.checked);
      counts.older += rows.length - fresh.length;
      if (fresh.some(row => row.examples !== newest.examples ||
          row.isolation !== newest.isolation || row.elapsed !== newest.elapsed)) {
        counts.conflict += fresh.length;
        hold(seat, 'conflict', newest.checked);
      } else if (prev === newest) {
        counts.duplicate += fresh.length;
        if (pending.has(seat)) retrySeats.add(seat);
      } else if (newest.checked <= (pending.get(seat)?.after ?? 0)) {
        counts.older += fresh.length;
        retrySeats.add(seat);
      } else {
        counts[prev ? 'replaced' : 'added']++;
        counts.duplicate += fresh.length - 1;
        saved.set(seat, newest);
        pending.delete(seat);
      }
    }
    state.reports = Array.from(saved.values()).sort((a, b) => a.seat - b.seat);
    state.rechecks = Array.from(pending.values()).sort((a, b) => a.seat - b.seat);
    return counts;
  }

  function remove(state, seat, now = Date.now()) {
    if (expired(state.room, now) || state.rechecks.some(r => r.seat === seat)) return false;
    const index = state.reports.findIndex(row => row.seat === seat);
    if (index < 0) return false;
    state.reports.splice(index, 1);
    return true;
  }

  function tone(state, seat) {
    if (state.rechecks.some(r => r.seat === seat)) return 'recheck';
    const row = state.reports.find(r => r.seat === seat);
    return !row ? 'missing' : passed(row) ? 'passed' : 'failed';
  }

  function summary(state, now = Date.now()) {
    const counts = {
      passed: 0, failed: 0, recheck: 0, missing: 0,
      expired: expired(state.room, now), solo: 0, helped: 0, blocked: 0, unseen: 0,
    };
    for (let seat = 1; seat <= state.room.count; seat++) counts[tone(state, seat)]++;
    for (const key of observations) counts[state.observations[key]]++;
    return counts;
  }

  return {create, restore, merge, remove, summary, tone};
})();
