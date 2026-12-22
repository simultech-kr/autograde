from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_next_routes_do_not_intercept_legacy_or_student_api():
    text = (ROOT / "config/nginx-autograde-next.locations.conf.example").read_text()
    assert "location = /app {" in text
    assert "location ^~ /app/ {" in text
    assert "location ^~ /instructor/api/v1/ {" in text
    assert "location /courses" not in text
    assert "location /v1" not in text
    assert "proxy_pass http://127.0.0.1:18082;" in text
    assert "proxy_pass http://127.0.0.1:18081;" in text
    assert "proxy_set_header Origin" not in text
    api = text.split("location ^~ /instructor/api/v1/ {")[1].split("}")[0]
    assert "proxy_request_buffering off;" in api
    assert 'proxy_set_header Authorization "";' not in api
    assert 'proxy_set_header Cookie "";' not in api
    assert "proxy_intercept_errors off;" in api
    # This ^~ prefix overrides the dedicated portal SSE regex location.
    assert "proxy_http_version 1.1;" in api
    assert "proxy_buffering off;" in api
    assert "proxy_cache off;" in api
    assert "proxy_read_timeout 45s;" in api
    assert 'error_log /dev/null crit;' in api
    assert text.count('error_log /dev/null crit;') == 8
    student = text.split('location ^~ /student/api/ {')[1].split('}')[0]
    assert 'proxy_pass http://127.0.0.1:18081;' in student
    assert 'client_max_body_size 64k;' in student
    assert 'proxy_intercept_errors off;' in student
    assert 'proxy_cache off;' in student
    assert 'proxy_set_header Cookie "";' not in student
    assert 'proxy_set_header Authorization "";' not in student


def test_local_classroom_public_chunks_and_bootstrap_do_not_spend_password_burst():
    conf = (ROOT / "config/nginx-autograde-portal.conf.example").read_text()
    routes = (ROOT / "config/nginx-autograde-next.locations.conf.example").read_text()
    for name in ("portal_assets", "portal_pages", "portal_asset_connections"):
        assert conf.count(f"zone={name}:") == 1
    static = routes.split('location ^~ /app/_next/static/ {')[1].split('\n}')[0]
    assert 'limit_req zone=portal_assets' in static and 'limit_conn portal_asset_connections' in static
    assert 'proxy_set_header Authorization "";' in static and 'proxy_set_header Cookie "";' in static
    assert 'proxy_pass_request_body off;' in static and 'proxy_hide_header Set-Cookie;' in static
    assert 'return 405;' in static and 'error_log /dev/null crit;' in static
    assert "proxy_pass http://127.0.0.1:18082;" in static
    for path in ("bootstrap", "home"):
        block = routes.split(f"location = /student/api/{path} {{")[1].split("\n}")[0]
        assert "limit_req zone=portal_pages" in block and "proxy_cache off" in block
        assert "proxy_pass http://127.0.0.1:18081;" in block and "proxy_set_header Cookie" not in block
    assert "limit_req zone=portal_web burst=100" in routes.split("location ^~ /student/api/ {")[1]
    assert 'limit_req zone=portal_web burst=100' in conf.split("location / {")[1]


def test_fallback_does_not_depend_on_node_and_is_not_a_post_replay():
    text = (ROOT / "config/nginx-autograde-next.locations.conf.example").read_text()
    assert "error_page 502 503 504 =503 @autograde_next_unavailable;" in text
    fallback = text.split("location @autograde_next_unavailable {")[1].split("}")[0]
    assert "return 503" in fallback and 'href="/instructor"' in fallback
    assert 'href="/student"' in fallback
    assert "proxy_pass" not in fallback
    assert 'Cache-Control "no-store"' in fallback


def test_next_include_is_opt_in_and_web_only():
    text = (ROOT / "config/nginx-autograde-portal.conf.example").read_text()
    web, api = text.split("server {")[1:]
    assert "# include /opt/autograde/config/nginx-autograde-next.locations.conf.example;" in web
    assert "nginx-autograde-next" not in api


def test_shared_lab_course_requests_do_not_spend_login_device_or_upload_budgets():
    conf = (ROOT / "config/nginx-autograde-portal.conf.example").read_text()
    routes = (ROOT / "config/nginx-autograde-next.locations.conf.example").read_text()
    preamble, web, api = conf.split("server {")
    assert preamble.count("limit_req_zone $server_name zone=portal_signin:1m rate=8r/s;") == 1
    signin = web.split("location = /student/api/login {")[1].split("\n    }")[0]
    for directive in ("limit_req zone=portal_signin burst=64 delay=4;",
                      "limit_req zone=portal_web burst=100 nodelay;", "proxy_pass http://127.0.0.1:18081;",
                      "proxy_cache off;", "proxy_buffering off;", "access_log off;", "error_log /dev/null crit;"):
        assert directive in signin
    for name, rate in (("web", 10), ("course", 10), ("course_reads", 24), ("api", 20), ("api_reads", 30), ("api_uploads", 20)):
        assert preamble.count(f"limit_req_zone $binary_remote_addr zone=portal_{name}:") == 1
        assert f"rate={rate}r/s;" in preamble.split(f"zone=portal_{name}:")[1].splitlines()[0]
    course = web.split('location ^~ /student/api/course/ {')[1].split('\n    }')[0]
    # Only the three read-only views may bypass the shared submission budget.
    assert course.count('location ') == 1
    course, views = course.split(
        'location ~ ^/student/api/course/[a-z0-9_-]+(?:/(?:assignments|submissions)/[A-Za-z0-9_-]+)?$ {')
    assert 'limit_except GET { deny all; }' in views
    assert 'limit_req zone=portal_course_reads burst=160 nodelay;' in views
    assert views.count("limit_req ") == 1 and course.count("limit_req ") == 1
    assert 'proxy_pass http://127.0.0.1:18081;' in views
    for directive in ('limit_req zone=portal_course burst=160 nodelay;', 'proxy_pass http://127.0.0.1:18081;',
                      'proxy_intercept_errors off;', 'access_log off;', 'error_log /dev/null crit;',
                      'proxy_buffering off;', 'client_max_body_size 64k;', 'proxy_cache off;'):
        assert directive in course
    assert "portal_course" not in routes and "portal_api_reads" not in routes
    claim = web.split("location ~ ^/courses/[a-z0-9_-]+/claims$ {")[1].split("\n    }")[0]
    for directive in ("limit_req zone=portal_course burst=160 nodelay;",
                      "proxy_pass http://127.0.0.1:18081;", "proxy_cache off;",
                      "proxy_buffering off;", "access_log off;", "error_log /dev/null crit;"):
        assert directive in claim
    assert "portal_web" not in claim and "/claims$" not in api
    assert 'limit_req zone=portal_api burst=200 nodelay;' in api.split('location / {')[1]
    assert 'limit_req zone=portal_api_uploads burst=100 nodelay;' in api
    assert 'limit_req zone=portal_api_reads burst=200 nodelay;' in api
    assert 'device-authorizations' not in api and 'assignment-claims' not in api
