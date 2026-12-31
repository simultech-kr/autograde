"""Anonymous portal checks. Only connect to the configured origin, never replay cookies.

A single end-to-end deadline covers DNS, TLS, response bodies and both pages'
shared Next assets. No HTML, cookies, server addresses or errors leave this module.
"""
from __future__ import annotations

from dataclasses import replace
from html.parser import HTMLParser
import http.client
from http.cookies import SimpleCookie, CookieError
import json
import re
import socket
import ssl
import threading
import time

from . import operations_probe as transport


CHECKS = ('instructor_portal', 'student_portal', 'instructor_login', 'student_bootstrap',
          'javascript', 'stylesheet')
ROUTES = {
    'instructor_portal': '/app', 'student_portal': '/app/student',
    'instructor_login': '/instructor/login', 'student_bootstrap': '/student/api/bootstrap',
}
_MEDIA = {'html': ('text/html',), 'json': ('application/json',),
          'js': ('application/javascript', 'text/javascript'), 'css': ('text/css',)}
_PATH = re.compile(r'/app/_next/static/(?:[A-Za-z0-9_~-][A-Za-z0-9._~-]*/)*'
                   r'[A-Za-z0-9_~-][A-Za-z0-9._~-]*\.(js|css)')
_PAGE = re.compile(r'/app/_next/static/chunks/app/(student/)?page-[0-9a-f]+\.js')
_SLOTS = threading.BoundedSemaphore(2)
_MAX_ASSETS = 32
_STATUS = {401: 'unauthorized', 403: 'unauthorized', 404: 'not_found',
           429: 'rate_limited', 502: 'service_unavailable', 503: 'service_unavailable', 504: 'service_unavailable'}


class _PortalJob(transport._Job):
    """Keep only finite codes in a separate snapshot while the worker may be blocked."""

    _interrupted: dict | None = None

    def begin(self, key, results):
        with self.lock:
            self.remaining()
            # Publish a whole stage at once. A partial set of assets cannot pass.
            self._interrupted = {**results, key: 'timeout'}

    def timed_out(self):
        with self.lock:
            # No stage identified, e.g. worker did not start before the deadline.
            if self._interrupted is None:
                return dict.fromkeys(CHECKS, 'timeout')
            return self._interrupted.copy()


def _origin(value):
    if not isinstance(value, str):
        raise ValueError
    origin = transport._target(value.removesuffix('/') + '/readyz', 'ready')
    if origin.scheme != 'https' and origin.host not in {'127.0.0.1', '::1', 'localhost'}:
        raise ValueError
    return origin


def _get(job, path, kind, limit):
    """No redirects, proxies, credentials, compression or unbounded reads."""
    job.remaining()
    job.target = replace(job.target, path=path)
    conn = transport._Connection(job)
    try:
        conn.request('GET', path, headers={'Accept': ', '.join(_MEDIA[kind]), 'Connection': 'close',
                                           'User-Agent': 'Autograde-Portal-Readiness/1'})
        with conn.getresponse() as response:
            job.remaining()
            status = response.status
            if 300 <= status < 400:
                return 'redirect'
            if status != 200:
                return _STATUS.get(status, 'http_error')
            headers = response.headers
            if (len(headers.get_all('Content-Type', [])) != 1 or headers.get_content_type() not in _MEDIA[kind]
                    or response.getheader('Content-Encoding', 'identity').strip().lower() != 'identity'):
                return 'wrong_content'
            length = response.getheader('Content-Length')
            if (length is not None and (not re.fullmatch(r'[0-9]{1,9}', length)
                                         or int(length) > limit or response.getheader('Transfer-Encoding'))):
                return 'invalid_response'
            body = response.read(limit + 1)
            job.remaining()
            if (not body or len(body) > limit or (length is not None and len(body) != int(length))):
                return 'invalid_response'
            return headers, body
    except transport._InvalidTarget:
        return 'invalid_target'
    except ssl.SSLError:
        return 'tls_error'
    except socket.gaierror:
        return 'dns_error'
    except TimeoutError:
        return 'timeout'
    except (OSError, http.client.HTTPException, ValueError):
        return 'connection_error'
    finally:
        conn.close()


