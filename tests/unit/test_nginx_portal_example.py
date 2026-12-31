"""Static configuration contract; deployment still requires nginx -t."""
from pathlib import Path


def test_student_activation_does_not_consume_smaller_instructor_upload_burst():
    config = (Path(__file__).resolve().parents[2] / "config/nginx-autograde-portal.conf.example").read_text()
    preamble, web, api = config.split("server {")
    assert "limit_req_zone $binary_remote_addr zone=portal_faculty:2m rate=10r/s;" in preamble
    assert "limit_req_zone $binary_remote_addr zone=portal_web:10m rate=10r/s;" in preamble
    assert "portal_faculty" not in api
    blocks = web.split("location ")[1:]
    faculty = [block for block in blocks if "zone=portal_faculty " in block]
    assert faculty and all("/instructor/" in block.split("{")[0] for block in faculty)
    assert all("limit_req zone=portal_faculty burst=20 nodelay;" in block for block in faculty)
    assert "limit_req zone=portal_web burst=20 " not in web
    for suffix in ("assignments/import", "assignments/import-term", "gradebook/import",
                   "registrations/(?:google-)?roster", "extensions"):
        assert any("/instructor/" + suffix + "$ {" in block for block in faculty)
    login = web.split("location = /student/api/login {")[1].split("}", 1)[0]
    assert "limit_req zone=portal_web burst=100 nodelay;" in login
    assert "limit_req zone=portal_signin burst=64 delay=4;" in login


def test_portal_referrer_override_is_web_only():
    config = (Path(__file__).resolve().parents[2]
              / "config/nginx-autograde-portal.conf.example").read_text()
    web, api = config.split("server {")[1:]
    assert "listen 20010 ssl;" in web
    assert "proxy_pass http://127.0.0.1:18081;" in web
    assert web.count("proxy_hide_header Referrer-Policy;") == 1
    policy = 'add_header Referrer-Policy "same-origin" always;'
    assert web.count(policy) == 2
    assert policy in web.split("    location ", 1)[0]
    assert policy in web.split("location @practice_draft_busy {",1)[1].split("\n    }",1)[0]
    assert "listen 20000 ssl;" in api
    assert "proxy_pass http://127.0.0.1:18080;" in api
    assert "Referrer-Policy" not in api
    assert "proxy_set_header Origin" not in config
    assert "proxy_hide_header Content-Security-Policy" not in config
    stream = web.split('location ~ ^/instructor/api/v1/courses/[a-z0-9_-]+/classroom/events$ {')[1].split('}', 1)[0]
    assert 'proxy_pass http://127.0.0.1:18081;' in stream
    assert 'proxy_http_version 1.1;' in stream
    assert 'proxy_buffering off;' in stream
    assert 'proxy_cache off;' in stream
    assert 'proxy_read_timeout 45s;' in stream
    assert 'proxy_intercept_errors off;' in stream
    assert '/classroom/events' not in api


def test_document_and_report_forms_have_scoped_unicode_body_limit():
    config = (Path(__file__).resolve().parents[2]
              / "config/nginx-autograde-portal.conf.example").read_text()
    web, api = config.split("server {")[1:]
    prefix, editor = web.split(
        "location ~ ^/courses/[a-z0-9_-]+/instructor/assignments/[A-Za-z0-9_-]+/(?:document|reports)$ {"
    )
    editor, rest = editor.split("}", 1)
    assert "client_max_body_size 64k;" in prefix
    assert "client_max_body_size 256k;" in editor
    assert "proxy_request_buffering off;" in editor
    assert "proxy_pass http://127.0.0.1:18081;" in editor
    assert "proxy_set_header Host $http_host;" in editor
    assert "proxy_set_header X-Forwarded-Proto https;" in editor
    assert "client_max_body_size" not in rest
    assert "document|reports" not in api


def test_exam_pdf_limit_is_scoped_to_authenticated_upload_only():
    config = (Path(__file__).resolve().parents[2]
              / "config/nginx-autograde-portal.conf.example").read_text()
    web, api = config.split("server {")[1:]
    prefix, location = web.split(
        "location ~ ^/courses/[a-z0-9_-]+/instructor/exam-papers/ep_[A-Za-z0-9_-]+/upload$ {"
    )
    location = location.split('}', 1)[0]
    assert 'client_max_body_size 64k;' in prefix
    assert 'client_max_body_size 11m;' in location
    assert 'proxy_request_buffering off;' in location
    assert 'proxy_pass http://127.0.0.1:18081;' in location
    assert 'exam-papers' not in api


def test_individual_material_upload_limits_do_not_publish_private_storage():
    config = (Path(__file__).resolve().parents[2]
              / "config/nginx-autograde-portal.conf.example").read_text()
    web, api = config.split("server {")[1:]
    for suffix, limit in [('upload', '26m'), ('upload-batch', '101m')]:
        location = web.split(f'location ~ ^/courses/[a-z0-9_-]+/instructor/materials/mat_[A-Za-z0-9_-]+/{suffix}$ {{')[1].split('}', 1)[0]
        assert f'client_max_body_size {limit};' in location
        assert 'proxy_request_buffering off;' in location
        assert 'proxy_pass http://127.0.0.1:18081;' in location
        assert 'access_log off;' in location
    assert 'client_max_body_size 64k;' in web
    assert '/materials/' not in api
    assert 'alias ' not in config


