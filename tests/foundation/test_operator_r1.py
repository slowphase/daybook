import os
from pathlib import Path
import sched
import subprocess
import sys
import pytest
from scripts.backup_watch import retain


def test_disposable_schedule_and_alert(app,tmp_path):
    a=app
    env=dict(os.environ,APP_ENV=a.env,DATA_ROOT=str(a.root),ARCHIVE_ROOT=str(a.archives),
             CATALOG_ROOT=str(a.catalog),BACKUP_MAC_SECRET_FILE=str(a.mac),BACKUP_RECIPIENTS_FILE=str(a.recipient))
    env.pop("RECOVERY_IDENTITY_FILE",None)
    queue=sched.scheduler()
    inbox=tmp_path/"alerts"
    codes=[]
    def tick(settings):
        result=subprocess.run([sys.executable,'scripts/backup_watch.py'],env=settings,capture_output=True,timeout=30)
        codes.append(result.returncode)
        if result.returncode:
            with inbox.open("ab") as f:f.write(result.stderr)
        else:assert result.stdout==b"DAYBOOK_BACKUP_VERIFIED_PAIR\n"
    before=set(a.catalog.iterdir())
    queue.enter(0,1,tick,(env,))
    queue.enter(0,2,tick,(dict(env,BACKUP_MAC_SECRET_FILE=str(tmp_path/"SYNTHETIC_PRIVATE")),))
    assert len(queue.queue)==2
    queue.run()
    assert queue.empty() and codes==[0,1]
    assert inbox.read_bytes()==b"DAYBOOK_BACKUP_FAILED\n"
    assert len(set(a.catalog.iterdir())-before)==1
    a.verify()


def test_retention_preview():
    records=[dict(created=86400*i,backup=str(i),scope="full") for i in range(1,50)]
    keep=retain(records,{"1"})
    assert set(map(str,range(43,50)))<=keep and "1" in keep
    assert keep==set(map(str,range(43,50)))|{"1","31","38"}


def test_restricted_sink():
    result=subprocess.run([sys.executable,"-c","""
import logging,logging.config,json
import uvicorn
logging.config.dictConfig(json.load(open('docs/restricted-logging.json')))
for name in ['uvicorn.error','uvicorn.access','sqlalchemy.engine','api']:
    try:raise ValueError('SYNTHETIC_PRIVATE')
    except Exception:logging.getLogger(name).exception('SYNTHETIC_PRIVATE')
"""],capture_output=True)
    assert result.returncode==0 and not result.stderr and not result.stdout
