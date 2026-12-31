"""Two authenticated loopback HTTP listeners behind a simulated institution TLS proxy."""
import hashlib
import hmac
import http.client
import json

import pytest

from autograde.classroom_screen_share import ScreenSharing, SharePolicy
from autograde.instructor_identity import InstructorIdentityStore
from test_instructor_browser_auth import login, PASSWORD
from test_instructor_web_api import api, read
from test_course_portal import portal, cookie, WEB
from test_classroom_live_flow import report
from test_submission_timeline import scenario

TEACHER = '/instructor/api/v1/courses/come3105/classroom/students/20260001/screen-share'
IDE = '/v1/classroom/screen-share'
COMMANDS = '/v1/classroom/commands/poll'
CLIENT = 'synthetic-macos-001'
PROOF = 'synthetic-proxy-proof-fixture-value-for-tests'
SECRET = b'synthetic-turn-password-only-for-isolated-test'
CONFIG = {'course_keys':['come3105'], 'lan_cidrs':['10.40.0.0/24'], 'trusted_proxy_ips':['127.0.0.1'],
          'turn_url':'turn:10.40.0.8:3478?transport=udp', 'turn_secret_file':'turn.secret', 'proxy_secret_file':'proxy.secret'}


def post(server, path, body, *, headers=None, address='10.40.0.11', proof=PROOF):
    fields = {'Content-Type':'application/json', 'X-Real-IP':address, 'X-Forwarded-Proto':'https', **(headers or {})}
    if proof is not None:
        fields['X-Autograde-Lan-Proxy'] = proof
    connection = http.client.HTTPConnection(*server.server_address[:2], timeout=5)
    try:
        connection.request('POST', path, json.dumps(body).encode(), fields)
        response = connection.getresponse()
        assert response.getheader('Cache-Control') == 'no-store'
        return response.status, json.loads(response.read())
    finally:
        connection.close()


@pytest.fixture
def room(api, tmp_path, request):
    portal, controller = api
    web, ide = portal[:2]
    _, token, *_ = scenario(portal,tmp_path)
    os_name = getattr(request, 'param', 'macos')
    client = f'synthetic-{os_name}-001'
    assert report(api, token, 'workspace_opened', 1, client_session_id=client,
                  environment={'os':os_name, 'remote_name':'none', 'ide':'autograde'})[0] == 200
    identities = InstructorIdentityStore(tmp_path/'share-identities.sqlite3',browser_auth=True)
    identities.initialize()
    identities.create('owner','관리자','admin',PASSWORD)
    identities.create('teacher','담당 교수자','instructor',PASSWORD)
    identities.set_grant('teacher','come3105',allowed=True)
    controller.identities = identities
    policy = SharePolicy(CONFIG,SECRET,PROOF.encode())
    shares = ScreenSharing(policy)
    web.screen_sharing = ide.screen_sharing = controller.screen_sharing = shares
    status, headers, _ = login(web)
    assert status == 303
    session = cookie(headers)
    status, _, bootstrap = read(api,'/instructor/api/v1/classroom/bootstrap',authorization=None,session=session)
    assert status == 200 and 'classroom.screen_share' in bootstrap['capabilities']
    assert [course['course_key'] for course in bootstrap['courses'] if course.get('screen_share')] == ['come3105']
    def teacher(action, **fields):
        return post(web,TEACHER, {'action':action,'csrf':bootstrap['csrf'],**fields.get('data',{})},
                    headers={'Origin':WEB,'Cookie':session},**{k:v for k,v in fields.items() if k != 'data'})
    def student(action, **fields):
        return post(ide,IDE, {'action':action,'client_session_id':client,**fields.get('data',{})},
                    headers={'Authorization':'Bearer '+token},**{k:v for k,v in fields.items() if k != 'data'})
    return shares, teacher, student, identities


def sdp(direction, ip='10.40.0.8'):
    return '\r\n'.join(['v=0','m=video 9 UDP/TLS/RTP/SAVPF 96','a='+direction,
        'a=fingerprint:sha-256 '+':'.join(['12']*32), f'a=candidate:1 1 UDP 16777215 {ip} 45000 typ relay',''])


