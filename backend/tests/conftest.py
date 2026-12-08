"""Give every test file its own empty data store.

Test files set up data when they are imported (at collection time), so a
fresh store is switched in just before each file is imported and switched
back in again while that file's tests run.  Without this, all files share one
store and earlier files' data changes what later files see.
"""
import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("EQL_DEMO", "1")             # tests never touch the network
os.environ.setdefault("EQL_DATA_DIR", tempfile.mkdtemp())

_ROOT = Path(tempfile.mkdtemp(prefix="eql-tests-"))
_DBS: dict = {}


def _use(path: Path) -> None:
    from app import accounts, config, store
    config.DB_PATH = path
    store.init()
    accounts.init()
    import sys
    mv = sys.modules.get("app.movers")
    if mv is not None:                      # in-memory notes about the old store
        for name in ("_meta_memo", "_NO_SCAN_TRIED", "_NO_PAT_TRIED"):
            getattr(mv, name, {}).clear()


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    if isinstance(collector, pytest.Module):
        p = _ROOT / (collector.path.stem + ".sqlite3")
        _DBS[str(collector.path)] = p
        _use(p)
    yield


@pytest.fixture(autouse=True, scope="module")
def _store_per_file(request):
    p = _DBS.get(str(request.node.path))
    if p is not None:
        _use(p)
    yield
