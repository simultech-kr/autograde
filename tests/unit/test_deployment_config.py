"""Deployment profiles keep runtime origins, private data and proxy rules aligned."""
import csv
import importlib.util
import io
import json
from pathlib import Path
import re

import pytest

from autograde.pilot_config import PilotConfigError, load_pilot_config
from autograde.pilot_portal_cli import _validate_mode


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("deployment_config", ROOT / "scripts/deploy/deployment_config.py")
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)


@pytest.fixture
def profile(tmp_path):
    return {
        "schema": "autograde.deployment.v1", "deployment": "institution", "platform": "ubuntu",
        "installation_id": "campus-lab", "install_dir": str(tmp_path / "install"),
        "web_url": "https://classroom.school.example", "api_url": "https://api.classroom.school.example",
        "runner_image": "ghcr.io/example/fixed-stdio@sha256:" + "a" * 64,
        "tls_certificate": str(tmp_path / "certs/fullchain.pem"),
        "tls_key": str(tmp_path / "certs/privkey.pem"),
        "allowed_cidrs": ["192.168.50.0/24"],
    }


def test_load_profile_defaults_and_unknown_or_duplicate_fields(tmp_path, profile):
    path = tmp_path / "deployment.json"
    path.write_text(json.dumps(profile))
    normalized = deploy.load_profile(path)
    assert normalized["worker_count"] == 4
    assert normalized["ssh_port"] == 22
    assert normalized["course_keys"] == []
    assert "http_server" not in normalized
    assert "worker_count" not in profile
    assert deploy.validate_profile(normalized) == normalized
    path.write_text(json.dumps({**profile, "admin_password": "must-not-be-in-a-profile"}))
    with pytest.raises(deploy.DeploymentConfigError, match="unsupported"):
        deploy.load_profile(path)
    path.write_text('{"schema":"one","schema":"two"}')
    with pytest.raises(deploy.DeploymentConfigError, match="duplicate"):
        deploy.load_profile(path)


@pytest.mark.parametrize("field,value", [
    ("instructor_assignment_languages", "ruby"),
    ("instructor_assignment_languages", []),
    ("instructor_assignment_languages", None),
    ("http_server", "asgi"),
    ("http_server", "uvicorn-asgi\n"),
    ("http_server", []),
    ("http_server", None),
    ("web_url", "http://classroom.school.example"),
    ("web_url", "https://classroom.school.example/"),
    ("web_url", "https://classroom.school.example/api"),
    ("web_url", "https://classroom.school.example:443"),
    ("web_url", "https://classroom.school.example:18080"),
    ("api_url", "https://api.classroom.school.example:18082"),
    ("web_url", "https://Classroom.school.example"),
    ("web_url", "https://name:password@classroom.school.example"),
    ("web_url", "https://classroom.school.example?secret=value"),
    ("web_url", "https://classroom.school.example#fragment"),
    ("web_url", "https://classroom.school.example:70000"),
    ("web_url", "https://classroom.school.example:0"),
    ("web_url", "https://0.0.0.0"),
    ("web_url", "https://224.0.0.1"),
    ("web_url", "https://999.0.0.1"),
    ("web_url", "https://classroom.school.example\n"),
    ("web_url", "https://example;include.school.example"),
    ("web_url", "https://[::1]"),
    ("installation_id", "campus;include"),
    ("installation_id", "--campus"),
    ("installation_id", "campus\nlab"),
    ("installation_id", "x" * 49),
    ("deployment", []),
    ("platform", {}),
    ("install_dir", "relative/install"),
    ("install_dir", "/"),
    ("install_dir", "/srv/../etc"),
    ("install_dir", "/srv//autograde"),
    ("install_dir", "/srv/autograde/"),
    ("install_dir", "/srv/autograde\ninclude"),
    ("tls_key", "/etc/$secret.pem"),
    ("tls_certificate", '/etc/cert";include.pem'),
    ("tls_key", "/etc/$(command).pem"),
    ("tls_key", "C:\\certs\\key.pem"),
    ("runner_image", "ghcr.io/example/fixed-stdio:latest"),
    ("runner_image", "ghcr.io/example/fixed-stdio@sha256:" + "F" * 64),
    ("runner_image", "ghcr.io/example/fixed-stdio@sha256:" + "a" * 63),
    ("runner_image", "ghcr.io:70000/example/fixed-stdio@sha256:" + "a" * 64),
    ("runner_image", "ghcr.io/example/fixed-stdio@sha256:" + "a" * 64 + ";id"),
    ("worker_count", True), ("worker_count", 0), ("worker_count", 17),
    ("ssh_port", True), ("ssh_port", 0),
    ("course_keys", ["come2201", "come2201"]),
    ("course_keys", ["COME2201"]),
    ("course_keys", ["come2201;all"]),
    ("allowed_cidrs", []),
    ("allowed_cidrs", ["192.168.50.1/24"]),
    ("allowed_cidrs", ["192.168.50.0/24", "192.168.50.0/24"]),
    ("allowed_cidrs", ["0.0.0.0/0"]),
    ("allowed_cidrs", ["::/0"]),
    ("allowed_cidrs", ["224.0.0.0/24"]),
    ("allowed_cidrs", ["192.168.0.0/16;allow all"]),
    ("ssh_target", "ubuntu@school.example"),
])
def test_invalid_profiles_fail_before_rendering(profile, field, value):
    with pytest.raises(deploy.DeploymentConfigError):
        deploy.validate_profile({**profile, field: value})