@pytest.mark.parametrize('room', ['macos','linux'], indirect=True)
def test_approved_single_recipient_signalling_and_explicit_stop(room):
    shares, teacher, student, _ = room
    assert student('poll') == (200, {'share':None})
    status, req = teacher('request')
    assert status == 200, req
    assert req['share']['status'] == 'requested' and 'ice_servers' not in req
    ref = {'share_id':req['share']['share_id']}
    assert student('poll')[1]['share']['instructor_name'] == '담당 교수자'
    assert teacher('answer',data={**ref,'sdp':sdp('recvonly')})[0] == 409
    assert student('offer',data={**ref,'sdp':sdp('sendonly')})[0] == 409
    status, approved = student('approve',data=ref)
    assert status == 200 and approved['share']['status'] == 'approved'
    ice, = approved['ice_servers']
    import base64
    assert ice['credential'] == base64.b64encode(hmac.digest(SECRET,ice['username'].encode(),hashlib.sha1)).decode()
    assert student('offer',data={**ref,'sdp':sdp('sendonly','203.0.113.1')})[0] == 400
    assert student('offer',data={**ref,'sdp':sdp('sendonly')})[0] == 200
    assert teacher('poll',data=ref)[1]['share']['offer'] == sdp('sendonly')
    assert teacher('answer',data={**ref,'sdp':sdp('recvonly')})[0] == 200
    assert student('poll',data=ref)[1]['share']['answer'] == sdp('recvonly')
    assert student('stop',data=ref)[1]['share']['status'] == 'stopped'
    assert 'ice_servers' not in teacher('poll',data=ref)[1]
    assert not next(iter(shares.sessions.values())).offer


def test_network_policy_consent_denial_scope_and_lease(room):
    shares, teacher, student, identities = room
    for endpoint, action in [(teacher,'request'),(student,'poll')]:
        assert endpoint(action, address='203.0.113.9')[0] == 403
        assert endpoint(action, proof=None)[0] == 403
    assert teacher('request',data={'csrf':'invalid'})[0] == 403
    status, req = teacher('request')
    assert status == 200, req
    ref = {'share_id':req['share']['share_id']}
    assert student('approve',data={**ref,'client_session_id':'unknown-client'})[0] == 403
    assert student('decline',data=ref)[1]['share']['status'] == 'declined'
    assert 'ice_servers' not in teacher('poll',data=ref)[1]
    req = teacher('request')[1]
    ref = {'share_id':req['share']['share_id']}
    assert student('approve',data=ref)[0] == 200
    identities.set_grant('teacher','come3105',allowed=False)
    assert teacher('poll',data=ref)[0] in (401,403)
    now = shares.clock()
    shares.clock = lambda: now+16
    shares.expire()
    assert not shares.sessions
    assert student('poll',data=ref) == (200, {'share':None})


def test_no_offline_student_or_other_instructor_can_take_over(room, api):
    _, teacher, student, identities = room
    web = api[0][0]
    identities.create('second','다른 교수자','instructor',PASSWORD)
    identities.set_grant('second','come3105',allowed=True)
    status, headers, _ = login(web,username='second')
    assert status == 303
    second = cookie(headers)
    status, _, boot = read(api,'/instructor/api/v1/classroom/bootstrap',authorization=None,session=second)
    assert status == 200
    first = teacher('request')[1]['share']['share_id']
    assert student('approve',data={'share_id':first})[0] == 200
    for action, expected in [('request',409),('poll',200),('stop',409)]:
        payload = {'action':action, 'csrf':boot['csrf']}
        if action != 'request':
            payload['share_id'] = first
        code, reply = post(web,TEACHER,payload,headers={'Origin':WEB,'Cookie':second})
        assert code == expected
        if action == 'poll':
            assert reply == {'share':None}
    with api[1].courses.state._write() as db:
        db.execute("UPDATE classroom_clients SET closed_at=last_seen_at WHERE client_session_id=?",(CLIENT,))
    assert teacher('poll',data={'share_id':first}) == (200,{'share':None})
    assert teacher('request')[0] == 409


