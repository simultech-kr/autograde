"""Local, synthetic HTTP bridge for browser/WebRTC acceptance with a lab TURN.

Use the repository test venv. Supply a screen sharing policy for come3105 and a
new ready-file in a private directory. The proxy simulates the TLS ingress, and
only forwards classroom endpoints of the isolated throwaway database.
"""
import argparse
from contextlib import ExitStack, contextmanager, closing
import hmac
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tests/integration')]
from autograde.classroom_screen_share import ScreenSharing, SharePolicy, STUDENT_PATH
from autograde.instructor_identity import InstructorIdentityStore
from test_classroom_live_flow import report
from test_course_portal import claim, connect, portal, cookie, WEB
from test_instructor_browser_auth import login, PASSWORD
from test_instructor_web_api import api, read

BASE = '/instructor/api/v1/courses/come3105/classroom'
READS = {'/instructor/api/v1/classroom/bootstrap', BASE, BASE+'/events', BASE+'/students/20260001'}
TEACHER = BASE + '/students/20260001/screen-share'


def serve(policy, ready_file, directory, client_platform='macos'):
    os_name = {'macos': 'macos', 'windows': 'windows', 'wslg': 'linux', 'linux': 'linux'}[client_platform]
    client_id = f'synthetic-{client_platform}-001'
    seat = {'client_session_id': client_id, 'environment': {'os': os_name, 'remote_name': 'none', 'ide': 'autograde'}}
    with ExitStack() as resources:
        env = resources.enter_context(contextmanager(portal.__wrapped__)(directory))
        bundle = api.__wrapped__(env)
        web, ide = env[:2]
        _, student_session = connect(ide, claim(web, "come3105"))
        token = student_session["access_token"]
        assert report(bundle,token,'workspace_opened',1,**seat)[0] == 200
        identity = InstructorIdentityStore(directory/'identity.sqlite3',browser_auth=True)
        identity.initialize()
        identity.create('teacher','테스트 교수자','instructor',PASSWORD)
        identity.set_grant('teacher','come3105',allowed=True)
        bundle[1].identities = identity
        share = ScreenSharing(policy)
        web.screen_sharing = ide.screen_sharing = bundle[1].screen_sharing = share
        status, headers, _ = login(web)
        assert status == 303
        session = cookie(headers)
        status, _, boot = read(bundle,'/instructor/api/v1/classroom/bootstrap',authorization=None,session=session)
        assert status == 200
        local_key = secrets.token_urlsafe(32)
        stop = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def forward(self):
                if not hmac.compare_digest(self.headers.get('X-Autograde-Fixture-Key','').encode(),local_key.encode()):
                    self.send_error(403)
                    return
                path = urlsplit(self.path).path
                if self.command == 'GET' and path in READS or self.command == 'POST' and path == TEACHER:
                    server, auth = web, {'Cookie':session, 'Origin':WEB}
                elif self.command == 'POST' and path == STUDENT_PATH:
                    server, auth = ide, {'Authorization':'Bearer ' + token}
                else:
                    self.send_error(404)
                    return
                length = self.headers.get('Content-Length','0')
                if not re.fullmatch('[0-9]{1,5}',length) or int(length)>32768:
                    self.send_error(413)
                    return
                data = self.rfile.read(int(length))
                auth.update({'Content-Type':'application/json','X-Real-IP':str(policy.relay),
                             'X-Forwarded-Proto':'https','X-Autograde-Lan-Proxy':policy.proxy_secret.decode()})
                with closing(http.client.HTTPConnection(*server.server_address[:2],timeout=40)) as dest:
                    dest.request(self.command,self.path,body=data or None,headers=auth)
                    response = dest.getresponse()
                    self.send_response(response.status)
                    self.send_header('Content-Type',response.getheader('Content-Type','application/json'))
                    self.send_header('Cache-Control','no-store')
                    self.end_headers()
                    try:
                        while chunk := response.read1(16384):
                            self.wfile.write(chunk)
                            self.wfile.flush()
                    except (ConnectionError, TimeoutError):
                        pass

            do_GET = do_POST = forward

        def heartbeat():
            sequence = 2
            while not stop.wait(10):
                status, _, _ = report(bundle,token,'heartbeat',sequence,**seat)
                if status != 200:
                    print(f'Synthetic IDE heartbeat ended (HTTP {status}). Restart the fixture to issue a new test login.', flush=True)
                    proxy.shutdown()
                    return
                share.expire()
                sequence += 1

        proxy = ThreadingHTTPServer(('127.0.0.1',0),Handler)
        resources.callback(proxy.server_close)
        threading.Thread(target=heartbeat, daemon=True).start()
        resources.callback(stop.set)
        config = dict(base_url=f'http://127.0.0.1:{proxy.server_port}', fixture_key=local_key, csrf=boot['csrf'],
                      client_session_id=client_id, course_key='come3105', student_key='20260001')
        with os.fdopen(os.open(ready_file,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'w') as dest:
            json.dump(config,dest)
        resources.callback(ready_file.unlink, missing_ok=True)
        print('Screen-share test fixture ready.',flush=True)
        try:
            proxy.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy', required=True,type=Path)
    parser.add_argument('--ready-file',required=True,type=Path)
    parser.add_argument('--client-platform', choices=('macos','windows','wslg','linux'), default='macos')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='autograde-share-fixture-') as root:
        serve(SharePolicy.load(args.policy),args.ready_file,Path(root),args.client_platform)