def test_separate_origins_and_certificate_files_required(profile):
    with pytest.raises(deploy.DeploymentConfigError, match="separate origins"):
        deploy.validate_profile({**profile, "api_url": profile["web_url"]})
    with pytest.raises(deploy.DeploymentConfigError, match="different files"):
        deploy.validate_profile({**profile, "tls_key": profile["tls_certificate"]})


def test_cloud_is_an_ubuntu_target_not_the_workstation_platform(profile):
    cloud = {**profile, "deployment": "cloud", "allowed_cidrs": [], "ssh_target": "ubuntu@grade.example.edu"}
    assert deploy.validate_profile(cloud)["platform"] == "ubuntu"
    for value in (None, "-oProxyCommand=evil", "ubuntu@host;id", "ubuntu@host:2222", "ubuntu@host\ncommand"):
        with pytest.raises(deploy.DeploymentConfigError):
            deploy.validate_profile({**cloud, "ssh_target": value})
    for platform in ("macos", "windows-wsl2"):
        with pytest.raises(deploy.DeploymentConfigError):
            deploy.validate_profile({**cloud, "platform": platform})
    assert deploy.validate_profile({**cloud, "ssh_target": "autograde-staging"})["ssh_target"] == "autograde-staging"


def test_rendered_csv_is_accepted_by_actual_application_and_preserves_private_root(profile):
    profile["course_keys"] = ["come2201", "come3105"]
    destination = Path(profile["install_dir"])
    rendered = deploy.render_installation(profile, ROOT, destination)
    assert not destination.exists(), "rendering is side-effect free"
    destination.mkdir()
    (destination / "pilot.csv").write_text(rendered["pilot.csv"])
    actual = load_pilot_config(destination / "pilot.csv").values
    _validate_mode(actual, isolated=True)
    assert actual["data_root"] == str(destination / "data")
    assert actual["instructor_auth_mode"] == "personal"
    assert actual["grading_runtime"] == "docker"
    assert actual["http_server"] == "builtin-pilot"
    assert actual["instructor_assignment_web_enabled"] is True
    assert actual["instructor_runner_image"] == profile["runner_image"]
    assert actual["roster_bootstrap_mode"] == "web"
    assert actual["seed_pilot_courses"] is False
    assert actual["instructor_next_course_keys"] == ("come2201", "come3105")
    assert actual["instructor_next_results_enabled"] is True
    assert actual["port"] == 18080 and actual["web_port"] == 18081
    assert actual["listen"] == "127.0.0.1"
    ide = json.loads(rendered["ide/institution.json"])
    assert ide["apiUrl"] == actual["public_base_url"]
    assert ide["portalUrl"] == actual["web_public_base_url"]


