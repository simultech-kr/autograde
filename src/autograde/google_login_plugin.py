"""Student sign-in plugin. It has no Classroom grant or roster API client."""
from .institution_plugins import PLUGIN_IDS
from .platform_service import PlatformResponse


class GoogleLoginPlugin:
    plugin_id = PLUGIN_IDS['google_login']
    role = 'student'

    @staticmethod
    def generation(flags):
        return flags.login_generation

    @staticmethod
    def complete(host, flow, identity, cookies, flags):
        from .google_membership import GoogleMembership
        members = host.portal.members
        account = GoogleMembership(members.store.state).authenticate(
            sub=identity.sub, email=identity.email, email_verified=identity.email_verified,
            hd=identity.hd, expected_revision=flags.revision)
        response = members.open(account, cookies)
        return PlatformResponse(303, None, {'Location': flow.destination,
            'Set-Cookie': (host.clear_cookie(), *response.headers['Set-Cookie'])})
