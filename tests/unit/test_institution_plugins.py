"""Institution settings never cross database, actor or revision boundaries."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3

import pytest

from autograde.backup_integrity import SnapshotCheckError
from autograde.institution_plugins import InstitutionPlugins, check_installation, persisted_flags, plugin_ids
from autograde.pilot_config import load_pilot_config, PilotConfigError, InstitutionConfigError
from autograde.platform_state import PlatformStateStore, PlatformConflict, PlatformAccessDenied
from autograde.restore_students import check_students


def update(plugins, login, classroom, revision=0, auth=lambda: None):
    return plugins.update(google_login=login, classroom=classroom, revision=revision, actor='admin',
                          reauthorize=auth)


def config(tmp_path, *extra):
    path = tmp_path/'institution.csv'
    path.write_text('key,value\ncourse_key,come3105\ndata_root,./data\nlisten,127.0.0.1\nport,18080\n'
                    'public_base_url,https://portal.test:20000\nweb_public_base_url,https://portal.test:20010\n'
                    'web_port,18081\ninstructor_assignment_web_enabled,true\n' + '\n'.join(extra) + '\n')
    return load_pilot_config(path)


def test_one_institution_per_installation_and_restart(tmp_path):
    settings = config(tmp_path, 'institution_id,campus-a','google_client_enabled,true')
    assert settings.values['google_client_enabled']
    check_installation(settings)
    assert not (tmp_path/'data/state.sqlite3').exists()
    db = PlatformStateStore(tmp_path/'data/state.sqlite3')
    with db._connection() as conn:
        assert persisted_flags(conn) is None
    plugins = InstitutionPlugins(db, institution_id='campus-a', configured=True)
    assert plugins.flags().ids == ()
    update(plugins, True, False)
    check_installation(settings)
    other = config(tmp_path,'institution_id,campus-b')
    with pytest.raises(InstitutionConfigError):
        check_installation(other)
    with pytest.raises(PlatformConflict):
        InstitutionPlugins(db, institution_id='campus-b')
    other_db = PlatformStateStore(tmp_path/'other/state.sqlite3')
    b = InstitutionPlugins(other_db, institution_id='campus-b', configured=True)
    update(b, False, True)
    assert b.flags().ids == ('integration.google_classroom',)
    restarted = InstitutionPlugins(db, institution_id='campus-a', configured=True,
                                   default_login=True, default_classroom=True)
    assert restarted.flags().ids == ('identity.google_oidc',)
    assert restarted.snapshot().revision == 1
    assert [r['actor'] for r in restarted.snapshot().history] == ['admin','system.install']


@pytest.mark.parametrize('extra',[
    ['institution_id,../../other'], ['institution_id,A B'], ['google_client_enabled,yes'],
    ['google_oauth_enabled,true','google_client_enabled,true'],
])
def test_invalid_installation_choices(tmp_path, extra):
    with pytest.raises(PilotConfigError):
        config(tmp_path, *extra)


def test_removing_google_credentials_suspends_both_plugins_and_retains_choices(tmp_path):
    db = PlatformStateStore(tmp_path/'state.sqlite3')
    initial = InstitutionPlugins(db, configured=True, default_login=True, default_classroom=True)
    assert len(initial.flags().ids) == 2
    offline = InstitutionPlugins(db, configured=False)
    assert not offline.flags().ids and not offline.snapshot().configured
    assert offline.snapshot().google_login and offline.snapshot().classroom
    update(offline, False, True, 1)
    with pytest.raises(ValueError):
        update(offline, True, True, 2)
    assert offline.flags().ids == ()
    active = InstitutionPlugins(db, configured=True)
    assert active.flags().ids == ('integration.google_classroom',)
    assert active.snapshot().revision == 3


def test_atomic_save_and_no_silent_type_conversion(tmp_path):
    plugins = InstitutionPlugins(PlatformStateStore(tmp_path/'state.sqlite3'),configured=True)
    with pytest.raises(ValueError):
        plugin_ids(google_login=1, classroom=False)
    def denied():
        raise PlatformAccessDenied()
    with pytest.raises(PlatformAccessDenied):
        update(plugins, True, False, auth=denied)
    assert plugins.snapshot().revision == 0
    def race(login):
        try:
            return update(plugins, login, not login).revision
        except PlatformConflict:
            return 'stale'
    with ThreadPoolExecutor(max_workers=2) as workers:
        assert set(workers.map(race, [True, False])) == {1, 'stale'}
    assert len(plugins.snapshot().history) == 2


def test_restore_does_not_reenable_disabled_integrations(tmp_path):
    state = PlatformStateStore(tmp_path/'state.sqlite3')
    plugins = InstitutionPlugins(state, configured=True, default_classroom=True)
    with closing(sqlite3.connect(':memory:')) as saved:
        saved.row_factory = sqlite3.Row
        with state._connection() as live:
            live.backup(saved)
            check_students(saved, live)
        update(plugins, False, False)
        with state._connection() as live, pytest.raises(SnapshotCheckError):
            check_students(saved, live)