@pytest.mark.parametrize("deployment", ["institution", "cloud"])
@pytest.mark.parametrize("server", ["builtin-pilot", "uvicorn-asgi"])
def test_installer_preserves_http_server_in_pilot_and_keeps_https_loopback(deployment, server, profile):
    profile.update(deployment=deployment, http_server=server, instructor_assignment_languages="python")
    if deployment == "cloud":
        profile.update(ssh_target="ubuntu@portal.example")
    target = Path(profile["install_dir"])
    rendered = deploy.render_installation(profile, ROOT, target)
    target.mkdir()
    csv = target / "pilot.csv"
    csv.write_text(rendered["pilot.csv"])
    actual = load_pilot_config(csv).values
    assert actual["http_server"] == server
    assert actual["instructor_assignment_languages"] == ("python",)
    assert actual["grading_runtime"] == "docker"
    assert actual["listen"] == "127.0.0.1" and actual["external_access_mode"] == "disabled"
    assert all(actual[k].startswith("https://") for k in ("web_public_base_url", "public_base_url"))


@pytest.mark.parametrize("selection", ["python", "c+cpp", "c+cpp+python"])
def test_installation_preserves_selected_instructor_languages(profile, selection):
    profile["instructor_assignment_languages"] = selection
    destination = Path(profile["install_dir"])
    rendered = deploy.render_installation(profile, ROOT, destination)
    destination.mkdir()
    csv_path = destination / "pilot.csv"
    csv_path.write_text(rendered["pilot.csv"])
    actual = load_pilot_config(csv_path).values
    assert actual["instructor_assignment_languages"] == tuple(selection.split("+"))
    _validate_mode(actual, isolated=True)


def test_fresh_install_does_not_invent_course_allowlist(profile):
    target = Path(profile["install_dir"])
    rendered = deploy.render_installation(profile, ROOT, target)
    csv_values = dict(list(csv.reader(io.StringIO(rendered["pilot.csv"])))[1:])
    assert csv_values["instructor_next_results_enabled"] == "false"
    assert "instructor_next_course_keys" not in csv_values
    target.mkdir()
    config = target / "pilot.csv"
    config.write_text(rendered["pilot.csv"])
    actual = load_pilot_config(config).values
    assert actual["instructor_next_course_keys"] == ()
    assert actual["instructor_next_results_enabled"] is False
    config.write_text(rendered["pilot.csv"].replace(
        "instructor_next_results_enabled,false", "instructor_next_results_enabled,true"))
    with pytest.raises(PilotConfigError, match="explicit course keys"):
        load_pilot_config(config)


@pytest.mark.parametrize("example", [
    "institution-ubuntu", "institution-macos", "institution-windows-wsl2", "cloud-ubuntu",
])
def test_first_install_examples_load_before_any_course_exists(example, tmp_path):
    path = ROOT / "config/deployment" / (example + ".example.json")
    profile = json.loads(path.read_text())
    assert profile["course_keys"] == []
    profile["runner_image"] = profile["runner_image"].replace("REPLACE_WITH_64_HEXADECIMAL_DIGEST", "a" * 64)
    profile["install_dir"] = str(tmp_path)
    rendered = deploy.render_installation(profile, ROOT, tmp_path)
    target = tmp_path / "pilot.csv"
    target.write_text(rendered["pilot.csv"])
    values = load_pilot_config(target).values
    _validate_mode(values, isolated=True)
    assert values["instructor_next_results_enabled"] is False
    assert values["instructor_next_course_keys"] == ()
    assert values["seed_pilot_courses"] is False
    assert values["instructor_assignment_web_enabled"] is True
    assert values["instructor_auth_mode"] == "personal"
    assert values["grading_runtime"] == "docker"
    assert values["http_server"] == profile["http_server"] == "builtin-pilot"
    assert values["instructor_runner_image"] == profile["runner_image"]