def _cookie(headers, secure, name, path, same_site):
    if not any(part.strip().lower() == 'no-store' for value in headers.get_all('Cache-Control', [])
               for part in value.split(',')):
        return 'cache_policy'
    matches = []
    for raw in headers.get_all('Set-Cookie', []):
        key = raw.partition('=')[0].strip()
        if name == 'autograde_instructor_entry' and key == 'autograde_instructor_session':
            return 'cookie_policy'
        if key == name:
            item = SimpleCookie()
            item.load(raw)
            matches.append(item.get(name))
    if len(matches) != 1 or not matches[0]:
        return 'cookie_policy'
    item = matches[0]
    if (not item.value or item['domain'] or item['path'] != path or item['max-age'] != '600'
            or item['httponly'] is not True or (secure and item['secure'] is not True)
            or item['samesite'].lower() != same_site):
        return 'cookie_policy'
    return 'ok'


def _bootstrap(headers, body, secure, api):
    obj = json.loads(body.decode(), object_pairs_hook=transport._json_object,
                     parse_constant=transport._reject_constant)
    row = obj.get('result') if isinstance(obj, dict) and obj.get('ok') is True else None
    if (not isinstance(row, dict) or row.get('authenticated') is not False or row.get('courses') != []
            or 'student' not in row or row['student'] is not None
            or not isinstance(row.get('csrf'), str) or not row['csrf'].strip()):
        return 'invalid_response'
    try:
        if _origin(row.get('api_base_url')) != api:
            return 'api_mismatch'
    except ValueError:
        return 'api_mismatch'
    return _cookie(headers, secure, 'autograde_member_entry', '/student', 'lax')


