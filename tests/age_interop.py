"""Run explicitly with ORIGINAL_AGE_DIR and REBUILT_AGE_DIR, never live state."""
import os
from pathlib import Path
import shutil

import pytest
from conftest import blank,app
from api.recovery import Maintenance
from test_stage3 import school
from test_stage5 import book
from test_stage7 import populated,commit,content,setup,ALL


@pytest.mark.parametrize("writer,reader",[("ORIGINAL","REBUILT"),("REBUILT","ORIGINAL")])
def test_cross_build_full_backup(populated,writer,reader,tmp_path,monkeypatch):
    a=populated
    commit(a,setup(a,**ALL))
    before=content(a)
    installation=a.describe()[0]
    for role in [writer,reader]:
        directory=Path(os.environ[role+"_AGE_DIR"])
        assert directory.is_absolute() and (directory/"age").is_file()
        monkeypatch.setenv("PATH",str(directory)+os.pathsep+os.environ["PATH"])
        assert Path(shutil.which("age"))==directory/"age"
        if role==writer:
            backup=a.backup()
            assert a.root==tmp_path.resolve()/"db"
            shutil.rmtree(a.root)
        else:
            m=Maintenance(tmp_path.resolve()/"clean",a.env,a.archives,a.catalog,a.recipient,a.mac,a.key)
            m.cold(backup,installation,"operator",a.pw)
            m.verify()
            assert content(m)==before
