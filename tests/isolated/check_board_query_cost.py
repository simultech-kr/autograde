"""Run the SQLite scale regression, comparing the previous and new catalog on one fixture."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
from types import ModuleType
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'tests/isolated'), str(ROOT/'tests/integration'), str(ROOT/'src'), str(ROOT)]
import check_first_release as release
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read

OLD = '4cf4cc62d4844d0bfe2c1ff61224f38839a96284fd3b74e93c9d08e2ea6f726f'
FILE = 'src/autograde/instructor_assignment_catalog.py'
TEST = 'tests/integration/test_board_query_scope.py'


def run(media, output):
    import pytest
    from autograde import instructor_assignment_catalog as current
    old_root=media/'Autograde-Portal-Review-119301c96a60/candidate/portal'
    files,meta=release.read_archive(old_root/'Autograde-Portal-standard.zip',OLD)
    previous=release.packaged_files(files,meta['wheel_sha256'])[0][FILE]
    old=ModuleType('autograde._previous_catalog')
    old.__package__='autograde'
    exec(compile(previous,'previous/'+FILE,'exec'),vars(old))
    reads=[]

    class Compare:
        def pytest_runtest_call(self,item):
            original=item.module.measured_read

            def measure(catalog,state,patch,**options):
                old.utc_iso=current.utc_iso
                baseline,before=original(old.InstructorAssignmentCatalog(state),state,patch,**options)
                result,after=original(catalog,state,patch,**options)
                assert baseline==result
                reads.append(dict(history=11000 if len(reads)>=3 else 0,
                                  scope='progress' if options['include_progress'] else
                                        'selected' if options.get('assignment_id') else 'board',
                                  previous=before, updated=after))
                return result,after

            item.module.measured_read=measure

    with stable_run.attempt(output,media) as (work,record):
        xml=work/'report.xml'
        code=pytest.main(['-q','-p','no:cacheprovider','--basetemp',str(work/'data'),'--junitxml',str(xml),
                          str(ROOT/TEST)],plugins=[Compare()])
        assert code==0 and len(ElementTree.parse(xml).findall('.//testcase'))==1
        assert len(reads)==6 and all(r['updated']<r['previous'] for r in reads[3:])
        record.update(passed=True,production_approved=False,sqlite=sqlite3.sqlite_version,
                      fixture_students=40,initial_requests=40,interval=100,same_results=True,reads=reads,
                      archive=OLD,previous=sha256(previous).hexdigest(),
                      updated=sha256(_read(ROOT/FILE,1<<20)).hexdigest())
    assert json.loads(_read(output/'summary.json',4096))==dict(record,scratch_removed=True)
    print(reads[3:])


if __name__=='__main__':
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and os.getuid()==os.geteuid()!=0):
        raise SystemExit('Use python3.12 -IB as an unprivileged QA user.')
    os.umask(0o077)
    os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD']='1'
    parser=ArgumentParser(allow_abbrev=False)
    for arg in ('media','output'):
        parser.add_argument('--'+arg,type=_cli_path,required=True)
    run(**vars(parser.parse_args()))