def test_command_poll_reports_only_authenticated_course_configuration(api, tmp_path):
    _, token, *_ = scenario(api[0], tmp_path)
    assert report(api, token, 'workspace_opened', 1)[0] == 200
    ide = api[0][1]
    headers = {'Authorization': 'Bearer ' + token}
    request = {'client_session_id': CLIENT}

    def check(enabled):
        # The regular command route does not receive LAN proxy credentials.
        status, body = post(ide, COMMANDS, request, headers=headers, proof=None)
        assert status == 200 and body['commands'] == []
        assert set(body) == {'commands', 'server_time', 'screen_share_enabled'}
        assert body['screen_share_enabled'] is enabled

    check(False)
    ide.screen_sharing = ScreenSharing(SharePolicy(
        {**CONFIG, 'course_keys': ['come2201']}, SECRET, PROOF.encode()))
    check(False)
    ide.screen_sharing = ScreenSharing(SharePolicy(CONFIG, SECRET, PROOF.encode()))
    check(True)
    assert post(ide, IDE, {**request, 'action': 'poll'}, headers=headers, proof=None)[0] == 403
    # A pending request has no effect on the payload or the student signalling lease.
    ide.screen_sharing.transact('teacher', 'come3105', '20260001', CLIENT, {'action': 'request'},
                                teacher='teacher', teacher_session='personal', name='담당 교수자')
    check(True)
    assert not next(iter(ide.screen_sharing.sessions.values())).student_seen
    for body, auth, expected in [
        (request, None, 401),
        ({'client_session_id': 'foreign-client'}, headers, 403),
        ({**request, 'course_key': 'come2201'}, headers, 400),
        ({**request, 'screen_share_enabled': True}, headers, 400),
    ]:
        status, error = post(ide, COMMANDS, body, headers=auth)
        assert status == expected and 'screen_share_enabled' not in error
    ide.screen_sharing = None
    check(False)


def test_policy_disabled_and_requires_private_secret_and_relay(api, tmp_path):
    assert post(api[0][0],TEACHER,{'action':'request'})[0] == 404
    assert post(api[0][1],IDE,{'action':'poll'})[0] == 404
    for overrides in [{'turn_url':'turn:8.8.8.8:3478'}, {'lan_cidrs':['0.0.0.0/0']},
                      {'trusted_proxy_ips':['10.40.0.25']}]:
        with pytest.raises(ValueError):
            SharePolicy({**CONFIG,**overrides},SECRET,PROOF.encode())
    path = tmp_path/'share.json'
    path.write_text(json.dumps(CONFIG))
    for name, content in [('turn.secret',SECRET),('proxy.secret',PROOF.encode())]:
        file = tmp_path/name
        file.write_bytes(content)
        file.chmod(0o600)
    assert SharePolicy.load(path).courses == {'come3105'}
    (tmp_path/'proxy.secret').chmod(0o644)
    with pytest.raises(ValueError,match='private regular'):
        SharePolicy.load(path)


def test_policy_file_is_anchored_to_personal_https_portal_config(tmp_path):
    from autograde.pilot_config import PilotConfigError, load_pilot_config

    config = tmp_path/'pilot.csv'
    lines = ('key,value\ncourse_key,come3105\ndata_root,data\nlisten,127.0.0.1\nport,18080\n'
             'public_base_url,https://api.lab.example\nweb_port,18081\nweb_public_base_url,https://web.lab.example\n'
             'instructor_assignment_web_enabled,true\ninstructor_auth_mode,personal\nclassroom_screen_share_policy,share.json\n')
    config.write_text(lines)
    assert load_pilot_config(config).values['classroom_screen_share_policy'] == str(tmp_path/'share.json')
    for weakened in [lines.replace('personal','shared'), lines.replace('https://api.lab.example','http://127.0.0.1:18080')]:
        config.write_text(weakened)
        with pytest.raises(PilotConfigError):
            load_pilot_config(config)