def test_proxy_preserves_upload_limits_cookies_and_event_streaming(profile):
    rendered = deploy.render_installation(profile, ROOT, Path(profile["install_dir"]))
    proxy, next_routes = rendered["config/nginx.conf"], rendered["config/nginx-next.locations.conf"]
    assert proxy.count("listen 443 ssl;") == 2
    assert "listen 20000" not in proxy and "listen 20010" not in proxy
    assert proxy.count("limit_except GET { deny all; }") == 1
    assert proxy.replace("limit_except GET { deny all; }", "").count("deny all;") == 2
    assert proxy.count("allow 192.168.50.0/24;") == 2
    assert proxy.count("allow 127.0.0.1/32;") == 2
    assert 'include "' + profile["install_dir"] + '/config/nginx-next.locations.conf";' in proxy
    assert proxy.count("nginx-next.locations.conf") == 1
    for size in ("2m", "6m", "1100k", "11m", "26m", "65m", "101m", "70m", "256k"):
        assert "client_max_body_size " + size + ";" in proxy
    assert "proxy_set_header Origin" not in proxy + next_routes
    assert "proxy_set_header Host $http_host;" in proxy
    assert "proxy_hide_header Referrer-Policy;" in proxy
    assert 'add_header Referrer-Policy "same-origin" always;' in proxy
    assert 'proxy_set_header Authorization "";' in next_routes
    assert 'proxy_set_header Cookie "";' in next_routes
    instructor_api = next_routes.split("location ^~ /instructor/api/v1/ {")[1].split("}")[0]
    assert "proxy_buffering off;" in instructor_api
    assert "proxy_intercept_errors off;" in instructor_api
    assert 'proxy_set_header Cookie "";' not in instructor_api
    assert 'proxy_set_header Authorization "";' not in instructor_api
    assert "daemon " not in proxy
    assert re_user(proxy) != "root"


def re_user(text):
    return next(line.split()[1].rstrip(";") for line in text.splitlines() if line.startswith("user "))


def test_generated_proxy_upload_and_private_export_routes_are_scoped(profile):
    config = deploy.render_installation(profile, ROOT, Path(profile["install_dir"]))["config/nginx.conf"]
    web, api = config.split("\nserver {\n")[1:]

    def selected(server, path):
        matches = [block for pattern, block in re.findall(r'location ~ (\S+) \{([^}]+)\}', server)
                   if re.fullmatch(pattern, path)]
        assert len(matches) <= 1
        return matches[0] if matches else server.split('location / {', 1)[1].split('}', 1)[0]

    for server in (web, api):
        defaults = server.split('location ', 1)[0]
        assert "proxy_max_temp_file_size 0;" in defaults and "proxy_cache off;" in defaults
    base = '/courses/py_101-a/instructor'
    imported = selected(web, base + '/assignments/import')
    assert 'client_max_body_size 26m;' in imported
    assert 'proxy_request_buffering off;' in imported and 'access_log off;' in imported
    assert 'proxy_pass http://127.0.0.1:18081;' in imported
    assert 'proxy_set_header Cookie' not in imported and 'proxy_set_header Authorization' not in imported
    assert 'proxy_set_header Origin' not in imported
    assert 'assignments/import' not in api
    term = selected(web, base + '/assignments/import-term')
    assert 'client_max_body_size 65m;' in term and config.count('client_max_body_size 65m;') == 1
    assert 'proxy_request_buffering off;' in term and 'access_log off;' in term
    assert 'proxy_pass http://127.0.0.1:18081;' in term and 'limit_req zone=portal_web ' in term
    assert 'proxy_read_timeout 120s;' in term and 'proxy_send_timeout 120s;' in term
    assert all('proxy_set_header ' + field not in term for field in ('Cookie', 'Authorization', 'Origin'))
    assert web.index('assignments/import-term$') < web.index('assignments/import$') < web.index('location / {')
    for suffix in ('/drafts', '/drafts/agd_x-y', '/drafts/agd_x-y/python-code/starter',
                   '/drafts/agd_x-y/python-code/grading', '/assignments/assignment-1/document'):
        match = selected(web, base + suffix)
        assert 'client_max_body_size 256k;' in match and 'proxy_request_buffering off;' in match
        assert 'proxy_pass http://127.0.0.1:18081;' in match
        assert 'access_log off;' in match
    for suffix in ('/drafts/d_one/uploads/starter', '/drafts/d_one/grading-template', '/gradebook/import'):
        assert 'client_max_body_size 6m;' in selected(web, base + suffix)
    for suffix in ('/assignments', '/assignments/import/', '/assignments/import-more',
                   '/assignments/import-term/', '/assignments/import-term-x', '/assignments/import-term/receipts/abc',
                   '/drafts/d_one/checks', '/drafts/d_one/publish', '/drafts/d_one/python-code/unknown',
                   '/drafts/d_one/python-code/grading/unknown', '/semester-results'):
        match = selected(web, base + suffix)
        assert 'client_max_body_size' not in match and 'proxy_read_timeout 30s;' in match
    for suffix in ('/semester-results/grades.csv', '/semester-results/submissions.zip',
                   '/assignments/a_one/downloads/submissions-latest.zip', '/drafts/d_one/downloads/submissions-all.zip'):
        match = selected(web, base + suffix)
        assert 'proxy_read_timeout 120s;' in match and 'proxy_buffering off;' in match
        assert 'proxy_pass http://127.0.0.1:18081;' in match and 'access_log off;' in match
        assert 'proxy_set_header Cookie' not in match and 'proxy_set_header Authorization' not in match
        assert 'limit_req zone=portal_web' in match
    for suffix in ('submissions', 'learning-checkpoints'):
        match = selected(api, '/v1/assignments/basn_x.0-1/' + suffix)
        assert 'proxy_request_buffering off;' in match and 'proxy_pass http://127.0.0.1:18080;' in match
        assert 'proxy_read_timeout 120s;' in match and 'limit_req zone=portal_api' in match
        assert 'proxy_set_header Idempotency-Key' not in match
    assert 'proxy_request_buffering off;' not in selected(api, '/v1/device-authorizations')


