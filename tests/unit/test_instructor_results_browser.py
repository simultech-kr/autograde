"""Deterministic browser-state tests without a browser or a network connection."""
import base64
import hashlib
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from autograde.instructor_results_browser import SCRIPT, SCRIPT_CSP, SCRIPT_HASH, SCRIPT_TAG


def test_results_script_has_exact_hash_authorization():
    assert SCRIPT_HASH == base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
    assert SCRIPT_CSP == f"; script-src 'sha256-{SCRIPT_HASH}'; connect-src 'self'"
    assert SCRIPT_TAG == '<script data-instructor-results-enhancement>' + SCRIPT + '</script>'


def test_results_browser_state_machine():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js is required for the deterministic JavaScript behavior checks')
    script = Path(__file__).resolve().parents[2] / 'scripts' / 'check_instructor_results_browser.cjs'
    result = subprocess.run([node, str(script)], input=SCRIPT, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'live results behavior scenarios passed' in result.stdout
    assignment_scenarios = re.search(r'(\d+) assignment filter scenarios passed', result.stdout)
    assert assignment_scenarios and int(assignment_scenarios[1]) >= 8, result.stdout


def test_classic_feedback_bookmark_and_live_acknowledgment():
    node = shutil.which('node')
    web = Path(__file__).resolve().parents[2] / 'web'
    if not node or not (web / 'node_modules/jsdom').is_dir():
        pytest.skip('Node.js and web dependencies are required for the classic feedback filter test')
    check = r"""
const {JSDOM} = require('jsdom');
const assert = require('node:assert/strict');
const source = require('node:fs').readFileSync(0, 'utf8');
const rows = state => `
  <section data-result-assignment-summary data-assignment-id="a" data-assignment-label="A"></section>
  <section data-result-assignment-summary data-assignment-id="b" data-assignment-label="B"></section>
  <p data-results-selection></p>
  <div data-result-key="first" data-assignment-id="a"><a data-guidance="${state}">First</a></div>
  <div data-result-key="second" data-assignment-id="a"><a data-guidance="write">Second</a></div>
  <div data-result-key="third" data-assignment-id="b"><a data-guidance="pending">Third</a></div>
  <p data-results-empty-filter hidden></p>`;
const {window} = new JSDOM(`
  <main data-live-results="/courses/one/instructor/submissions/live" data-course-key="one">
    <a data-results-refresh></a><button data-results-toggle></button>
    <select data-results-assignment></select>
    <select data-results-filter><option value="all">All</option><option value="guidance_pending">Pending</option>
      <option value="published">Published</option></select>
    <p data-results-message></p><time data-results-time></time>
    <div data-results-content>${rows('pending')}</div>
  </main>`, {pretendToBeVisual:true, runScripts:'outside-only',
  url:'https://school.example/courses/one/instructor/submissions?legacy=1&assignment_id=a&status=guidance_pending'});
const find = selector => window.document.querySelector(selector);
const visible = () => [...window.document.querySelectorAll('[data-result-key]')].filter(row => !row.hidden)
  .map(row => row.dataset.resultKey);
window.scrollTo = () => {};
window.fetch = async () => ({ok:true, status:200, json:async () => ({
  course_key:'one', html:rows('confirmed'), generated_at:'2026-10-01T01:01:01Z'})});
(async () => {
  window.eval(source);
  await new Promise(resolve => window.addEventListener('pageshow', resolve, {once:true}));
  const filter = find('[data-results-filter]');
  assert.equal(filter.value, 'guidance_pending');
  assert.deepEqual(visible(), ['first']);
  assert.match(find('[data-results-selection]').textContent, /이미 읽었을 수 있습니다/);
  const refresh = find('[data-results-refresh]');
  const params = new URL(refresh.href).searchParams;
  assert.equal(params.get('legacy'), '1');
  assert.equal(params.get('status'), 'guidance_pending');
  assert.equal(params.has('result_view'), false);
  refresh.click();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(visible(), []);
  assert.equal(find('[data-results-empty-filter]').hidden, false);
  filter.value = 'published'; filter.dispatchEvent(new window.Event('change'));
  assert.equal(new URL(refresh.href).searchParams.get('status'), 'published');
  assert.equal(new URL(refresh.href).searchParams.has('result_view'), false);
  filter.value = 'all'; filter.dispatchEvent(new window.Event('change'));
  assert.deepEqual(visible(), ['first','second']);
  assert.equal(new URL(refresh.href).searchParams.has('status'), false);
})().finally(() => window.close());
"""
    result = subprocess.run([node, '-e', check], input=SCRIPT, text=True, cwd=web,
                            capture_output=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
