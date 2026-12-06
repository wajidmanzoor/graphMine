from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json,tempfile,threading
from types import SimpleNamespace
from graphmine_agent import neo4j_access as access
from graphmine_agent.errors import AnalyticsError
root=tempfile.mkdtemp(prefix='graphmine-lock-race-',dir='/tmp');settings=SimpleNamespace(data_root=root)
original_admission=access.admission
held,release=threading.Event(),threading.Event()
@contextmanager
def observed_admission(settings,*,switching=False):
    with original_admission(settings,switching=switching):
        held.set()
        if not release.wait(3):raise RuntimeError('diagnostic release timeout')
        yield
access.admission=observed_admission
out={}
with ThreadPoolExecutor(max_workers=1) as pool:
    future=pool.submit(access.switching,settings)
    try:
        assert held.wait(3)
        try:
            with original_admission(settings,switching=True):
                raise AssertionError('exclusive admission unexpectedly succeeded')
        except AnalyticsError as error:
            out['switch_exclusive_admission_error']=error.code
    finally:
        release.set()
    out['polling_switching_return_value']=future.result(3)
assert out=={'switch_exclusive_admission_error':'database_switching','polling_switching_return_value':False}
open('/tmp/graphmine-admin-switch-race/lock-collision.json','w').write(json.dumps(out,indent=2)+'\n')
print(json.dumps(out))
