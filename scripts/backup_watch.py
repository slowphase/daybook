"""One scheduler invocation. Emit a bounded local alarm, never log child output."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime,timezone


def retain(records,pinned):
    """Dry-run selection only. Preserve all pins and one full set per distinct UTC day/week."""
    days=set()
    weeks=set()
    keep=set(pinned)
    for r in sorted(records,key=lambda x:x["created"],reverse=True):
        if r["scope"]!="full":
            keep.add(r["backup"])
            continue
        day=datetime.fromtimestamp(r["created"],timezone.utc).date()
        week=day.isocalendar()[:2]
        if (day not in days and len(days)<7) or (week not in weeks and len(weeks)<4):
            keep.add(r["backup"])
        days.add(day)
        weeks.add(week)
    return keep


def scheduled():
    os.umask(0o077)
    try:
        catalogue=Path(os.environ["CATALOG_ROOT"])
        before=set(catalogue.iterdir())
        subprocess.run([sys.executable,"-m","api.operator","scheduled-backup"],
                       stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                       timeout=600,check=True)
        new,=set(catalogue.iterdir())-before
        record=json.loads(new.read_bytes())
        with (Path(os.environ["ARCHIVE_ROOT"])/(new.name+".age")).open("rb") as stream:
            if (record["scope"]!="full" or record["backup"]!=new.name or
                    record["digest"]!=hashlib.file_digest(stream,"sha256").hexdigest()):
                raise ValueError()
    except Exception:
        print("DAYBOOK_BACKUP_FAILED",file=sys.stderr)
        return 1
    print("DAYBOOK_BACKUP_VERIFIED_PAIR")
    return 0


if __name__=="__main__":
    sys.exit(scheduled())