def test_same_hostname_different_public_ports_is_supported(profile):
    updated = {**profile, "web_url": "https://grade.school.example:20010", "api_url": "https://grade.school.example:20000"}
    rendered = deploy.render_installation(updated, ROOT, Path(profile["install_dir"]))
    proxy = rendered["config/nginx.conf"]
    assert "listen 20010 ssl;" in proxy
    assert "listen 20000 ssl;" in proxy
    assert proxy.count("server_name grade.school.example;") == 2
    assert rendered["config/DNS-records.txt"].count("grade.school.example  A") == 1


def test_cloud_network_and_mac_paths_are_rendered_without_shell_expansion(profile):
    updated = {**profile, "deployment": "cloud", "allowed_cidrs": [], "ssh_target": "ubuntu@grade.example.edu"}
    cloud = deploy.render_installation(updated, ROOT, Path(profile["install_dir"]))
    proxy = cloud["config/nginx.conf"]
    assert proxy.count("limit_except GET { deny all; }") == 1
    assert "deny all;" not in proxy.replace("limit_except GET { deny all; }", "")
    assert "authoritative DNS" in cloud["config/DNS-records.txt"]
    mac = {**profile, "platform": "macos", "install_dir": "/Users/교수/Autograde Server", "tls_key": "/Users/교수/Server Certificates/key.pem"}
    generated = deploy.render_installation(mac, ROOT, Path(mac["install_dir"]))
    assert 'pid "/Users/교수/Autograde Server/run/nginx.pid";' in generated["config/nginx.conf"]
    assert 'ssl_certificate_key "/Users/교수/Server Certificates/key.pem";' in generated["config/nginx.conf"]


def test_render_does_not_allow_profile_directory_substitution(profile, tmp_path):
    with pytest.raises(deploy.DeploymentConfigError, match="match"):
        deploy.render_installation(profile, ROOT, tmp_path / "other")


def test_profile_file_limits_and_symlinks(tmp_path, profile):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(profile))
    link = tmp_path / "link.json"
    link.symlink_to(path)
    with pytest.raises(deploy.DeploymentConfigError):
        deploy.load_profile(link)
    path.write_bytes(b"x" * (deploy.MAX_PROFILE_BYTES + 1))
    with pytest.raises(deploy.DeploymentConfigError):
        deploy.load_profile(path)
    path.write_bytes(b"\xff")
    with pytest.raises(deploy.DeploymentConfigError):
        deploy.load_profile(path)


def test_changed_proxy_template_fails_instead_of_silently_dropping_auth_rules(profile, tmp_path):
    source = tmp_path / "source"
    (source / "config").mkdir(parents=True)
    for filename in ("nginx-autograde-portal.conf.example", "nginx-autograde-next.locations.conf.example"):
        contents = (ROOT / "config" / filename).read_text()
        if "portal" in filename:
            contents = contents.replace("listen 20010 ssl;", "listen 20011 ssl;")
        (source / "config" / filename).write_text(contents)
    with pytest.raises(deploy.DeploymentConfigError, match="template changed"):
        deploy.render_installation(profile, source, Path(profile["install_dir"]))