class _Shell(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = {}
        self.required = set()
        self.unsafe = False
        self.skip_link = False

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            link = dict(attrs)
            if link.get('href') == '#main' and 'skip-link' in (link.get('class') or '').split():
                self.skip_link = True
            return
        if self.unsafe or tag not in ('base', 'script', 'link'):
            return
        fields = dict(attrs)
        if tag == 'base' or len(fields) != len(attrs):
            self.unsafe = True
            return
        rel = (fields.get('rel') or '').lower().split()
        required = True
        if tag == 'script' and 'src' in fields:
            key, kind = 'src', 'js'
        elif tag == 'link' and 'stylesheet' in rel:
            key, kind = 'href', 'css'
        elif tag == 'link' and 'preload' in rel and fields.get('as') in ('style', 'script'):
            key, kind, required = 'href', 'js' if fields['as'] == 'script' else 'css', False
        else:
            return
        path = fields.get(key) or ''
        match = _PATH.fullmatch(path) if len(path) <= 512 else None
        if not match or match[1] != kind or (path not in self.paths and len(self.paths) >= _MAX_ASSETS):
            self.unsafe = True
            return
        self.paths[path] = kind
        if required:
            self.required.add(path)


def _assets(job, pages, results):
    paths = {}
    for page in pages.values():
        paths.update(page.paths)
    if len(paths) > _MAX_ASSETS:
        results.update(javascript='unsafe_asset', stylesheet='unsafe_asset')
        return
    budget = 8 << 20
    for key, kind in (('stylesheet', 'css'), ('javascript', 'js')):
        job.begin(key, results)
        if any(not any(page.paths[path] == kind for path in page.required) for page in pages.values()):
            results[key] = 'missing_asset'
            continue
        if kind == 'js':
            for role, page in pages.items():
                entries = [match[1] for path in page.required if (match := _PAGE.fullmatch(path))]
                if entries != (['student/'] if role == 'student_portal' else [None]):
                    results[key] = 'stale_bundle'
                    break
            if results[key] == 'stale_bundle':
                continue
        for path, media in paths.items():
            if kind != media:
                continue
            reply = _get(job, path, kind, min(2 << 20, budget))
            if isinstance(reply, str):
                results[key] = reply
                break
            _, content = reply
            budget -= len(content)
            content = content.removeprefix(b'\xef\xbb\xbf').lstrip()
            if not content or content.startswith(b'<'):
                results[key] = 'wrong_content'
                break
            match = _PAGE.fullmatch(path)
            if match:
                # The older student bundle still had practice and receipt actions
                # but did not implement the course tabs of the .47 portal.
                markers = (b'practice-open', b'web-receipt-lookup', b'courseTabs') if match[1] else (b'auth-entry',)
                if not all(marker in content for marker in markers):
                    results[key] = 'stale_bundle'
                    break
        else:
            # A missing page can conceal further assets, even if all visible ones work.
            if len(pages) == 2:
                results[key] = 'ok'


def _inspect(job, api):
    secure = job.target.scheme == 'https'
    results = dict.fromkeys(CHECKS, 'not_checked')
    pages = {}
    for key, path in ROUTES.items():
        job.begin(key, results)
        html = key in ('instructor_portal', 'student_portal')
        response = _get(job, path, 'json' if key == 'student_bootstrap' else 'html', (512 if html else 64) << 10)
        if isinstance(response, str):
            results[key] = response
            continue
        headers, body = response
        try:
            if html:
                title = '학생 포털' if key == 'student_portal' else '교수자 포털'
                if f'<title>{title} | Autograde</title>'.encode() not in body:
                    results[key] = 'wrong_page'
                    continue
                parsed = _Shell()
                parsed.feed(body.decode())
                parsed.close()
                if parsed.unsafe:
                    results[key] = 'unsafe_asset'
                    continue
                if not parsed.skip_link:
                    results[key] = 'stale_bundle'
                    continue
                pages[key] = parsed
                results[key] = 'ok'
            elif key == 'instructor_login':
                if (b'action="/instructor/login"' not in body or
                        not all(f'name="{n}"'.encode() in body for n in ('csrf', 'username', 'password', 'factor'))):
                    results[key] = 'wrong_page'
                    continue
                results[key] = _cookie(headers, secure, 'autograde_instructor_entry', '/instructor/login', 'strict')
            else:
                results[key] = _bootstrap(headers, body, secure, api)
        except (AssertionError, ValueError, UnicodeError, CookieError, RecursionError):
            results[key] = 'invalid_response'
    if pages:
        _assets(job, pages, results)
    return results


def inspect_portal(web_origin, api_origin, *, timeout=8.0):
    """Report just six finite codes, with a wall clock limit even if resolution stalls."""
    try:
        if isinstance(timeout, bool) or not isinstance(timeout, (float, int)) or not 0 < timeout <= 15:
            raise ValueError
        job = _PortalJob(_origin(web_origin), 'portal', time.monotonic() + timeout)
        api = _origin(api_origin)
    except ValueError:
        return dict.fromkeys(CHECKS, 'invalid_target')

    def check():
        try:
            result = _inspect(job, api)
            job.remaining()
            job.result = result
        except TimeoutError:
            job.result = job.timed_out()
        except Exception:
            job.result = dict.fromkeys(CHECKS, 'invalid_response')
        finally:
            _SLOTS.release()
            job.done.set()

    if not _SLOTS.acquire(blocking=False):
        return dict.fromkeys(CHECKS, 'timeout')
    try:
        threading.Thread(target=check, name='autograde-portal-probe', daemon=True).start()
    except RuntimeError:
        _SLOTS.release()
        return dict.fromkeys(CHECKS, 'connection_error')
    if not job.done.wait(max(0, job.deadline - time.monotonic())):
        job.cancel()
        return job.timed_out()
    return job.result
