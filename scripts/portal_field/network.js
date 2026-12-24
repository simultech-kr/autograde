// Station v1 is anonymous and has no room, host or seat ID. An imported
// result is an observation for the room, never proof of a particular seat.
const FieldNetwork = (() => {
  'use strict';
  const conflict = 'autograde.station-conflict.v1';
  const skew = 2n * 60n * 1000000n;
  const duration = 8n * 60n * 60n * 1000000n;
  const keys = ['schema', 'portal_release', 'checked_at', 'scope', 'ok', 'checks', 'production_approved'];
  const endpoints = ['public_next', 'public_web', 'public_api', 'ide_api'];
  const assets = ['student_shell', 'student_js', 'student_css', 'student_bootstrap', 'python_frame'];
  // Stable diagnostics from operations_public, portal_station_http and
  // portal_station_browser. Never retain arbitrary messages, URLs or paths.
  const common = ['ok', 'invalid_target', 'timeout', 'tls_error', 'dns_error', 'connection_error',
    'redirect', 'unauthorized', 'not_found', 'rate_limited', 'service_unavailable', 'http_error',
    'invalid_response'];
  const endpointCodes = [...common, 'tls_expired', 'tls_not_yet_valid', 'tls_name_mismatch',
    'connection_refused', 'not_configured'];
  const assetCodes = {
    student_shell: [...common, 'unsafe_asset'],
    student_js: [...common, 'not_checked', 'missing_asset', 'stale_bundle'],
    student_css: [...common, 'not_checked', 'missing_asset'],
    student_bootstrap: [...common, 'api_mismatch', 'cookie_policy'],
    python_frame: [...common, 'frame_policy', 'frame_digest'],
  };
  const browserCodes = ['ok', 'wrong_lab', 'missing_playwright', 'chrome_start', 'chrome_portal',
    'chrome_login', 'unexpected_network', 'python_start', 'python_timeout', 'python_result',
    'python_cleanup', 'invalid_response'];
  const exact = (v, props) => v !== null && typeof v === 'object' && !Array.isArray(v) &&
    Object.keys(v).length === props.length && props.every(key => Object.hasOwn(v, key));
  const timestamp = n => Number.isSafeInteger(n) && n > 0 && n <= 8640000000000000;
  function requireValid(ok) {
    if (!ok) throw new Error('invalid');
  }

  // Python datetime.isoformat() writes either whole seconds or six digits.
  // Date.parse alone rounds away microseconds and normalizes invalid dates.
  function micros(stamp) {
    const match = typeof stamp === 'string' &&
      /^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{6}))?Z$/.exec(stamp);
    requireValid(match && !stamp.startsWith('0000'));
    const whole = match[1] + '.000Z';
    const ms = Date.parse(whole);
    requireValid(Number.isFinite(ms) && new Date(ms).toISOString() === whole);
    return BigInt(ms) * 1000n + BigInt(match[2] || 0);
  }

  function validate(report, room, now, allowConflict) {
    requireValid(timestamp(room?.created) && timestamp(now));
    if (allowConflict && report?.schema === conflict) {
      requireValid(exact(report, ['schema', 'checked_at']));
    } else {
      requireValid(exact(report, keys) && report.schema === 'autograde.station.v1' &&
        report.portal_release === 'R10.34' && report.production_approved === false &&
        ['routes', 'browser'].includes(report.scope));
      const checks = report.checks;
      const expected = [...endpoints, ...assets];
      if (report.scope === 'browser') expected.push('python_browser');
      if (checks && Object.hasOwn(checks, 'certificate')) expected.push('certificate');
      requireValid(exact(checks, expected) &&
        endpoints.every(k => endpointCodes.includes(checks[k])) &&
        assets.every(k => assetCodes[k].includes(checks[k])) &&
        report.ok === expected.every(k => checks[k] === 'ok'));
      if (Object.hasOwn(checks, 'certificate')) {
        requireValid(['certificate_warning', 'tls_error'].includes(checks.certificate) &&
          endpoints.every(k => checks[k] === 'ok'));
      }
      // In station.py the browser trial still runs for API-only failures.
      if (report.scope === 'browser') {
        const allowed = ['public_next', 'public_web', ...assets].every(k => checks[k] === 'ok');
        requireValid(allowed ? browserCodes.includes(checks.python_browser) : checks.python_browser === 'not_checked');
      }
    }
    const at = micros(report.checked_at);
    const start = BigInt(room.created) * 1000n;
    if (at < start - skew || at > BigInt(now) * 1000n + skew ||
        at >= start + duration) throw new Error('clock');
    return report;
  }

  function parse(raw, room, now = Date.now()) {
    requireValid(typeof raw === 'string' && raw.length <= 4096);
    let report;
    try {
      report = JSON.parse(raw);
      // Only whitespace between tokens varies in the station's ASCII format.
      // Reject duplicate keys instead of silently trusting the final value.
      requireValid(JSON.stringify(report) === raw.replace(/[ \t\n\r]/g, ''));
    } catch {
      throw new Error('invalid');
    }
    return validate(report, room, now, false);
  }

  function restore(report, room, now = Date.now()) {
    return validate(report, room, now, true);
  }

  function compare(next, prev) {
    if (!prev) return 'new';
    const order = micros(next.checked_at) - micros(prev.checked_at);
    if (order !== 0n) return order > 0n ? 'new' : 'older';
    if (prev.schema === conflict || next.scope !== prev.scope) return 'conflict';
    return [...endpoints, ...assets, 'certificate', 'python_browser']
      .every(k => next.checks[k] === prev.checks[k]) ? 'same' : 'conflict';
  }

  function status(report) {
    if (!report) return 'missing';
    if (report.schema === conflict) return 'conflict';
    if (report.ok) return report.scope === 'browser' ? 'passed' : 'routes';
    return report.checks.certificate === 'certificate_warning' &&
      Object.entries(report.checks).every(([k, code]) => k === 'certificate' || code === 'ok')
      ? 'warning' : 'failed';
  }

  return {parse, restore, compare, status};
})();