def test_content_upload_limit_is_private_and_scoped():
    config = (Path(__file__).resolve().parents[2]
              / "config/nginx-autograde-portal.conf.example").read_text()
    web, api = config.split("server {")[1:]
    location = web.split('location ~ ^/courses/[a-z0-9_-]+/instructor/content/cc_[0-9a-f]+/upload$ {')[1].split('}', 1)[0]
    assert 'client_max_body_size 26m;' in location
    assert 'proxy_request_buffering off;' in location
    assert 'proxy_pass http://127.0.0.1:18081;' in location
    assert 'access_log off;' in location
    assert 'client_max_body_size 64k;' in web
    assert '/content/' not in api
    assert 'alias ' not in config


def test_vsix_upload_limit_does_not_enlarge_general_or_student_api_bodies():
    root = Path(__file__).resolve().parents[2]
    route = 'location ~ ^/courses/[a-z0-9_-]+/instructor/extensions$ {'
    portal = (root / 'config/nginx-autograde-portal.conf.example').read_text()
    web, api = portal.split('server {')[1:]
    before, rest = web.split(route)
    location = rest.split('}', 1)[0]
    assert 'client_max_body_size 64k;' in before
    assert 'client_max_body_size 70m;' in location
    assert 'proxy_request_buffering off;' in location
    assert 'proxy_pass http://127.0.0.1:18081;' in location
    assert 'access_log off;' in location
    assert '/instructor/extensions' not in api
    assert 'client_max_body_size 26m;' in api
    pilot = (root / 'config/nginx-autograde-pilot.conf.example').read_text()
    prefix, tail = pilot.split(route)
    location = tail.split('}', 1)[0]
    assert 'client_max_body_size 26m;' in prefix
    assert 'client_max_body_size 70m;' in location
    assert 'proxy_request_buffering off;' in location
    assert 'proxy_pass http://autograde_loopback;' in location
    assert 'alias ' not in portal + pilot


def test_course_read_budget_is_scoped_away_from_credentials_uploads_and_claims():
    import re
    root = Path(__file__).resolve().parents[2] / "config"
    config = (root / "nginx-autograde-portal.conf.example").read_text()
    shell = (root / "nginx-autograde-next.locations.conf.example").read_text()
    assert "limit_req_zone $binary_remote_addr zone=portal_course_reads:2m rate=24r/s;" in config
    assert config.count("limit_req zone=portal_course_reads ") == 1
    course = config.split("location ^~ /student/api/course/ {", 1)[1].split("\n    }", 1)[0]
    parent, drafts, nested = course.split("location ~ ")
    assert 'zone=portal_drafts:' in config and 'zone=portal_drafts ' in drafts
    assert "limit_req zone=portal_course burst=160 nodelay;" in parent
    for upload in (parent, shell.split("location ^~ /student/api/ {")[1].split("}", 1)[0]):
        assert "client_max_body_size 64k;" in upload and "client_body_buffer_size 64k;" in upload
        assert "proxy_buffering off;" in upload and "proxy_cache off;" in upload
    pattern, block = nested.split(" {", 1)
    assert "limit_except GET { deny all; }" in block
    assert "limit_req zone=portal_course_reads burst=160 nodelay;" in block
    assert "proxy_pass http://127.0.0.1:18081;" in block
    path = "/student/api/course/py101-02"
    for suffix in ("", "/assignments/basn_Ab-2", "/submissions/bsub_Ab-2"):
        assert re.fullmatch(pattern, path + suffix)
    for suffix in ("/claims", "/privacy", "/assignments/a/practice.zip", "/assignments/a/submissions",
                   "/materials/search", "/exam-papers/ep_abc/download", "/assignments/a/other",
                   "/assignments/a/practice-draft"):
        assert not re.fullmatch(pattern, path + suffix)


def test_draft_limiter_matches_only_the_draft_api_and_does_not_intercept_upstream_errors():
    import re
    from autograde.python_practice_draft import API

    template = (Path(__file__).resolve().parents[2] / "config/nginx-autograde-portal.conf.example").read_text()
    http, web, api = template.split("\nserver {\n")
    assert "limit_req_zone $binary_remote_addr zone=portal_drafts:2m rate=32r/s;" in http
    assert "portal_drafts" not in api and web.count("limit_req zone=portal_drafts ") == 1
    course = web.split("location ^~ /student/api/course/ {", 1)[1].split("\n    }", 1)[0]
    parent, drafts, reads = course.split("location ~ ")
    assert "proxy_intercept_errors off;" in parent and "portal_drafts" not in reads
    pattern, block = drafts.split(" {", 1)
    route = re.compile(pattern.strip('"'))
    url = "/student/api/course/py101-02/assignments/a-B_01/practice-draft"
    for path in (url, url + "/", url + "/restore", url.replace("py101-02", "a"*97),
                 url.replace("a-B_01", "a"*257), url.replace("a-B_01", "a"*256),
                 url.replace("practice-draft", "submissions"), url.replace("py101-02", "PY101")):
        assert bool(route.fullmatch(path)) == bool(API.fullmatch(path))
    assert "limit_except POST { deny all; }" in block
    assert "error_page 429 = @practice_draft_busy;" in block
    assert "proxy_pass http://127.0.0.1:18081;" in block
    busy = web.split("location @practice_draft_busy {", 1)[1].split("\n    }", 1)[0]
    for directive in ("internal;", "access_log off;", "default_type application/json;",
                      'add_header Retry-After "2" always;', 'add_header Cache-Control "no-store" always;',
                      'add_header Referrer-Policy "same-origin" always;', "return 429 "):
        assert directive in busy
    assert "proxy_pass" not in busy
    assert '"code":"rate_limited"' in busy
